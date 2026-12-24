"""What runs each capability, and what it could run on: an honest map for the Providers screen and the pitch.

Each capability lists its options as an API (someone else's servers) or self-hosted (yours), whether the option is configured
now, and whether it has been built and tested here. Nothing in this module switches anything: providers are chosen in `.env`.
Self-hosted Indic speech and a hosted LLM are NOT running (there is no GPU in the account); the layer is ready for an
OpenAI-compatible endpoint (for example vLLM) and the other self-hosted options are marked planned."""

from __future__ import annotations

from . import phone, ui_prefs, wake_ear
from .config import settings


def _opt(id: str, label: str, kind: str, ready: bool, status: str, env: str = "") -> dict:
    return {"id": id, "label": label, "kind": kind, "ready": ready, "status": status, "env": env}


def capabilities() -> list[dict]:
    from .llm import llm
    llm_active = llm.active()
    health = {h["name"]: h for h in llm.health()}

    def state(name: str, idle: str) -> str:
        h = health.get(name)
        if not h or not h["configured"]:
            return idle
        if not h["available"]:
            return f"unavailable after repeated failures, retrying in {h['retry_in_s']} s"
        role = ("active (fallback)" if h["fallback"] else "active") if h["active"] else "standby"
        return f"{role}: " + ", ".join(f"{r} {m}" for r, m in h["models"].items() if r in ("smart", "fast"))
    hands = bool((phone.status().get("info") or {}).get("hands")) if phone.status().get("online") else False
    voice_sarvam = settings.voice_provider == "sarvam" and bool(settings.sarvam_api_key)
    voice_openai = settings.voice_provider == "openai" and bool(settings.openai_api_key)
    mem0 = bool(settings.mem0_url and settings.mem0_token)
    engine, ear = ui_prefs.get()["stt_engine"], wake_ear.installed()
    hosted = settings.voice_provider if (voice_sarvam or voice_openai) else "none"
    return [
        {"id": "llm", "name": "Language model", "where": "backend", "current": ", ".join(llm_active) or "none",
         "options": [
             _opt("openai", "OpenAI API", "api", "openai" in llm_active, state("openai", "needs OPENAI_API_KEY"), "LLM_PROVIDERS, OPENAI_API_KEY"),
             _opt("bedrock", "AWS Bedrock", "api", "bedrock" in llm_active, state("bedrock", "available if configured"), "LLM_PROVIDERS, AWS keys"),
             _opt("compat", "Self-hosted (vLLM or any OpenAI-compatible server, for example Qwen)", "self-hosted", "compat" in llm_active,
                  state("compat", "ready: set COMPAT_BASE_URL; not run here (no GPU in the account)"), "LLM_PROVIDERS=compat, COMPAT_BASE_URL"),
             _opt("ollama", "Local model on this PC (Ollama)", "self-hosted", "ollama" in llm_active,
                  state("ollama", "set OLLAMA_MODEL and add ollama to LLM_PROVIDERS"), "OLLAMA_BASE_URL, OLLAMA_MODEL"),
         ]},
        {"id": "stt", "name": "Speech to text", "where": "backend",
         "current": (wake_ear.ear.using.get("engine") or engine) if ear and engine != "cloud" else hosted,
         "options": [
             _opt("sarvam", f"Sarvam ({settings.sarvam_stt_model})", "api", voice_sarvam, "in use and tested" if voice_sarvam else "needs SARVAM_API_KEY", "VOICE_PROVIDER=sarvam"),
             _opt("openai", "OpenAI transcription", "api", voice_openai, "available if configured", "VOICE_PROVIDER=openai"),
             _opt("local", "Moonshine or Whisper on this PC (English)", "self-hosted", ear,
                  "chosen in Settings > Voice and audio" if ear else "not installed: Settings > Voice and audio", ""),
             _opt("self", "Self-hosted Indic model", "self-hosted", False, "planned: not built", ""),
         ]},
        {"id": "tts", "name": "Text to speech", "where": "backend", "current": settings.voice_provider if (voice_sarvam or voice_openai) else "none",
         "options": [
             _opt("sarvam", f"Sarvam ({settings.sarvam_tts_model})", "api", voice_sarvam, "in use and tested" if voice_sarvam else "needs SARVAM_API_KEY", "VOICE_PROVIDER=sarvam"),
             _opt("openai", "OpenAI speech", "api", voice_openai, "available if configured", "VOICE_PROVIDER=openai"),
             _opt("self", "Self-hosted (an open Indic voice such as Hima or Indic Parler-TTS)", "self-hosted", False, "planned: needs a GPU server", ""),
         ]},
        {"id": "s2s", "name": "Speech to speech", "where": "backend", "current": "not used (speech to text, model, text to speech)",
         "options": [
             _opt("pipeline", "Three steps: Sarvam speech to text, language model, Sarvam text to speech", "api", voice_sarvam, "in use and tested" if voice_sarvam else "needs SARVAM_API_KEY", ""),
             _opt("self", "Self-hosted end-to-end voice model (for example Qwen2.5-Omni)", "self-hosted", False, "planned: needs a GPU server", ""),
         ]},
        {"id": "memory", "name": "Memory", "where": "backend", "selfhosted_only": True,
         "note": "Memory always runs on your own server: nothing is sent to a hosted memory service.",
         "current": "local" + (" + Mem0" if mem0 else ""),
         "options": [
             _opt("local", "Local database with on-device embeddings", "self-hosted", True, "in use and tested", "default"),
             _opt("mem0", "Mem0 index (your own service)", "self-hosted", mem0, "connected" if mem0 else "optional: set MEM0_URL and MEM0_TOKEN; recall not reliable yet"),
             _opt("postgres", "Postgres (many accounts)", "self-hosted", False, "staging only", "DATABASE_URL"),
         ]},
        {"id": "browser", "name": "Browser use", "where": "pc", "selfhosted_only": True,
         "note": "Browser use runs on your own PC (or your own cloud browser): pages are opened where you are already signed in.",
         "current": settings.browser_mode,
         "options": [
             _opt("local", "Browser on your PC (your default browser)", "self-hosted", settings.browser_mode == "local", "in use and tested", "BROWSER_MODE=local"),
             _opt("agentcore", "Managed cloud browser (AWS AgentCore)", "api", settings.browser_mode == "agentcore", "available if configured", "BROWSER_MODE=agentcore"),
         ]},
        {"id": "access_phone", "name": "Phone control (accessibility)", "where": "mobile", "current": "Android accessibility service",
         "options": [
             _opt("hands", "Slipstream Phone hands (Android accessibility service)", "self-hosted", hands,
                  "on and connected" if hands else "turn on in Settings > Accessibility > Slipstream; offline now" if not phone.status().get("online") else "phone online, accessibility off", ""),
         ]},
        _pc_control(),
    ]


def _pc_control() -> dict:
    from . import mcp_hub
    pc = mcp_hub.status().get(mcp_hub.PC_SERVER, {"status": "off", "tools": 0})
    ready = pc["status"] == "ready"
    state = (f"connected: {pc['tools']} tools" if ready else "starting (the first start downloads it)" if pc["status"] == "starting"
             else "off: Windows only, set PC_CONTROL=1" if pc["status"] == "off" else pc["status"])
    return {"id": "access_pc", "name": "PC control (accessibility)", "where": "pc",
            "current": "any app, file and setting (Windows-MCP)" if ready else "browser actions only",
            "options": [
                _opt("windows_mcp", "Windows-MCP: open apps, read each window's buttons, click and type (asks before changes)",
                     "self-hosted", ready, state, "PC_CONTROL, PC_CONTROL_COMMAND"),
                _opt("browser", "Open and drive pages in your browser", "self-hosted", True, "in use and tested", ""),
            ]}
