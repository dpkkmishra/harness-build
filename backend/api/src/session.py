"""Run one bounded WebSocket session and its permission resolver."""

import asyncio
import json
import logging
import secrets
from collections.abc import AsyncGenerator, AsyncIterator

from pydantic import ValidationError
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketDisconnected

from harness_builder import (
    Embedder,
    Event,
    Harness,
    MemoryAnswerCache,
    ModelAdapter,
    PermissionRequest,
    PermissionRequested,
    Retriever,
    RunFinished,
    SubAgentEvent,
)
from harness_builder.demo import (
    DemoScenario,
    DemoWorkspace,
    demo_retriever,
    demo_skills,
    demo_tools,
    get_scenario,
)
from src.conversation import Conversation
from src.protocol import (
    CLIENT_ADAPTER,
    ClientMessage,
    ErrorCode,
    EventMessage,
    Hello,
    Outcome,
    Permission,
    Reset,
    ResetDone,
    Run,
    RunEnded,
    ServerMessage,
    error_message,
)
from src.ratelimit import DailyCounter, SlidingWindowLimiter
from src.settings import Settings

logger = logging.getLogger("harness_builder_api")

type _Close = tuple[ErrorCode, int]


class _RunTooLarge(Exception):
    """The next event would exceed the run's byte allowance."""


class Session:
    """Own the reader, run task and pending permission for one accepted connection."""

    def __init__(
        self,
        socket: WebSocket,
        settings: Settings,
        address: str,
        limiter: SlidingWindowLimiter,
        live_limiter: SlidingWindowLimiter,
        daily: DailyCounter,
        model: ModelAdapter | None,
        live_retriever: Retriever,
        embedder: Embedder | None = None,
    ) -> None:
        self._socket = socket
        self._settings = settings
        self._address = address
        self._limiter = limiter
        self._live_limiter = live_limiter
        self._daily = daily
        self._live_retriever = live_retriever
        self._answer_cache = MemoryAnswerCache(embedder, max_entries=50)
        self._model = model
        self._conversation = Conversation()
        self._send_lock = asyncio.Lock()
        self._runs_left = settings.max_runs_per_session
        self._task: asyncio.Task[None] | None = None
        self._run_id: str | None = None
        self._ending = False
        self._pending: dict[str, asyncio.Future[bool]] = {}

    async def serve(self) -> None:
        """Send the greeting, read frames and join the run before closing."""
        deadline = asyncio.get_running_loop().time() + self._settings.session_seconds
        try:
            async with asyncio.timeout_at(deadline):
                await self._send(
                    Hello(
                        session_id=secrets.token_hex(16),
                        runs_left=self._runs_left,
                        permission_seconds=self._settings.permission_seconds,
                        max_message_bytes=self._settings.max_message_bytes,
                        live_available=self._model is not None,
                        live_model=self._model.name if self._model is not None else None,
                        speech_available=self._settings.speech_available,
                        embeddings="openai" if self._settings.embeddings_available else "local",
                    )
                )
                async with asyncio.TaskGroup() as group:
                    try:
                        close = await self._read(group, deadline)
                    finally:
                        if self._task is not None:
                            self._task.cancel()
        except TimeoutError:
            close = ("session_expired", 1000)

        if close is not None:
            reason, code = close
            # Backpressure on the final error or close must not retain a slot.
            grace = min(1.0, self._settings.idle_seconds)
            try:
                async with asyncio.timeout(grace):
                    await self._send(error_message(reason, fatal=True))
            except TimeoutError:
                pass
            async with asyncio.timeout(grace), self._send_lock:
                await self._socket.close(code)

    async def _send_text(self, text: str) -> None:
        async with self._send_lock:
            try:
                await self._socket.send_text(text)
            except (OSError, WebSocketDisconnected):
                raise WebSocketDisconnect(1006) from None

    async def _send(self, message: ServerMessage) -> None:
        await self._send_text(message.model_dump_json())

    async def _read(self, group: asyncio.TaskGroup, deadline: float) -> _Close | None:
        invalid = 0
        while True:
            try:
                async with asyncio.timeout(self._settings.idle_seconds):
                    frame = await self._socket.receive()
            except TimeoutError:
                if asyncio.get_running_loop().time() >= deadline:
                    return "session_expired", 1000
                return "idle", 1000

            if frame["type"] == "websocket.disconnect":
                return None
            if asyncio.get_running_loop().time() >= deadline:
                return "session_expired", 1000
            text = frame.get("text")
            if text is None:
                return "invalid_message", 1008
            limit = self._settings.max_message_bytes
            try:
                if len(text) > limit or len(text.encode("utf-8")) > limit:
                    return "message_too_large", 1009
                message = CLIENT_ADAPTER.validate_json(text, strict=True)
            except (UnicodeEncodeError, ValidationError):
                invalid += 1
                if invalid > 3:
                    return "invalid_message", 1008
                await self._send(error_message("invalid_message"))
            else:
                await self._handle(message, group)
            # Buffered frames may otherwise be read without yielding to the run.
            await asyncio.sleep(0)

    async def _handle(self, message: ClientMessage, group: asyncio.TaskGroup) -> None:
        if isinstance(message, Permission):
            answer = self._pending.get(message.tool_use_id)
            if answer is None or answer.done():
                await self._send(error_message("no_pending_permission"))
            else:
                answer.set_result(message.allow)
            return

        task = self._task
        if self._ending and task is not None:
            # The peer can see run_ended before its send coroutine returns.
            await task
        active = task is not None and not task.done()
        if isinstance(message, (Run, Reset)):
            if active:
                await self._send(error_message("busy"))
            elif isinstance(message, Reset):
                self._conversation = Conversation()
                await self._send(ResetDone())
            else:
                await self._start(message, group)
        elif task is not None and active:
            task.cancel()
            await asyncio.wait({task})
            await self._ended("stopped")
        else:
            await self._send(error_message("no_run"))

    async def _start(self, message: Run, group: asyncio.TaskGroup) -> None:
        if message.mode == "live" and self._model is None:
            await self._send(error_message("live_unavailable"))
            return
        if not self._runs_left:
            await self._send(error_message("run_limit"))
            return
        scenario = None
        if message.mode == "live":
            # A different harness starts a new conversation, so a full one never blocks it.
            fresh = self._conversation.definition != message.definition
            full = self._conversation.tokens >= self._settings.live_conversation_tokens
            if full and not fresh:
                await self._send(error_message("conversation_full"))
                return
            if not self._live_limiter.allow(self._address):
                await self._send(error_message("rate_limited"))
                return
            if not self._daily.allow():
                await self._send(error_message("live_limit"))
                return
            if fresh:
                self._conversation = Conversation(
                    definition=message.definition,
                    workspace=DemoWorkspace.for_harness(message.definition),
                )
        else:
            try:
                scenario = get_scenario(message.scenario_id or "")
            except KeyError:
                await self._send(error_message("unknown_scenario"))
                return
            if not self._limiter.allow(self._address):
                await self._send(error_message("rate_limited"))
                return
        self._runs_left -= 1
        self._run_id = None
        self._ending = False
        self._task = group.create_task(self._run(message, scenario))

    async def _run(self, message: Run, scenario: DemoScenario | None) -> None:
        outcome: Outcome = "finished"
        error: ErrorCode | None = None
        timeout = asyncio.timeout(self._settings.run_seconds)
        try:
            async with timeout:
                if scenario is not None:
                    workspace = DemoWorkspace.for_harness(message.definition)
                    harness = Harness(
                        message.definition,
                        model=scenario.model(),
                        answer_cache=await scenario.answer_cache(message.definition),
                        retriever=demo_retriever(),
                        tools=demo_tools(workspace),
                        instructions=workspace,
                        skills=demo_skills(),
                        permission_resolver=self,
                    )
                    await self._stream(
                        harness.stream(scenario.question, heard=scenario.heard), live=False
                    )
                elif self._model is not None and message.question is not None:
                    run = self._conversation.begin(
                        message.definition,
                        message.question,
                        self._settings,
                        self._model,
                        self,
                        retriever=self._live_retriever,
                        answer_cache=self._answer_cache,
                        heard=message.heard,
                    )
                    await self._stream(run.stream(), live=True)
                    self._conversation.finish(run)
        except WebSocketDisconnect:
            raise
        except _RunTooLarge:
            outcome, error = "failed", "run_too_large"
        except Exception as exc:
            if isinstance(exc, TimeoutError) and timeout.expired():
                outcome = "timed_out"
            else:
                logger.error("%s", type(exc).__name__)
                outcome, error = "failed", "internal"
        finally:
            for answer in self._pending.values():
                answer.cancel()
            self._pending.clear()
        self._ending = True
        if error is not None:
            await self._send(error_message(error))
        await self._ended(outcome)

    async def _ended(self, outcome: Outcome) -> None:
        await self._send(
            RunEnded(
                run_id=self._run_id,
                outcome=outcome,
                runs_left=self._runs_left,
                history_messages=len(self._conversation.history),
            )
        )

    async def _stream(self, events: AsyncIterator[Event], *, live: bool) -> None:
        sent = 0
        try:
            async for event in events:
                if live and isinstance(event, RunFinished):
                    self._conversation.tokens += event.usage.total
                self._run_id = event.run_id
                text = json.dumps(
                    EventMessage(event=event).model_dump(mode="json"),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                sent += len(text.encode("utf-8"))
                if sent > self._settings.max_run_bytes:
                    raise _RunTooLarge
                question = event.event if isinstance(event, SubAgentEvent) else event
                if isinstance(question, PermissionRequested):
                    # Register before sending so even an immediate reply is accepted.
                    self._pending[question.tool_use_id] = asyncio.get_running_loop().create_future()
                await self._send_text(text)
                await asyncio.sleep(0)
        finally:
            if isinstance(events, AsyncGenerator):
                await events.aclose()

    async def resolve(self, request: PermissionRequest) -> bool:
        """Wait for the advertised permission request, denying it on timeout."""
        identifier = request.call.id
        try:
            async with asyncio.timeout(self._settings.permission_seconds):
                return await self._pending[identifier]
        except TimeoutError:
            return False
        finally:
            del self._pending[identifier]
