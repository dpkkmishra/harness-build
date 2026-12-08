"""Public transcription admission, from origin through the daily spending cap."""

from datetime import date
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from starlette.testclient import TestClient

from src import create_app
from src.schemas import Transcript
from src.settings import Settings
from src.speech import SpeechError

from .test_session import ORIGIN, PATH

URL = "/speech/transcribe"
HEADERS = {**ORIGIN, "content-type": "audio/webm"}
RESULT = Transcript(transcript="private transcript", confidence=0.75, duration_ms=1750)


def _settings(**options):
    return Settings(speech_enabled=True, speech_api_key="private-key", **options)


def _error(response, status, code):
    assert response.status_code == status
    assert set(response.json()) == {"code", "message"}
    assert response.json()["code"] == code
    assert response.json()["message"]
    assert "private" not in response.text


@pytest.mark.parametrize(
    ("speech", "key", "available"),
    [
        (False, "unused", False),
        (True, None, False),
        (True, "private-key", True),
    ],
)
@pytest.mark.parametrize(
    ("embeddings", "ekey", "provider"),
    [
        (False, "unused", "local"),
        (True, None, "local"),
        (True, "private-embed-key", "openai"),
    ],
)
def test_availability(speech, key, available, embeddings, ekey, provider, monkeypatch):
    def unexpected_client(*args, **kwargs):
        pytest.fail("unexpected service client")

    monkeypatch.setattr("src.app.AsyncOpenAI", unexpected_client)
    monkeypatch.setattr("src.app.AsyncClient", unexpected_client)
    settings = Settings(
        speech_enabled=speech,
        speech_api_key=key,
        embeddings_enabled=embeddings,
        embeddings_api_key=ekey,
        max_body_bytes=10,
    )
    app = create_app(settings, transcriber=Mock(), embeddings_client=Mock())
    with TestClient(app) as client, client.websocket_connect(PATH, headers=ORIGIN) as ws:
        hello = ws.receive_json()
        assert hello["speech_available"] is available
        assert hello["embeddings"] == provider
        assert "private" not in str(hello)
        if not available:
            _error(client.post(URL, content=b"x" * 20), 503, "speech_unavailable")


def test_admission_order_and_rollover():
    day = date(2026, 12, 8)
    service = Mock(transcribe=AsyncMock(return_value=RESULT))
    settings = _settings(
        max_body_bytes=100,
        speech_max_bytes=1000,
        speech_per_hour=1,
        speech_per_day=2,
        trusted_proxy_hops=1,
    )
    app = create_app(settings, transcriber=service, today=lambda: day)
    oversized = b"x" * 1001
    with TestClient(app) as client:
        for headers in (
            {},
            {"origin": "http://localhost:3000/"},
            [*ORIGIN.items(), *ORIGIN.items()],
        ):
            _error(client.post(URL, headers=headers, content=oversized), 403, "origin_not_allowed")
        _error(
            client.post(
                URL, headers={**ORIGIN, "content-type": "text/plain; codecs=x"}, content=oversized
            ),
            415,
            "unsupported_audio",
        )
        _error(client.post(URL, headers=HEADERS, content=oversized), 413, "audio_too_large")
        _error(client.post(URL, headers=HEADERS), 400, "empty_audio")
        assert client.post("/export", content=oversized).status_code == 413

        def post(forwarded):
            return client.post(
                URL, headers={**HEADERS, "x-forwarded-for": forwarded}, content=b"z" * 1000
            )

        # All the refusals above left room for the first visitor. A repeat
        # from that address must leave the second daily admission available.
        assert post("spoof, testclient").json() == RESULT.model_dump()
        _error(post("other, testclient"), 429, "rate_limited")
        assert post("second").json() == RESULT.model_dump()
        _error(post("third"), 429, "speech_limit")
        _error(post("second"), 429, "rate_limited")
        day = date(2026, 12, 9)
        assert post("fourth").json() == RESULT.model_dump()
    assert service.transcribe.await_count == 3


async def test_oversize_chunked_upload_stops_reading():
    service = Mock(transcribe=AsyncMock(return_value=RESULT))
    app = create_app(
        _settings(max_body_bytes=10, speech_max_bytes=1000, speech_per_hour=1, speech_per_day=1),
        transcriber=service,
    )
    chunks = []

    async def recording():
        for i in range(10):
            chunks.append(i)
            yield b"x" * 500

    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(URL, headers=HEADERS, content=recording())
        _error(response, 413, "audio_too_large")
        assert chunks == [0, 1, 2]
        service.transcribe.assert_not_awaited()
        assert (await client.post(URL, headers=HEADERS, content=b"x")).status_code == 200


@pytest.mark.parametrize("media", ["webm", "ogg", "mp4", "mpeg", "wav", "x-wav"])
def test_supported_media_and_cors(media):
    service = Mock(transcribe=AsyncMock(return_value=RESULT))
    with TestClient(create_app(_settings(), transcriber=service)) as client:
        preflight = client.options(
            URL,
            headers={
                **ORIGIN,
                "access-control-request-method": "POST",
                "access-control-request-headers": "Content-Type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == ORIGIN["origin"]
        reply = client.post(
            URL,
            headers={**ORIGIN, "content-type": f"Audio/{media.upper()}; codecs=opus"},
            content=b"raw",
        )
        assert reply.status_code == 200
        assert reply.json() == RESULT.model_dump()
        assert reply.headers["access-control-allow-origin"] == ORIGIN["origin"]
        service.transcribe.assert_awaited_once_with(b"raw", f"audio/{media}")


def test_service_failure_costs_one_admission_and_exposes_no_details():
    service = Mock(
        transcribe=AsyncMock(side_effect=SpeechError("private-key and private transcript"))
    )
    with TestClient(create_app(_settings(speech_per_hour=1), transcriber=service)) as client:
        response = client.post(URL, headers=HEADERS, content=b"raw")
        _error(response, 502, "speech_failed")
        assert response.json()["message"] == (
            "The speech service could not transcribe that. Try again or type your question."
        )
        _error(client.post(URL, headers=HEADERS, content=b"raw"), 429, "rate_limited")
