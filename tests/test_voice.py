"""Run with python -m unittest discover -s tests -p test_voice.py."""
import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from interfaces.voice import MAX_AUDIO_BYTES, VoiceConfig, create_voice_router


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, config, *, content=b"recording", media="audio/webm", result=None):
        app = FastAPI()
        app.include_router(create_voice_router(config))
        calls = []

        def provider(request):
            calls.append(request)
            return result or httpx.Response(200, json={"text": " A transcript. "})

        real_client = httpx.AsyncClient
        def provider_client(**kwargs):
            return real_client(transport=httpx.MockTransport(provider), **kwargs)

        async with real_client(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            status = (await client.get("/command/voice/status")).json()
            with patch("interfaces.voice.httpx.AsyncClient", side_effect=provider_client):
                response = await client.post("/command/voice/transcribe", files={
                    "audio": ("untrusted-name", content, media),
                })
        return status, response, calls

    async def test_disabled_and_missing_key(self):
        for config in [VoiceConfig(), VoiceConfig(enabled=True)]:
            status, response, calls = await self.request(config)
            self.assertFalse(status["transcription_available"])
            self.assertEqual(response.status_code, 503)
            self.assertEqual(calls, [])

    async def test_transcription_separate_from_chat_and_secret_not_exposed(self):
        status, response, calls = await self.request(VoiceConfig(enabled=True, api_key="test-secret"))
        self.assertNotIn("test-secret", str(status))
        self.assertEqual(response.json(), {"ok": True, "text": "A transcript."})
        self.assertEqual(len(calls), 1)
        self.assertEqual(str(calls[0].url), "https://api.openai.com/v1/audio/transcriptions")
        self.assertEqual(calls[0].headers["Authorization"], "Bearer test-secret")
        self.assertIn(b"whisper-1", calls[0].content)
        self.assertIn(b"recording.webm", calls[0].content)

    async def test_local_service_without_key(self):
        _, response, calls = await self.request(VoiceConfig(
            enabled=True, base_url="http://localhost:9000/v1", model="local-whisper",
        ))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("authorization", calls[0].headers)
        self.assertIn(b"local-whisper", calls[0].content)

    async def test_invalid_endpoint_does_not_break_chat_startup(self):
        for url in ["http://[broken", "file:///tmp/transcribe", "https://example.com/v1?key=secret"]:
            status, response, calls = await self.request(VoiceConfig(enabled=True, base_url=url))
            self.assertFalse(status["transcription_available"])
            self.assertEqual(response.status_code, 503)
            self.assertEqual(calls, [])

    async def test_rejects_invalid_uploads_without_provider_request(self):
        config = VoiceConfig(enabled=True, api_key="test")
        for content, media, expected in [
            (b"", "audio/webm", 400),
            (b"not audio", "text/plain", 415),
            (b"x" * (MAX_AUDIO_BYTES + 1), "audio/webm", 413),
        ]:
            with self.subTest(expected=expected):
                _, response, calls = await self.request(config, content=content, media=media)
                self.assertEqual(response.status_code, expected)
                self.assertEqual(calls, [])

    async def test_provider_failure_and_empty_transcript(self):
        for result, expected in [
            (httpx.Response(401, text="private provider details"), 502),
            (httpx.Response(200, json={"text": ""}), 422),
            (httpx.Response(200, text="bad json"), 502),
            (httpx.Response(200, json=["unexpected"]), 422),
        ]:
            with self.subTest(expected=expected):
                _, response, _ = await self.request(VoiceConfig(enabled=True, api_key="secret"), result=result)
                self.assertEqual(response.status_code, expected)
                self.assertNotIn("private provider details", response.text)
                self.assertNotIn("secret", response.text)
