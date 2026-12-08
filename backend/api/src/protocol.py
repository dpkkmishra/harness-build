"""Text messages exchanged on a session WebSocket."""

from typing import Annotated, Literal, Self

from pydantic import ConfigDict, Field, TypeAdapter, model_validator

from harness_builder import Event, HarnessDefinition, Heard
from src.schemas import ApiModel


class _Message(ApiModel):
    model_config = ConfigDict(strict=True)


class LiveHeard(Heard):
    model_config = ConfigDict(strict=True)
    source: Literal["deepgram", "browser", "typed"]


class Run(_Message):
    """Run a harness on a scripted example or a visitor's question."""

    type: Literal["run"] = "run"
    mode: Literal["scripted", "live"]
    definition: HarnessDefinition
    scenario_id: str | None = Field(default=None, min_length=1, max_length=64)
    question: str | None = Field(default=None, min_length=1, max_length=2000)

    heard: LiveHeard | None = None

    @model_validator(mode="after")
    def _check_input(self) -> Self:
        if self.mode == "scripted":
            if self.scenario_id is None or self.question is not None or self.heard is not None:
                raise ValueError("A scripted run needs only a scenario.")
        elif self.question is None or self.scenario_id is not None:
            raise ValueError("A live run needs only a question.")
        return self


class Permission(_Message):
    """Answer one outstanding permission request."""

    type: Literal["permission"] = "permission"
    tool_use_id: str = Field(min_length=1, max_length=200)
    allow: bool


class Stop(_Message):
    """Cancel the current run."""

    type: Literal["stop"] = "stop"


class Reset(_Message):
    """Start a fresh live conversation."""

    type: Literal["reset"] = "reset"


type ClientMessage = Annotated[Run | Permission | Stop | Reset, Field(discriminator="type")]
CLIENT_ADAPTER = TypeAdapter(ClientMessage)


class Hello(_Message):
    """Identify the session and advertise its limits."""

    type: Literal["hello"] = "hello"
    session_id: str
    runs_left: int
    permission_seconds: float
    max_message_bytes: int
    live_available: bool
    live_model: str | None
    # Whether a recording can be sent to POST /speech/transcribe.
    speech_available: bool
    # Which embedder the vector half of retrieval uses for live questions.
    embeddings: Literal["openai", "local"]


class ResetDone(_Message):
    """Confirm the live conversation has been cleared."""

    type: Literal["reset_done"] = "reset_done"


class EventMessage(_Message):
    """Carry one event from the harness stream."""

    type: Literal["event"] = "event"
    event: Event


type Outcome = Literal["finished", "stopped", "timed_out", "failed"]


class RunEnded(_Message):
    """Report the last run's outcome and remaining session allowance."""

    type: Literal["run_ended"] = "run_ended"
    run_id: str | None
    outcome: Outcome
    runs_left: int
    # Messages the live conversation holds now. A run that was not remembered
    # (stopped, failed, refused, or out of turns) leaves it as it was.
    history_messages: int


type ErrorCode = Literal[
    "invalid_message",
    "message_too_large",
    "busy",
    "no_run",
    "unknown_scenario",
    "live_unavailable",
    "conversation_full",
    "live_limit",
    "run_limit",
    "rate_limited",
    "no_pending_permission",
    "run_too_large",
    "session_expired",
    "idle",
    "internal",
]


class ErrorMessage(_Message):
    """Explain a refusal or failure and whether the session is closing."""

    type: Literal["error"] = "error"
    code: ErrorCode
    message: str
    fatal: bool


type ServerMessage = Annotated[
    Hello | ResetDone | EventMessage | RunEnded | ErrorMessage, Field(discriminator="type")
]
SERVER_ADAPTER = TypeAdapter(ServerMessage)

_MESSAGES: dict[ErrorCode, str] = {
    "invalid_message": "That message could not be read.",
    "message_too_large": "That message is too large.",
    "busy": "Another question is still running.",
    "no_run": "There is no question running.",
    "unknown_scenario": "That question is not one of the scripted examples.",
    "live_unavailable": "Live questions are unavailable.",
    "conversation_full": "This conversation has reached its length limit. Start a new one.",
    "live_limit": "Live questions are used up for now. The scripted questions still work.",
    "run_limit": "This session has used all its runs.",
    "rate_limited": "You have run too many questions recently.",
    "no_pending_permission": "There is no permission request waiting for that answer.",
    "run_too_large": "This run produced too much output.",
    "session_expired": "Your session has expired.",
    "idle": "Your session closed after a period of inactivity.",
    "internal": "Something went wrong while running your question.",
}


def error_message(code: ErrorCode, *, fatal: bool = False) -> ErrorMessage:
    """Build a visitor-facing error using only fixed text."""
    return ErrorMessage(code=code, message=_MESSAGES[code], fatal=fatal)
