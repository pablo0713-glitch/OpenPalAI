"""Optional recorded-audio transcription; transcripts enter the normal chat flow."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from core.capability_registry import registry
import httpx
from fastapi import APIRouter, File, UploadFile
from fastapi.responses import JSONResponse

MAX_AUDIO_BYTES = 10 * 1024 * 1024
_FORMATS = {
    "audio/webm": ".webm", "video/webm": ".webm",
    "audio/ogg": ".ogg", "audio/mp4": ".mp4",
    "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav",
}


@dataclass(frozen=True)
class VoiceConfig:
    enabled: bool = False
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "whisper-1"

    @classmethod
    def from_env(cls) -> "VoiceConfig":
        return cls(
            enabled=os.getenv("VOICE_ENABLED", "").lower() == "true",
            base_url=os.getenv("VOICE_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            api_key=os.getenv("VOICE_API_KEY", ""),
            model=os.getenv("VOICE_TRANSCRIPTION_MODEL", "whisper-1"),
        )


def create_voice_router(config: VoiceConfig | None = None, *, status=None) -> APIRouter:
    config = config or VoiceConfig.from_env()
    router = APIRouter()
    slots = asyncio.Semaphore(2)
    try:
        parsed = urlsplit(config.base_url)
        configured = bool(
            parsed.hostname and parsed.scheme in {"https", "http"} and config.model
            and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
        )
        hostname = parsed.hostname
    except ValueError:
        configured = False
        hostname = None
    # OpenAI requires a key; local compatible services may run without one.
    if hostname == "api.openai.com" and not config.api_key:
        configured = False

    capability = registry.voice(config.enabled, configured)
    if status is not None:
        status["Transcription service"] = capability.state

    @router.get("/command/voice/status")
    async def voice_status() -> dict:
        return {
            "enabled": config.enabled,
            "transcription_available": capability.allowed,
            "max_audio_bytes": MAX_AUDIO_BYTES,
            "max_recording_seconds": 60,
        }

    @router.post("/command/voice/transcribe")
    async def transcribe(audio: UploadFile = File(...)) -> JSONResponse:
        try:
            if not capability.allowed:
                return JSONResponse({"ok": False, "error": "Voice transcription is not configured. Enable it in Setup Step 4 and restart."}, status_code=503)
            media_type = (audio.content_type or "").split(";")[0].lower()
            if media_type not in _FORMATS:
                return JSONResponse({"ok": False, "error": "Unsupported audio format."}, status_code=415)
            content = await audio.read(MAX_AUDIO_BYTES + 1)
            if not content:
                return JSONResponse({"ok": False, "error": "The recording is empty."}, status_code=400)
            if len(content) > MAX_AUDIO_BYTES:
                return JSONResponse({"ok": False, "error": "Recording exceeds the 10 MB limit."}, status_code=413)
            headers = {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}
            async with slots, httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
                response = await client.post(
                    config.base_url + "/audio/transcriptions",
                    headers=headers,
                    data={"model": config.model},
                    files={"file": ("recording" + _FORMATS[media_type], content, media_type)},
                )
            if not response.is_success:
                registry.record(capability.id, False)
                return JSONResponse({"ok": False, "error": f"Transcription service returned HTTP {response.status_code}. Check voice credentials, model, and endpoint."}, status_code=502)
            data = response.json()
            text = data.get("text") if isinstance(data, dict) else None
            if not isinstance(text, str) or not text.strip():
                return JSONResponse({"ok": False, "error": "No speech was transcribed. Try recording again."}, status_code=422)
            registry.record(capability.id, True)
            return JSONResponse({"ok": True, "text": text.strip()[:16000]})
        except (httpx.HTTPError, ValueError):
            registry.record(capability.id, False)
            return JSONResponse({"ok": False, "error": "Transcription service unavailable or returned an invalid response. Check the voice configuration and network access."}, status_code=502)
        finally:
            await audio.close()

    return router
