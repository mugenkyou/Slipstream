"""Runtime configuration. Everything is read from environment variables (.env at repo root)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
if os.getenv("SLIPSTREAM_ENV_FILE"):              # the installed app keeps .env with the user's data
    load_dotenv(os.environ["SLIPSTREAM_ENV_FILE"])
load_dotenv(REPO_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    v = _env(name, "1" if default else "0").lower()
    return v in ("1", "true", "yes", "on")


class Settings:
    app_env = _env("APP_ENV", "development")
    host = _env("HOST", "0.0.0.0")
    port = _int("PORT", 8080)
    # Shared secret the Android app sends as `X-Equal-Token` (device pairing). Empty = open (dev only).
    app_token = _env("APP_TOKEN")
    token_generated = False      # set when this PC made the token itself
    public_base_url = _env("PUBLIC_BASE_URL")  # e.g. https://equal.example.com, used in artifact links
    slipstream_remote_enabled = _bool("SLIPSTREAM_REMOTE_ENABLED", False)
    mem0_url = _env("MEM0_URL").rstrip("/")
    mem0_token = _env("MEM0_TOKEN")
    # What the phone may copy to this server. SMS and call log are OFF unless you turn them on in .env: they hold bank messages
    # and who you talk to. Contacts and calendar stay on (messaging and Today need them).
    context_sync_sms = _env("CONTEXT_SYNC_SMS", "0") == "1"
    context_sync_calls = _env("CONTEXT_SYNC_CALLS", "0") == "1"
    calendar_ics_url = _env("CALENDAR_ICS_URL")      # Google Calendar "secret address in iCal format" (a secret)

    data_dir = Path(_env("DATA_DIR", str(BACKEND_DIR / "data")))
    db_path = Path(_env("DATABASE_PATH", str(data_dir / "equal_companion.db")))
    artifacts_dir = data_dir / "artifacts"

    # ---- LLM routing -------------------------------------------------------
    # Ordered provider chain; the first one that is configured and succeeds wins.
    llm_providers = [p.strip() for p in _env("LLM_PROVIDERS", "bedrock,openai,compat,ollama").split(",") if p.strip()]

    aws_region = _env("AWS_REGION", _env("AWS_DEFAULT_REGION", "us-east-1"))
    bedrock_smart_model = _env("BEDROCK_SMART_MODEL", "anthropic.claude-opus-5-5")
    bedrock_fast_model = _env("BEDROCK_FAST_MODEL", "anthropic.claude-haiku-5-5")

    openai_api_key = _env("OPENAI_API_KEY")
    openai_smart_model = _env("OPENAI_SMART_MODEL", "gpt-5")
    openai_fast_model = _env("OPENAI_FAST_MODEL", "gpt-5-mini")
    openai_low_usage = _bool("OPENAI_LOW_USAGE", False)

    # Any OpenAI-compatible endpoint (OpenRouter, Gemini's OpenAI endpoint, Sarvam, ...)
    compat_base_url = _env("COMPAT_BASE_URL")
    compat_api_key = _env("COMPAT_API_KEY")
    compat_smart_model = _env("COMPAT_SMART_MODEL")
    compat_fast_model = _env("COMPAT_FAST_MODEL")
    # A Gemini key on its own fills the empty compatible-server slot; a configured server always wins.
    gemini_api_key = _env("GEMINI_API_KEY") or _env("GEMINI_KEY") or _env("gemini_key")
    if gemini_api_key and not (compat_base_url or compat_api_key):
        compat_base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
        compat_api_key = gemini_api_key
        compat_smart_model = compat_smart_model or _env("GEMINI_MODEL", "gemini-3.5-flash-lite")
        compat_fast_model = compat_fast_model or compat_smart_model

    # A model server on this PC (Ollama). Off until a model is named: nothing is assumed to be installed.
    ollama_base_url = _env("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_smart_model = _env("OLLAMA_SMART_MODEL", _env("OLLAMA_MODEL"))
    ollama_fast_model = _env("OLLAMA_FAST_MODEL")
    ollama_timeout_s = _int("OLLAMA_TIMEOUT_S", 120)

    # Optional models for later desktop driving and screen reading; each falls back to the provider's smart model.
    openai_pilot_model, openai_vision_model = _env("OPENAI_PILOT_MODEL"), _env("OPENAI_VISION_MODEL")
    compat_pilot_model, compat_vision_model = _env("COMPAT_PILOT_MODEL"), _env("COMPAT_VISION_MODEL")
    ollama_pilot_model, ollama_vision_model = _env("OLLAMA_PILOT_MODEL"), _env("OLLAMA_VISION_MODEL")

    llm_breaker_failures = _int("LLM_BREAKER_FAILURES", 3)
    llm_breaker_window_s = _int("LLM_BREAKER_WINDOW_S", 60)
    llm_breaker_cooldown_s = _int("LLM_BREAKER_COOLDOWN_S", 120)

    # ---- Voice ------------------------------------------------------------
    voice_provider = _env("VOICE_PROVIDER", "sarvam").lower()
    voice_live_enabled = _bool("VOICE_LIVE_ENABLED", voice_provider != "openai")
    openai_stt_model = _env("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe")
    openai_tts_model = _env("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
    openai_tts_voice = _env("OPENAI_TTS_VOICE", "nova")
    sarvam_api_key = _env("SARVAM_API_KEY")
    sarvam_stt_model = _env("SARVAM_STT_MODEL", "saaras:v4")
    sarvam_stt_mode = _env("SARVAM_STT_MODE", "codemix")
    sarvam_tts_model = _env("SARVAM_TTS_MODEL", "bulbul:v4-flash")
    sarvam_tts_speaker = _env("SARVAM_TTS_SPEAKER", "sanchita_en_companion" if sarvam_tts_model == "bulbul:v4-flash" else "")

    # ---- Tools -------------------------------------------------------------
    tavily_api_key = _env("TAVILY_API_KEY")
    # local = headed Chromium on this machine; agentcore = AWS Bedrock AgentCore managed browser
    browser_mode = _env("BROWSER_MODE", "local")
    browser_headless = _bool("BROWSER_HEADLESS", False)
    # Browser Use runs model-written Python on this PC: no action inside a run can be checked. Off unless chosen.
    browser_use_code = _bool("BROWSER_USE_CODE", False)
    pilot_max_looks = _int("PILOT_MAX_LOOKS", 12)     # 8 was too few: six button presses plus one correction used them up
    pilot_max_actions = _int("PILOT_MAX_ACTIONS", 25)
    pilot_max_seconds = _int("PILOT_MAX_SECONDS", 120)
    pilot_settle_s = 0.8
    vision_cloud = _bool("VISION_CLOUD", False)        # screenshots leave this PC only when chosen
    agentcore_browser_id = _env("AGENTCORE_BROWSER_ID", "aws.browser.v1")
    browser_max_steps = _int("BROWSER_MAX_STEPS", 12)

    # ---- Concurrency / lifecycle (PRD 3.5) --------------------------------
    voice_languages = [x.strip() for x in _env("VOICE_LANGUAGES", "te-IN,en-IN").split(",") if x.strip()]
    groww_api_key = _env("GROWW_API_KEY")               # Groww (broker): the user adds these to .env themselves
    groww_api_secret = _env("GROWW_API_SECRET")
    groww_totp_token = _env("GROWW_TOTP_TOKEN")         # optional no-expiry flow
    groww_totp_secret = _env("GROWW_TOTP_SECRET")
    groww_orders_enabled = _bool("GROWW_ORDERS_ENABLED", False)   # master switch, OFF until you set it to 1; every order still needs your Yes
    groww_max_order_value = float(_env("GROWW_MAX_ORDER_VALUE", "25000") or 25000)    # rupees per order, hard cap
    agent_mode = _bool("AGENT_MODE", True)             # typed requests go through the tool-calling agent
    max_active_agents = _int("AGENT_MAX_CONCURRENCY", 5)   # at most 5 agents run at once; others queue for a slot
    max_browser_workers = _int("BROWSER_MAX_CONCURRENCY", 5)
    task_timeout_s = _int("TASK_TIMEOUT_SECONDS", 600)
    worker_retries = _int("WORKER_RETRIES", 2)
    approval_timeout_s = _int("APPROVAL_TIMEOUT_SECONDS", 300)

    telephony_enabled = _bool("TELEPHONY_ENABLED", False)

    # ---- Live voice (self-hosted LiveKit OSS server; dev mode defaults) -------
    livekit_url = _env("LIVEKIT_URL", "ws://127.0.0.1:7880")
    livekit_public_url = _env("LIVEKIT_PUBLIC_URL")   # what phones on the LAN use, e.g. ws://192.168.1.20:7880
    livekit_api_key = _env("LIVEKIT_API_KEY", "devkey")
    livekit_api_secret = _env("LIVEKIT_API_SECRET", "secret")
    seed_demo = _bool("SEED_DEMO", False)              # demo people/bills only when explicitly asked for

    # ---- Desktop on your phone ---------------------------------------------

    # ---- Email (SMTP send + IMAP read; Gmail + App Password by default) -------
    email_address = _env("EMAIL_ADDRESS")
    email_password = _env("EMAIL_APP_PASSWORD")
    email_from_name = _env("EMAIL_FROM_NAME", "Slipstream")
    smtp_host = _env("SMTP_HOST", "smtp.gmail.com")
    smtp_port = _int("SMTP_PORT", 465)
    imap_host = _env("IMAP_HOST", "imap.gmail.com")


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
