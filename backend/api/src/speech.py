"""Transcribe one recording with Deepgram's prerecorded audio endpoint."""

import math
from typing import Protocol

import httpx2

from src.schemas import Transcript

SPEECH_PATH = "/speech/transcribe"
AUDIO_TYPES = frozenset(
    {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav"}
)
SPEECH_FAILED = "The speech service could not transcribe that. Try again or type your question."


class SpeechError(Exception):
    """The speech service failed to return a usable transcript."""


class Transcriber(Protocol):
    """The speech provider used by the server."""

    async def transcribe(self, audio: bytes, content_type: str) -> Transcript:
        """Transcribe one recording in an accepted audio format."""
        ...


def _number(value: object) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SpeechError(SPEECH_FAILED)
    if isinstance(value, float) and not math.isfinite(value):
        raise SpeechError(SPEECH_FAILED)
    return value


class DeepgramTranscriber:
    """Send raw recordings to the configured Deepgram endpoint."""

    def __init__(
        self, *, client: httpx2.AsyncClient, base_url: str, api_key: str, model: str, language: str
    ) -> None:
        self._client = client
        self._url = base_url.rstrip("/") + "/v1/listen"
        self._key = api_key
        self._params = {"model": model, "smart_format": "true", "language": language}

    async def transcribe(self, audio: bytes, content_type: str) -> Transcript:
        """Return the first alternative with bounded text, confidence and duration."""
        try:
            response = await self._client.post(
                self._url,
                params=self._params,
                headers={"Authorization": f"Token {self._key}", "Content-Type": content_type},
                content=audio,
                follow_redirects=False,
            )
            if response.status_code != 200:
                raise SpeechError(SPEECH_FAILED)
            body = response.json()
            alternative = body["results"]["channels"][0]["alternatives"][0]
            text = alternative["transcript"]
            if not isinstance(text, str):
                raise SpeechError(SPEECH_FAILED)
            confidence = _number(alternative["confidence"])
            seconds = _number(body["metadata"]["duration"])
            return Transcript(
                transcript=text[:2000],
                confidence=max(0, min(1, confidence)),
                duration_ms=round(max(0, min(120, seconds)) * 1000),
            )
        except (httpx2.HTTPError, LookupError, TypeError, ValueError, RecursionError) as exc:
            raise SpeechError(SPEECH_FAILED) from exc
