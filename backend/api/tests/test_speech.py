"""Deepgram's prerecorded audio contract over an in-process transport."""

import httpx2
import pytest

from src.speech import DeepgramTranscriber, SpeechError


def _body(text="A transcript.", confidence=0.93, duration=2.4):
    return {
        "results": {
            "channels": [{"alternatives": [{"transcript": text, "confidence": confidence}]}]
        },
        "metadata": {"duration": duration},
    }


async def _transcribe(handler):
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        service = DeepgramTranscriber(
            client=client,
            base_url="https://speech.invalid/gateway/",
            model="a:b@c",
            language="en-US",
            api_key="private-test-token",
        )
        return await service.transcribe(b"raw recording", "audio/webm")


async def test_request_and_normal_response():
    def reply(request):
        assert request.method == "POST"
        assert request.url.host == "speech.invalid"
        assert request.url.path == "/gateway/v1/listen"
        assert request.url.params.multi_items() == [
            ("model", "a:b@c"),
            ("smart_format", "true"),
            ("language", "en-US"),
        ]
        assert request.headers["authorization"] == "Token private-test-token"
        assert request.headers["content-type"] == "audio/webm"
        assert request.content == b"raw recording"
        return httpx2.Response(200, json=_body())

    transcript = await _transcribe(reply)
    assert transcript.model_dump() == {
        "transcript": "A transcript.",
        "confidence": 0.93,
        "duration_ms": 2400,
    }


@pytest.mark.parametrize(
    ("confidence", "duration", "score", "ms"), [(1.7, 500, 1, 120000), (-1, -0.5, 0, 0)]
)
async def test_transcript_bounds(confidence, duration, score, ms):
    body = _body("x" * 5000, confidence, duration)
    result = await _transcribe(lambda _: httpx2.Response(200, json=body))
    assert (result.transcript, result.confidence, result.duration_ms) == ("x" * 2000, score, ms)


@pytest.mark.parametrize(
    "bad",
    [
        [],
        None,
        {},
        {"results": {}},
        {"results": {"channels": []}},
        {"results": {"channels": ["wrong"]}},
        {"results": {"channels": [{"alternatives": []}]}},
        {"results": {"channels": [{"alternatives": [{}]}]}},
        {"results": {"channels": [{"alternatives": [{"transcript": "private"}]}]}},
        {"results": {"channels": [{"alternatives": [{"confidence": 0.5}]}]}},
        {"results": _body()["results"]},
        {"results": _body()["results"], "metadata": {}},
        _body(text=1),
        _body(confidence="1"),
        _body(confidence=False),
        _body(duration="2.4"),
        _body(duration=True),
        _body(duration=None),
    ],
)
async def test_malformed_fields(bad):
    with pytest.raises(SpeechError) as caught:
        await _transcribe(lambda _: httpx2.Response(200, json=bad))
    assert (
        str(caught.value)
        == "The speech service could not transcribe that. Try again or type your question."
    )


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, content=b"not JSON: private-test-token"),
        httpx2.Response(201, json=_body()),
        httpx2.Response(307, headers={"location": "https://elsewhere.invalid"}),
        httpx2.Response(401, text="private-test-token"),
        httpx2.Response(503),
        httpx2.ReadTimeout("private-test-token"),
        httpx2.ConnectError("private-test-token"),
    ],
)
async def test_service_errors_are_fixed(response):
    def reply(request):
        assert request.url.host == "speech.invalid"
        if isinstance(response, Exception):
            raise response
        return response

    with pytest.raises(SpeechError) as caught:
        await _transcribe(reply)
    assert (
        str(caught.value)
        == "The speech service could not transcribe that. Try again or type your question."
    )
