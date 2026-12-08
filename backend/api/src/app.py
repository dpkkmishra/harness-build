"""Application factory."""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import date

from anthropic import AsyncAnthropic
from fastapi import FastAPI, Request, WebSocket
from httpx2 import AsyncClient
from openai import AsyncOpenAI
from pydantic import JsonValue, ValidationError
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect, WebSocketDisconnected

import harness_builder
from harness_builder import HarnessDefinition, export_definition
from harness_builder.adapters.anthropic import AnthropicModel
from harness_builder.adapters.openai import OpenAIEmbedder
from harness_builder.demo import DEMO_TOOL_SPECS, PRESETS, SCENARIOS, demo_retriever, demo_skills
from src.clientip import client_address
from src.limits import BodyLimitMiddleware, exceeds_content_length
from src.ratelimit import (
    ConnectionCounter,
    DailyCounter,
    SlidingWindowLimiter,
    utc_today,
)
from src.schemas import (
    ApiError,
    Catalog,
    DefinitionCheck,
    DefinitionProblem,
    ExportRequest,
    ExportResponse,
    ScenarioSummary,
    SkillSummary,
    Transcript,
)
from src.session import Session
from src.settings import Settings
from src.speech import (
    AUDIO_TYPES,
    SPEECH_FAILED,
    SPEECH_PATH,
    DeepgramTranscriber,
    SpeechError,
    Transcriber,
)

logger = logging.getLogger("harness_builder_api")

_EXPORT_FILES = {
    "json": ("json", "application/json"),
    "python": ("py", "text/x-python"),
    "markdown": ("md", "text/markdown"),
}


def _refusal(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(ApiError(code=code, message=message).model_dump(), status_code=status)


def create_app(
    settings: Settings | None = None,
    clock: Callable[[], float] = time.monotonic,
    *,
    model_client: AsyncAnthropic | None = None,
    embeddings_client: AsyncOpenAI | None = None,
    transcriber: Transcriber | None = None,
    today: Callable[[], date] = utc_today,
) -> FastAPI:
    """Build the FastAPI application."""
    settings = settings or Settings.from_env()
    clients = AsyncExitStack()
    model = None
    if settings.live_available:
        if model_client is None:
            # The address is always passed, so an ANTHROPIC_BASE_URL in the
            # environment can never redirect the key somewhere else.
            model_client = AsyncAnthropic(
                api_key=settings.model_api_key,
                base_url=settings.model_base_url,
                timeout=settings.model_seconds,
                max_retries=1,
            )
            clients.push_async_callback(model_client.close)
        model = AnthropicModel(
            model=settings.model, effort=settings.model_effort, client=model_client
        )

    embedder = None
    if settings.embeddings_available:
        if embeddings_client is None:
            embeddings_client = AsyncOpenAI(
                api_key=settings.embeddings_api_key,
                base_url=settings.embeddings_base_url,
                timeout=settings.embeddings_seconds,
                max_retries=1,
            )
            clients.push_async_callback(embeddings_client.close)
        embedder = OpenAIEmbedder(
            model=settings.embedding_model,
            client=embeddings_client,
            relevance_floor=settings.embedding_relevance_floor,
        )
    live_retriever = demo_retriever(embedder)

    if settings.speech_available and transcriber is None:
        speech_client = AsyncClient(timeout=settings.speech_seconds, follow_redirects=False)
        clients.push_async_callback(speech_client.aclose)
        transcriber = DeepgramTranscriber(
            client=speech_client,
            base_url=settings.speech_base_url,
            api_key=settings.speech_api_key or "",
            model=settings.speech_model,
            language=settings.speech_language,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        """Close every service client owned by this application on shutdown."""
        async with clients:
            yield

    app = FastAPI(
        title="Harness Builder API", version=harness_builder.__version__, lifespan=lifespan
    )
    app.add_middleware(
        BodyLimitMiddleware, max_bytes=settings.max_body_bytes, bounded_post_path=SPEECH_PATH
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["content-type"],
    )

    counter = ConnectionCounter(settings.connections_per_ip, settings.connections_total)
    connects = SlidingWindowLimiter(settings.connects_per_minute, 60, clock)
    runs = SlidingWindowLimiter(settings.runs_per_hour, 3600, clock)
    live_runs = SlidingWindowLimiter(settings.live_runs_per_hour, 3600, clock)
    daily = DailyCounter(settings.live_runs_per_day, today)
    speech_runs = SlidingWindowLimiter(settings.speech_per_hour, 3600, clock)
    speech_daily = DailyCounter(settings.speech_per_day, today)
    app.state.connection_counter = counter
    app.state.connect_limiter = connects
    app.state.run_limiter = runs

    def _origin_allowed(connection: HTTPConnection) -> bool:
        origins = connection.headers.getlist("origin")
        return len(origins) == 1 and origins[0] in settings.allowed_origins

    def _address(connection: HTTPConnection) -> str:
        forwarded = (
            ",".join(connection.headers.getlist("x-forwarded-for"))
            if settings.trusted_proxy_hops
            else None
        )
        return client_address(
            connection.client.host if connection.client else None,
            forwarded,
            settings.trusted_proxy_hops,
        )

    def _acquire_slot(socket: WebSocket) -> str | None:
        if not _origin_allowed(socket):
            return None
        address = _address(socket)
        if connects.allow(address) and counter.acquire(address):
            return address
        return None

    @app.websocket("/ws/session")
    async def session(socket: WebSocket) -> None:
        """Admit a visitor and release the connection slot on every exit."""
        try:
            address = _acquire_slot(socket)
            if address is None:
                async with asyncio.timeout(settings.session_seconds):
                    await socket.close(1008)
                return
            try:
                async with asyncio.timeout(settings.session_seconds):
                    await socket.accept()
                await Session(
                    socket,
                    settings,
                    address,
                    runs,
                    live_runs,
                    daily,
                    model,
                    live_retriever,
                    embedder,
                ).serve()
            finally:
                counter.release(address)
        except* (WebSocketDisconnect, WebSocketDisconnected, OSError):
            pass
        except* Exception as errors:
            for error in errors.exceptions:
                logger.error("%s", type(error).__name__)

    @app.post(SPEECH_PATH, response_model=Transcript)
    async def transcribe(request: Request) -> Transcript | JSONResponse:
        """Admit and transcribe a bounded recording from an allowed origin."""
        if not settings.speech_available or transcriber is None:
            return _refusal(503, "speech_unavailable", "Speech transcription is unavailable.")
        if not _origin_allowed(request):
            return _refusal(403, "origin_not_allowed", "This origin is not allowed.")
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type not in AUDIO_TYPES:
            return _refusal(415, "unsupported_audio", "This audio format is not supported.")
        limit = settings.speech_max_bytes
        if exceeds_content_length(request.headers.get("content-length"), limit):
            return _refusal(413, "audio_too_large", "That recording is too large.")
        audio = bytearray()
        async for chunk in request.stream():
            if len(audio) + len(chunk) > limit:
                return _refusal(413, "audio_too_large", "That recording is too large.")
            audio.extend(chunk)
        if not audio:
            return _refusal(400, "empty_audio", "That recording is empty.")
        if not speech_runs.allow(_address(request)):
            return _refusal(429, "rate_limited", "You have sent too many recordings recently.")
        if not speech_daily.allow():
            return _refusal(429, "speech_limit", "Speech transcription is used up for today.")
        try:
            return await transcriber.transcribe(bytes(audio), content_type)
        except SpeechError:
            return _refusal(502, "speech_failed", SPEECH_FAILED)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Report the server version and availability."""
        return {"status": "ok", "version": harness_builder.__version__}

    @app.get("/catalog")
    async def catalog() -> Catalog:
        """List the showcase harnesses, scripted questions, tools and skill index."""
        return Catalog(
            presets=list(PRESETS),
            scenarios=[
                ScenarioSummary(
                    id=scenario.id,
                    preset_id=scenario.preset_id,
                    title=scenario.title,
                    question=scenario.question,
                    shows=scenario.shows,
                    spoken=scenario.heard is not None,
                )
                for scenario in SCENARIOS
            ],
            tools=list(DEMO_TOOL_SPECS),
            skills=[
                SkillSummary(name=skill.name, description=skill.description)
                for skill in demo_skills()
            ],
        )

    @app.post("/validate")
    async def validate(definition: dict[str, JsonValue]) -> DefinitionCheck:
        """Say whether a harness definition can be run, and list what is wrong with it.

        An editor needs the reason, which a refused run does not give. The answer
        names fields and rules only: it never repeats what was sent.
        """
        try:
            HarnessDefinition.model_validate(definition)
        except ValidationError as error:
            details = error.errors(include_url=False, include_context=False, include_input=False)
            problems = [
                DefinitionProblem(
                    path=".".join(str(part) for part in detail["loc"])[:200],
                    message=detail["msg"][:300],
                )
                for detail in details[:50]
            ]
            return DefinitionCheck(valid=False, problems=problems)
        return DefinitionCheck(valid=True, problems=[])

    @app.post("/export")
    async def export(request: ExportRequest) -> ExportResponse:
        """Export a harness definition as JSON, a Python script or a Markdown specification."""
        extension, media_type = _EXPORT_FILES[request.format]
        return ExportResponse(
            format=request.format,
            # The id is a validated slug, so it is safe to use in a file name.
            filename=f"{request.definition.id}.{extension}",
            media_type=media_type,
            content=export_definition(
                request.definition, request.format, specs=DEMO_TOOL_SPECS, skills=demo_skills()
            ),
        )

    return app
