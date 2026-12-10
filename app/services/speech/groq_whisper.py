"""Speech to text for the Interview Room, on Groq's free Whisper endpoint (ADR-110).

The browser records one answer and sends it here; the words come back and then follow the same
path as a typed answer. **Audio is never stored**: it is forwarded, transcribed and dropped, and
only the transcript is kept (as the answer, like typed text). It uses the Groq key the LLM chain
already holds (one account, hard rule 8) and the free tier (no spend, hard rule 5).
"""

from __future__ import annotations

import os

import httpx

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3-turbo"
MAX_AUDIO_BYTES = 6 * 1024 * 1024  # about three minutes of speech as webm/opus
MIN_AUDIO_BYTES = 800
TIMEOUT_S = 20.0

_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3"}


class TranscribeUnavailable(Exception):
    """No key is configured: the caller falls back to the browser's own recogniser."""


class TranscribeFailed(Exception):
    """The provider refused or timed out; the message is safe to show."""


def available() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


async def transcribe(
    audio: bytes, content_type: str, *, language: str = "en", http: httpx.AsyncClient | None = None
) -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise TranscribeUnavailable("Speech transcription is not configured.")
    if len(audio) < MIN_AUDIO_BYTES:
        raise TranscribeFailed("That recording was too short to hear.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise TranscribeFailed("That recording is too long. Keep an answer under three minutes.")
    base = (content_type or "audio/webm").split(";")[0].strip().lower()
    ext = _EXT.get(base, "webm")
    client = http or httpx.AsyncClient(timeout=TIMEOUT_S)
    try:
        response = await client.post(
            URL,
            headers={"Authorization": f"Bearer {key}"},
            data={
                "model": MODEL,
                "language": language,
                "response_format": "json",
                "temperature": "0",
            },
            files={"file": (f"answer.{ext}", audio, base)},
        )
    except httpx.HTTPError as exc:
        raise TranscribeFailed("The transcription service did not answer in time.") from exc
    finally:
        if http is None:
            await client.aclose()
    if response.status_code == 429:
        raise TranscribeFailed("The free transcription limit is reached. Type this answer instead.")
    if response.status_code >= 400:
        raise TranscribeFailed(
            f"The transcription service refused this audio ({response.status_code})."
        )
    text = str(response.json().get("text", "")).strip()
    if not text:
        raise TranscribeFailed("No speech was heard. Try again a little closer to the microphone.")
    return text
