"""Check the Groww connection without placing anything. Prints counts only, never keys or account numbers.
Run after adding GROWW_API_KEY and GROWW_API_SECRET to the repo-root .env:   .venv\Scripts\python groww_check.py"""
import asyncio, sys
sys.path.insert(0, ".")
from dotenv import load_dotenv
load_dotenv("../.env", override=True)
from app import groww
from app.config import settings

print("keys present      :", groww.configured())
print("orders enabled    :", settings.groww_orders_enabled, "(set GROWW_ORDERS_ENABLED=1 in .env to allow orders; each still needs your Yes)")
print("order value cap   : Rs", settings.groww_max_order_value)
if not groww.configured():
    sys.exit("Add GROWW_API_KEY and GROWW_API_SECRET to .env, then run this again.")

async def go():
    try:
        p = await groww.portfolio()
        holdings = p.get("holdings") or p.get("positions") or []
        print("login + portfolio : OK,", len(holdings), "holdings")
    except Exception as e:
        print("login + portfolio : FAILED ->", groww._scrub(str(e))[:200]); return
    try:
        px = await groww.prices(["RELIANCE"])
        print("price lookup      : OK, RELIANCE =", px.get("RELIANCE") if isinstance(px, dict) else px)
    except Exception as e:
        print("price lookup      : FAILED ->", groww._scrub(str(e))[:200])
    try:
        o = await groww.orders()
        print("orders list       : OK,", len(o), "recent orders")
    except Exception as e:
        print("orders list       : FAILED ->", groww._scrub(str(e))[:200])
    print("Nothing was placed or changed.")
asyncio.run(go())
