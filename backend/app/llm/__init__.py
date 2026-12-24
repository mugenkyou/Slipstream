"""Model router (PRD 8.1): an ordered provider chain with automatic fallback.

`smart` tier = planning, synthesis, browser reasoning. `fast` tier = extraction, classification, drafting.
"""

from __future__ import annotations

import logging

from ..config import settings
from ..redact import redact
from .base import Image, LLMUnavailable, M, Prompt, Tier
from .breaker import breaker
from .claude_bedrock import ClaudeBedrock
from .openai_compat import compat_provider, ollama_provider, openai_provider

log = logging.getLogger("equal.llm")

_REGISTRY = {"bedrock": ClaudeBedrock, "openai": openai_provider, "compat": compat_provider, "ollama": ollama_provider}


class Router:
    def __init__(self) -> None:
        self.providers = [_REGISTRY[n]() for n in settings.llm_providers if n in _REGISTRY]
        self.last_provider: str | None = None

    def active(self) -> list[str]:
        return [p.name for p in self.providers if p.configured()]

    def usable(self) -> list:
        """Configured providers that are not being skipped after repeated failures, in the configured order."""
        return [p for p in self.providers if p.configured() and breaker.allow(p.name)]

    def for_screen(self) -> list:
        """Who may see a screenshot: a local vision model first; cloud models only when the user allowed it."""
        from .. import ui_prefs
        local = [p for p in self.usable() if p.name == "ollama" and settings.ollama_vision_model]
        cloud = [p for p in self.usable() if p.name != "ollama"] if ui_prefs.screen_reading() else []
        return local + cloud

    def health(self) -> list[dict]:
        """For the Engines card and diagnostics. Model names and the breaker state only, never a key or a URL."""
        first = next((p.name for p in self.usable()), None)
        out = []
        for p in self.providers:
            roles = ({r: p.model(r) for r in ("fast", "smart", "pilot", "vision")} if hasattr(p, "model") and p.configured()
                     else {})
            out.append({"name": p.name, "configured": p.configured(), "available": p.configured() and breaker.allow(p.name),
                        "retry_in_s": round(breaker.retry_in(p.name)), "active": p.name == first,
                        "fallback": p.name == first and p.name != next((q.name for q in self.providers if q.configured()), None),
                        "models": roles})
        return out

    async def _first(self, what: str, call, tier: Tier = "smart"):
        errors = []
        for p in (self.for_screen() if tier == "vision" else self.usable()):
            try:
                out = await call(p)
            except Exception as e:                                # fall through to the next provider
                breaker.failure(p.name)
                log.warning("provider %s failed (%s): %s", p.name, what, e)
                errors.append(f"{p.name}: {e}")
                continue
            breaker.success(p.name)
            self.last_provider = p.name
            return out
        skipped = [f"{p.name}: skipped after repeated failures" for p in self.providers
                   if p.configured() and not breaker.allow(p.name)]
        raise LLMUnavailable("; ".join(errors + skipped) or "no LLM provider configured")

    async def text(self, system: str, user: str, *, tier: Tier = "smart", images: list[Image] | None = None,
                   max_tokens: int = 3000) -> str:
        prompt = Prompt(redact(system), redact(user), images or [], max_tokens)
        return await self._first("text", lambda p: p.text(prompt, tier), tier)

    async def json(self, system: str, user: str, model: type[M], *, tier: Tier = "smart",
                   images: list[Image] | None = None, max_tokens: int = 4000, reasoning: str | None = None) -> M:
        prompt = Prompt(redact(system), redact(user), images or [], max_tokens, reasoning)
        return await self._first(f"json {model.__name__}", lambda p: p.json(prompt, model, tier), tier)


llm = Router()

__all__ = ["llm", "Router", "Image", "LLMUnavailable", "Tier"]
