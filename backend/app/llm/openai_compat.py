"""OpenAI (GPT), any OpenAI-compatible endpoint (OpenRouter, Gemini, Sarvam...) and a local Ollama server."""

from __future__ import annotations

import logging

from openai import AsyncOpenAI, BadRequestError

from ..config import settings
from .base import M, Prompt, Tier, parse_json_model, schema_instruction

log = logging.getLogger("equal.llm.openai")


class OpenAICompatible:
    def __init__(self, name: str, api_key: str, smart: str, fast: str, base_url: str | None = None, *,
                 pilot: str = "", vision: str = "", timeout: float = 120) -> None:
        self.name = name
        self._api_key = api_key
        self._smart = smart
        self._fast = fast or smart
        self._base_url = base_url or None
        self._pilot, self._vision, self._timeout = pilot, vision, timeout
        self._client: AsyncOpenAI | None = None
        self._retries = 2
        if "generativelanguage.googleapis.com" in (base_url or ""):     # a busy Gemini model hung requests for 180 s
            self._timeout, self._retries = min(timeout, 30), 0
        self._json_mode = True
        self._low_usage = name == "openai" and settings.openai_low_usage

    def configured(self) -> bool:
        return bool(self._api_key and self._smart)

    def model(self, role: Tier) -> str:
        return {"fast": self._fast, "pilot": self._pilot, "vision": self._vision}.get(role) or self._smart

    @property
    def base_url(self) -> str:
        return self._base_url or ""

    def _get(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(api_key=self._api_key, base_url=self._base_url, timeout=self._timeout,
                                       max_retries=0 if self._low_usage else self._retries)
        return self._client

    def _messages(self, prompt: Prompt, system_extra: str = "") -> list[dict]:
        user: list[dict] | str
        if prompt.images:
            user = [{"type": "image_url", "image_url": {"url": f"data:{im.media_type};base64,{im.data_b64}"}}
                    for im in prompt.images]
            user.append({"type": "text", "text": prompt.user})
        else:
            user = prompt.user
        system = prompt.system + (("\n\n" + system_extra) if system_extra else "")
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    # reasoning_effort values by model generation; the first one the model accepts is remembered
    _EFFORTS = ("none", "minimal", "low")
    _effort_ok: str | None = None
    _effort_unsupported = False

    async def _complete(self, messages: list[dict], tier: Tier, max_tokens: int, json_mode: bool,
                        reasoning: str | None = None) -> str:
        kwargs: dict = {
            "model": self.model(tier),
            "messages": messages,
            "max_completion_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if reasoning == "off" and self.name == "openai" and not self._effort_unsupported:
            candidates = [self._effort_ok] if self._effort_ok else list(self._EFFORTS)
            for effort in candidates:
                try:
                    resp = await self._get().chat.completions.create(**kwargs, reasoning_effort=effort)
                    self._effort_ok = effort
                    return (resp.choices[0].message.content or "").strip()
                except BadRequestError as e:
                    if "reasoning" not in str(e).lower():
                        raise
            self._effort_unsupported = True      # not a reasoning model: nothing to turn off
        resp = await self._get().chat.completions.create(**kwargs)
        return (resp.choices[0].message.content or "").strip()

    async def text(self, prompt: Prompt, tier: Tier) -> str:
        budget = prompt.max_tokens if self._low_usage else max(prompt.max_tokens, 2000)
        return await self._complete(self._messages(prompt), tier, budget, False)

    async def json(self, prompt: Prompt, model: type[M], tier: Tier) -> M:
        messages = self._messages(prompt, schema_instruction(model))
        if self._low_usage:
            raw = await self._complete(messages, tier, prompt.max_tokens, True, prompt.reasoning)
            return parse_json_model(raw, model)
        budget = max(prompt.max_tokens, 6000)
        try:
            raw = await self._complete(messages, tier, budget, self._json_mode, prompt.reasoning)
        except BadRequestError:
            if not self._json_mode:
                raise
            self._json_mode = False  # endpoint doesn't support response_format; rely on the prompt
            raw = await self._complete(messages, tier, budget, False)
        try:
            return parse_json_model(raw, model)
        except Exception as first_error:
            messages += [{"role": "assistant", "content": raw},
                         {"role": "user", "content": f"That JSON was invalid ({first_error}). Reply again with only the corrected JSON object."}]
            raw = await self._complete(messages, tier, budget, self._json_mode)
            return parse_json_model(raw, model)


def openai_provider() -> OpenAICompatible:
    return OpenAICompatible("openai", settings.openai_api_key, settings.openai_smart_model, settings.openai_fast_model,
                            pilot=settings.openai_pilot_model, vision=settings.openai_vision_model)


def compat_provider() -> OpenAICompatible:
    return OpenAICompatible("compat", settings.compat_api_key, settings.compat_smart_model,
                            settings.compat_fast_model, settings.compat_base_url,
                            pilot=settings.compat_pilot_model, vision=settings.compat_vision_model)


def ollama_provider() -> OpenAICompatible:
    """Ollama speaks the OpenAI API at /v1 and ignores the key."""
    return OpenAICompatible("ollama", "ollama", settings.ollama_smart_model, settings.ollama_fast_model,
                            settings.ollama_base_url.rstrip("/") + "/v1", pilot=settings.ollama_pilot_model,
                            vision=settings.ollama_vision_model, timeout=settings.ollama_timeout_s)
