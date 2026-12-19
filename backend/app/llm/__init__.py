"""Model router (PRD 8.1): an ordered provider chain with automatic fallback.

`smart` tier = planning, synthesis, browser reasoning. `fast` tier = extraction, classification, drafting.
"""

from __future__ import annotations

import logging

from ..config import settings
from .base import Image, LLMUnavailable, M, Prompt, Tier
from .claude_bedrock import ClaudeBedrock
from .openai_compat import compat_provider, openai_provider

log = logging.getLogger("equal.llm")

_REGISTRY = {"bedrock": ClaudeBedrock, "openai": openai_provider, "compat": compat_provider}


class Router:
    def __init__(self) -> None:
        self.providers = [_REGISTRY[n]() for n in settings.llm_providers if n in _REGISTRY]
        self.last_provider: str | None = None

    def active(self) -> list[str]:
        return [p.name for p in self.providers if p.configured()]

    async def text(self, system: str, user: str, *, tier: Tier = "smart", images: list[Image] | None = None,
                   max_tokens: int = 3000) -> str:
        prompt = Prompt(system, user, images or [], max_tokens)
        errors = []
        for p in self.providers:
            if not p.configured():
                continue
            try:
                out = await p.text(prompt, tier)
                self.last_provider = p.name
                return out
            except Exception as e:  # fall through to the next provider
                log.warning("provider %s failed (text): %s", p.name, e)
                errors.append(f"{p.name}: {e}")
        raise LLMUnavailable("; ".join(errors) or "no LLM provider configured")

    async def json(self, system: str, user: str, model: type[M], *, tier: Tier = "smart",
                   images: list[Image] | None = None, max_tokens: int = 4000, reasoning: str | None = None) -> M:
        prompt = Prompt(system, user, images or [], max_tokens, reasoning)
        errors = []
        for p in self.providers:
            if not p.configured():
                continue
            try:
                out = await p.json(prompt, model, tier)
                self.last_provider = p.name
                return out
            except Exception as e:
                log.warning("provider %s failed (json %s): %s", p.name, model.__name__, e)
                errors.append(f"{p.name}: {e}")
        raise LLMUnavailable("; ".join(errors) or "no LLM provider configured")


llm = Router()

__all__ = ["llm", "Router", "Image", "LLMUnavailable", "Tier"]
