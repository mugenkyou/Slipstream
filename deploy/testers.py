"""One private Slipstream per tester: their own container, their own empty data, their own web address and their own token.

The owner's copy holds the owner's chats, memory and profile, and its token opens all of it, so that token is never shared. A
tester instead gets   https://<name>.<domain>/?token=<their own token>   : a separate process with a separate data volume, no mail,
no Groww, no calendar and no link to the owner's memory service. Two testers cannot see each other, and neither can see the owner.
publish.py calls render() on every deploy, so adding a tester never disturbs the others."""

from __future__ import annotations

import re

# What a tester's copy gets from the shared settings. Only the model, speech and search keys: nothing personal.
_SHARED_ENV = ("OPENAI_API_KEY", "OPENAI_FAST_MODEL", "TAVILY_API_KEY", "VOICE_PROVIDER", "SARVAM_API_KEY", "SARVAM_STT_MODEL",
               "SARVAM_STT_MODE", "SARVAM_TTS_MODEL", "SARVAM_TTS_SPEAKER")


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]", "", (name or "").lower())[:14]
    if not s:
        raise ValueError("A tester name needs letters or numbers.")
    if s in {"www", "api", "livekit", "admin", "owner", "app"}:
        raise ValueError(f"'{s}' is reserved; pick another name.")
    return s


def env_name(name: str) -> str:
    return f"TESTER_{slug(name).upper()}_TOKEN"


def host(name: str, domain: str) -> str:
    return f"{slug(name)}.{domain}"


def render(testers: list[str], domain: str, base_caddyfile: str) -> tuple[str, str]:
    """(compose override, Caddyfile) for these testers."""
    services, volumes, blocks = [], [], []
    for name in testers:
        s = slug(name)
        services.append(f"""  t-{s}:
    image: slipstream-backend
    init: true
    restart: unless-stopped
    mem_limit: 500m
    environment:
      APP_ENV: production
      ANONYMIZED_TELEMETRY: "false"
      APP_TOKEN: ${{{env_name(name)}:?Set {env_name(name)}}}
      PUBLIC_BASE_URL: https://{host(name, domain)}
      SLIPSTREAM_REMOTE_ENABLED: "0"
      LLM_PROVIDERS: openai
      OPENAI_API_KEY: ${{OPENAI_API_KEY:?Set OPENAI_API_KEY}}
      OPENAI_FAST_MODEL: ${{OPENAI_FAST_MODEL:-gpt-6-luna}}
      OPENAI_SMART_MODEL: ${{OPENAI_FAST_MODEL:-gpt-6-luna}}
      OPENAI_LOW_USAGE: "1"
      WORKER_RETRIES: "0"
      VOICE_PROVIDER: ${{VOICE_PROVIDER:-openai}}
      SARVAM_API_KEY: ${{SARVAM_API_KEY:-}}
      SARVAM_STT_MODEL: ${{SARVAM_STT_MODEL:-saaras:v4}}
      SARVAM_STT_MODE: ${{SARVAM_STT_MODE:-codemix}}
      SARVAM_TTS_MODEL: ${{SARVAM_TTS_MODEL:-bulbul:v4-flash}}
      SARVAM_TTS_SPEAKER: ${{SARVAM_TTS_SPEAKER:-sanchita_en_companion}}
      VOICE_LIVE_ENABLED: "0"
      TAVILY_API_KEY: ${{TAVILY_API_KEY:-}}
      EMBEDDINGS: "0"
    volumes:
      - t-{s}-data:/data
      - ../web/dist:/web/dist:ro
    shm_size: 256m
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"]
      interval: 15s
      timeout: 3s
      retries: 5
""")
        volumes.append(f"  t-{s}-data:")
        blocks.append(f"{host(name, domain)} {{\n    reverse_proxy t-{s}:8080\n}}\n")
    compose = "services:\n" + "\n".join(services) + "\nvolumes:\n" + "\n".join(volumes) + "\n"
    return compose, base_caddyfile.rstrip() + "\n\n" + "\n".join(blocks)
