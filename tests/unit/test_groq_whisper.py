"""Speech to text: forwarded, never stored, and every refusal is a sentence a person can read."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.services.speech import groq_whisper as t

AUDIO = b"x" * 2000


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")


class TestTranscribe:
    @respx.mock
    async def test_returns_the_text(self, key):
        route = respx.post(t.URL).mock(
            return_value=httpx.Response(200, json={"text": " hello there "})
        )
        assert await t.transcribe(AUDIO, "audio/webm;codecs=opus") == "hello there"
        assert b"whisper-large-v3-turbo" in route.calls[0].request.content

    async def test_no_key_means_unavailable(self, monkeypatch):
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        assert t.available() is False
        with pytest.raises(t.TranscribeUnavailable):
            await t.transcribe(AUDIO, "audio/webm")

    async def test_too_short_and_too_long_are_refused_before_any_request(self, key):
        with pytest.raises(t.TranscribeFailed):
            await t.transcribe(b"x", "audio/webm")
        with pytest.raises(t.TranscribeFailed):
            await t.transcribe(b"x" * (t.MAX_AUDIO_BYTES + 1), "audio/webm")

    @respx.mock
    async def test_a_rate_limit_is_a_readable_sentence(self, key):
        respx.post(t.URL).mock(return_value=httpx.Response(429, json={}))
        with pytest.raises(t.TranscribeFailed, match="Type this answer"):
            await t.transcribe(AUDIO, "audio/webm")

    @respx.mock
    async def test_silence_returns_a_sentence_not_an_empty_answer(self, key):
        respx.post(t.URL).mock(return_value=httpx.Response(200, json={"text": "  "}))
        with pytest.raises(t.TranscribeFailed, match="No speech"):
            await t.transcribe(AUDIO, "audio/webm")
