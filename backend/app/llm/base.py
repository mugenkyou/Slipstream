from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

Tier = Literal["smart", "fast", "pilot", "vision"]     # the role a model is asked to play
M = TypeVar("M", bound=BaseModel)


class LLMUnavailable(RuntimeError):
    """No configured provider could serve the request."""


@dataclass
class Image:
    data_b64: str
    media_type: str = "image/jpeg"


@dataclass
class Prompt:
    system: str
    user: str
    images: list[Image] = field(default_factory=list)
    max_tokens: int = 4000
    reasoning: str | None = None     # 'off' for latency-critical classification/extraction; None = model default


class Provider(Protocol):
    name: str

    def configured(self) -> bool: ...

    async def text(self, prompt: Prompt, tier: Tier) -> str: ...

    async def json(self, prompt: Prompt, model: type[M], tier: Tier) -> M: ...


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json_model(raw: str, model: type[M]) -> M:
    """Validate a model's JSON reply, tolerating code fences and leading prose."""
    text = raw.strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    try:
        return model.model_validate_json(text)
    except ValidationError:
        return model.model_validate(json.loads(text))


def schema_instruction(model: type[BaseModel]) -> str:
    return ("Respond with ONLY a single JSON object (no prose, no code fences) that validates against this "
            f"JSON Schema:\n{json.dumps(model.model_json_schema(), ensure_ascii=False)}")
