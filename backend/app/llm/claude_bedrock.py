"""Claude on Amazon Bedrock via the Anthropic SDK's Bedrock Mantle client (Messages API)."""

from __future__ import annotations

import logging
import os

from ..config import settings
from .base import M, Prompt, Tier

log = logging.getLogger("equal.llm.bedrock")


class ClaudeBedrock:
    name = "bedrock"

    def __init__(self) -> None:
        self._client = None

    def configured(self) -> bool:
        if os.getenv("BEDROCK_ENABLED", "").lower() in ("0", "false", "no"):
            return False
        return any(os.getenv(k) for k in (
            "AWS_ACCESS_KEY_ID", "AWS_PROFILE", "AWS_BEARER_TOKEN_BEDROCK", "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
            "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_EXECUTION_ENV")) or os.getenv("BEDROCK_ENABLED", "").lower() in ("1", "true", "yes")

    def _get(self):
        if self._client is None:
            from anthropic import AsyncAnthropicBedrockMantle
            bedrock_api_key = os.getenv("AWS_BEARER_TOKEN_BEDROCK", "").strip() or None
            # A Bedrock API key (one value from the Bedrock console) or the standard AWS credential chain.
            self._client = AsyncAnthropicBedrockMantle(aws_region=settings.aws_region, api_key=bedrock_api_key)
        return self._client

    @staticmethod
    def _model(tier: Tier) -> str:
        return settings.bedrock_smart_model if tier == "smart" else settings.bedrock_fast_model

    @staticmethod
    def _content(prompt: Prompt) -> list[dict]:
        blocks: list[dict] = [
            {"type": "image", "source": {"type": "base64", "media_type": im.media_type, "data": im.data_b64}}
            for im in prompt.images
        ]
        blocks.append({"type": "text", "text": prompt.user})
        return blocks

    @staticmethod
    def _effort(tier: Tier) -> dict:
        return {"effort": "medium" if tier == "smart" else "low"}

    @staticmethod
    def _check(resp) -> None:
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"Claude declined the request ({getattr(resp, 'stop_details', None)})")

    async def text(self, prompt: Prompt, tier: Tier) -> str:
        resp = await self._get().messages.create(
            model=self._model(tier),
            max_tokens=max(prompt.max_tokens, 2000),
            system=prompt.system,
            output_config=self._effort(tier),
            messages=[{"role": "user", "content": self._content(prompt)}],
        )
        self._check(resp)
        return "".join(b.text for b in resp.content if b.type == "text").strip()

    async def json(self, prompt: Prompt, model: type[M], tier: Tier) -> M:
        resp = await self._get().messages.parse(
            model=self._model(tier),
            max_tokens=max(prompt.max_tokens, 4000),
            system=prompt.system,
            output_config=self._effort(tier),
            messages=[{"role": "user", "content": self._content(prompt)}],
            output_format=model,
        )
        self._check(resp)
        if resp.parsed_output is None:
            raise RuntimeError("Claude returned no structured output")
        return resp.parsed_output
