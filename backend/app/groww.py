"""Groww (Indian stock broker) through the OFFICIAL `growwapi` SDK.

Permissions, enforced in code (not in a prompt):
  READ   portfolio, prices, quotes, order list      free: the agent may call these any time
  WRITE  place order, cancel order                  NEVER without the user's Yes. The exact order is shown in the
                                                    notification bar / app (symbol, side, quantity, price, value). Yes
                                                    executes exactly that, No or silence (2 min) cancels. The approval
                                                    gate is `approvals.request`, which only the user's tap can resolve.

Why not the community `groww-python-mcp` server as-is: it is an unauthenticated SSE server with live order tools,
no confirmation, no quantity/value cap and free-text enum fields. We use the same official SDK calls inside our
own MCP tools instead, with validation, a value cap, an approval step and an audit trail.

Credentials live only in the user's .env (GROWW_API_KEY + GROWW_API_SECRET, or the TOTP pair), never in chat or the DB.
Tokens are cached in memory only."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid

from . import approvals, db, sessions
from .config import settings
from .events import bus

log = logging.getLogger("equal.groww")

SIDES = {"BUY", "SELL"}
ORDER_TYPES = {"MARKET", "LIMIT"}
PRODUCTS = {"CNC": "delivery (keep the shares)", "MIS": "intraday (squared off the same day)"}
MAX_QTY = 10_000
APPROVAL_WAIT_S = 120           # no answer in two minutes = cancelled
_state: dict = {"api": None}


class GrowwError(RuntimeError):
    """An error that is safe to show the user (never contains credentials)."""


def configured() -> bool:
    return bool((settings.groww_api_key and settings.groww_api_secret) or
                (settings.groww_totp_token and settings.groww_totp_secret))


def _scrub(text: str) -> str:
    for secret in (settings.groww_api_key, settings.groww_api_secret, settings.groww_totp_token, settings.groww_totp_secret):
        if secret:
            text = text.replace(secret, "***")
    return text[:240]


def _login():
    from growwapi import GrowwAPI                   # lazy: the SDK is only needed once keys are configured
    if settings.groww_totp_token and settings.groww_totp_secret:      # TOTP flow: no daily approval needed
        import pyotp
        token = GrowwAPI.get_access_token(api_key=settings.groww_totp_token, totp=pyotp.TOTP(settings.groww_totp_secret).now())
    else:                                                              # key + secret flow: approved daily on Groww
        token = GrowwAPI.get_access_token(api_key=settings.groww_api_key, secret=settings.groww_api_secret)
    return GrowwAPI(token)


def client(refresh: bool = False):
    if not configured():
        raise GrowwError("Groww isn't connected. Add GROWW_API_KEY and GROWW_API_SECRET to your .env file.")
    if refresh or _state["api"] is None:
        try:
            _state["api"] = _login()
        except Exception as e:
            raise GrowwError("Couldn't sign in to Groww. If you use the key and secret, approve today's key on "
                             f"Groww Cloud's API Keys page. ({_scrub(str(e))})") from e
    return _state["api"]


async def call(method: str, **kwargs):
    """Run one SDK call off the event loop. One automatic re-login if the cached token expired."""
    def run(refresh: bool):
        return getattr(client(refresh), method)(**kwargs)
    try:
        return await asyncio.wait_for(asyncio.to_thread(run, False), 25)
    except GrowwError:
        raise
    except asyncio.TimeoutError as e:
        raise GrowwError("Groww took too long to answer.") from e
    except Exception as first:
        if re.search(r"auth|token|unauthori[sz]ed|forbidden|401|403|expired", str(first), re.I):
            try:
                return await asyncio.wait_for(asyncio.to_thread(run, True), 25)
            except Exception as second:
                raise GrowwError(f"Groww refused the request: {_scrub(str(second))}") from second
        raise GrowwError(f"Groww error: {_scrub(str(first))}") from first


# ---- reads ------------------------------------------------------------------------------------------------------
def symbol_key(symbol: str) -> str:
    s = symbol.strip().upper().replace(" ", "")
    return s if "_" in s else f"NSE_{s}"


async def prices(symbols: list[str]) -> dict[str, float]:
    keys = list(dict.fromkeys(symbol_key(s) for s in symbols if s.strip()))[:50]
    if not keys:
        return {}
    raw = await call("get_ltp", exchange_trading_symbols=tuple(keys), segment="CASH")
    return {k: v for k, v in (raw or {}).items() if isinstance(v, (int, float))}


async def portfolio() -> dict:
    raw = await call("get_holdings_for_user")
    rows = (raw or {}).get("holdings") or []
    syms = [r.get("trading_symbol") or r.get("symbol") for r in rows if (r.get("trading_symbol") or r.get("symbol"))]
    try:
        ltp = await prices(syms) if syms else {}
    except GrowwError:
        ltp = {}
    holdings, invested, current = [], 0.0, 0.0
    for r in rows:
        sym = r.get("trading_symbol") or r.get("symbol")
        qty, avg = float(r.get("quantity") or 0), float(r.get("average_price") or 0)
        price = ltp.get(symbol_key(sym or ""))
        item = {"symbol": sym, "quantity": qty, "avg_price": round(avg, 2)}
        invested += qty * avg
        if price is not None:
            item |= {"price": round(price, 2), "value": round(qty * price, 2), "pnl": round(qty * (price - avg), 2),
                     "pnl_pct": round((price / avg - 1) * 100, 2) if avg else None}
            current += qty * price
        holdings.append(item)
    margin = {}
    try:
        m = await call("get_available_margin_details") or {}
        margin = {k: v for k, v in m.items() if isinstance(v, (int, float, str)) and
                  re.search(r"available|balance|cash", k, re.I)}
    except GrowwError:
        pass
    totals = {"invested": round(invested, 2), "current_value": round(current, 2) if current else None,
              "pnl": round(current - invested, 2) if current else None}
    return {"holdings": holdings[:40], "count": len(holdings), "totals": totals, "available_cash": margin}


async def orders() -> list[dict]:
    raw = await call("get_order_list", page=0, page_size=15)
    keep = ("groww_order_id", "trading_symbol", "transaction_type", "quantity", "price", "order_status", "order_type")
    return [{k: o.get(k) for k in keep if k in o} for o in ((raw or {}).get("order_list") or [])]


# ---- writes: every one is approved by the user first ----------------------------------------------------------
def _anchor_task(title: str) -> str:
    """The request being worked on, so its cards show on it; otherwise a hidden placeholder task."""
    from .events import current_task
    if tid := current_task.get():
        return tid
    """Approvals hang off a task; a small system task carries the question (hidden from Activity)."""
    ts = db.now()
    t = {"id": db.new_id("task"), "instruction": title, "language": "en-IN", "source": "system", "status": "COMPLETED",
         "plan": None, "result": None, "error": None, "created_at": ts, "updated_at": ts,
         "session_id": sessions.current_id(), "origin_device": None, "target_device": None}
    db.insert("tasks", t)
    return t["id"]


async def _ask(action: str, title: str, lines: list[str], risk: str = "high") -> bool:
    """Show the order to the user and wait. Only an explicit Yes returns True; No, silence, errors all mean cancel."""
    try:
        decision = await approvals.request(
            task_id=_anchor_task(title), agent_id=None, kind="approval", action_type=action, risk=risk, title=title,
            target="Your Groww account", payload={"message": "\n".join(lines), "irreversible": True},
            timeout=APPROVAL_WAIT_S)
    except approvals.ApprovalRejected:
        return False
    return bool(decision.get("approved"))


async def place_order(symbol: str, quantity: int, side: str, order_type: str = "MARKET", price: float = 0.0,
                      product: str = "CNC") -> dict:
    if not settings.groww_orders_enabled:
        return {"status": "blocked", "message": "Placing orders is switched off (GROWW_ORDERS_ENABLED=0). Reads still work."}
    side, order_type, product = side.strip().upper(), order_type.strip().upper(), product.strip().upper()
    sym = re.sub(r"^(NSE|BSE)_", "", symbol.strip().upper())
    problems = []
    if not re.fullmatch(r"[A-Z0-9&\-]{1,20}", sym):
        problems.append("symbol must be a plain NSE trading symbol like RELIANCE")
    if side not in SIDES:
        problems.append("side must be BUY or SELL")
    if order_type not in ORDER_TYPES:
        problems.append("order type must be MARKET or LIMIT")
    if product not in PRODUCTS:
        problems.append("product must be CNC (delivery) or MIS (intraday)")
    if not isinstance(quantity, int) or not 1 <= quantity <= MAX_QTY:
        problems.append(f"quantity must be a whole number from 1 to {MAX_QTY}")
    if order_type == "LIMIT" and not (price and price > 0):
        problems.append("a LIMIT order needs a price")
    if problems:
        return {"status": "invalid", "message": "Not placed: " + "; ".join(problems) + "."}

    ltp = None
    try:
        ltp = (await prices([sym])).get(f"NSE_{sym}")
    except GrowwError as e:
        return {"status": "error", "message": str(e)}
    est = price if order_type == "LIMIT" else ltp
    if not est:
        return {"status": "error", "message": f"Couldn't get a price for {sym}, so I can't check the order value. Nothing was placed."}
    value = round(est * quantity, 2)
    if value > settings.groww_max_order_value:
        return {"status": "blocked", "message": f"₹{value:,.0f} is above your safety limit of ₹{settings.groww_max_order_value:,.0f} per "
                                                f"order (GROWW_MAX_ORDER_VALUE). Nothing was placed."}

    lines = [f"{side} {quantity} × {sym} (NSE)",
             f"{order_type.title()} order at " + (f"₹{price:,.2f}" if order_type == "LIMIT" else f"market price (about ₹{est:,.2f} now)"),
             f"Estimated value: ₹{value:,.2f}", f"Product: {product}: {PRODUCTS[product]}",
             "This uses real money and can't be undone from here."]
    title = f"{side.title()} {quantity} × {sym} on Groww?"
    bus.publish("groww.order.asked", {"symbol": sym, "side": side, "quantity": quantity, "value": value}, actor="groww")
    if not await _ask("trade.groww.place_order", title, lines):
        bus.publish("groww.order.cancelled", {"symbol": sym}, actor="groww")
        return {"status": "cancelled", "message": "Cancelled. Nothing was placed."}

    ref = "u" + uuid.uuid4().hex[:18]
    result = await call("place_order", validity="DAY", exchange="NSE", order_type=order_type, product=product,
                        quantity=quantity, segment="CASH", trading_symbol=sym, transaction_type=side,
                        order_reference_id=ref, price=float(price) if order_type == "LIMIT" else 0.0)
    bus.publish("groww.order.placed", {"symbol": sym, "side": side, "quantity": quantity, "ref": ref,
                                       "order_id": (result or {}).get("groww_order_id")}, actor="groww")
    return {"status": "placed", "order_id": (result or {}).get("groww_order_id"),
            "order_status": (result or {}).get("order_status"), "message": f"Placed: {side} {quantity} × {sym}."}


async def cancel_order(order_id: str) -> dict:
    if not settings.groww_orders_enabled:
        return {"status": "blocked", "message": "Changing orders is switched off (GROWW_ORDERS_ENABLED=0)."}
    order_id = order_id.strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{4,40}", order_id):
        return {"status": "invalid", "message": "That doesn't look like a Groww order id."}
    detail = next((o for o in await orders() if o.get("groww_order_id") == order_id), None)
    what = (f"{detail.get('transaction_type')} {detail.get('quantity')} × {detail.get('trading_symbol')}" if detail
            else f"order {order_id}")
    if not await _ask("trade.groww.cancel_order", f"Cancel {what} on Groww?", [f"Cancel {what}", f"Order id: {order_id}"], risk="medium"):
        return {"status": "cancelled", "message": "Okay, the order is left as it is."}
    result = await call("cancel_order", groww_order_id=order_id, segment="CASH")
    bus.publish("groww.order.cancel_sent", {"order_id": order_id}, actor="groww")
    return {"status": "cancel_sent", "order_status": (result or {}).get("order_status"), "message": f"Cancel requested for {what}."}
