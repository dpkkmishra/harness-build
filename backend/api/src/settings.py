"""Server settings, read from environment variables."""

import math
import os
import re
from dataclasses import dataclass, field
from typing import Literal, cast
from urllib.parse import urlsplit

DEFAULT_ORIGINS = ("http://localhost:3000",)
DEFAULT_MAX_BODY_BYTES = 512 * 1024


def _number[T: (int, float)](name: str, default: T, *, hops: bool = False) -> T:
    variable = f"HARNESS_BUILDER_{name}"
    raw = os.environ.get(variable)
    if raw is None:
        return default
    raw = raw.strip()
    if name == "MAX_BODY_BYTES":
        if not raw:
            return default
        if not raw.isdecimal():
            raise ValueError(f"{variable} must be a positive whole number.")
    try:
        value = type(default)(raw)
    except ValueError:
        raise ValueError(f"{variable} must be a number.") from None
    if hops:
        if not 0 <= value <= 10:
            raise ValueError(f"{variable} must be between 0 and 10.")
    elif value <= 0 or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError(f"{variable} must be a finite positive number.")
    return value


type _Effort = Literal["low", "medium", "high", "xhigh", "max"]


def _enabled(name: str) -> bool:
    variable = f"HARNESS_BUILDER_{name}_ENABLED"
    raw = os.environ.get(variable, "false").lower()
    if raw in ("true", "1"):
        return True
    if raw in ("false", "0"):
        return False
    raise ValueError(f"{variable} must be true, false, 1 or 0.")


def _check_base_url(name: str, value: str) -> None:
    """Accept only an address a service key can safely be sent to."""
    message = f"HARNESS_BUILDER_{name}_BASE_URL must be an https address, or http on this machine."
    try:
        url = urlsplit(value)
        host = url.hostname
        _ = url.port
    except ValueError:
        raise ValueError(message) from None
    local = host in ("localhost", "127.0.0.1", "::1")
    if not host or url.scheme not in ("https", "http") or (url.scheme == "http" and not local):
        raise ValueError(message)
    if url.username or url.password or url.query or url.fragment:
        raise ValueError(message)


@dataclass(frozen=True)
class Settings:
    """Everything the server reads from its environment."""

    allowed_origins: tuple[str, ...] = DEFAULT_ORIGINS
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    max_message_bytes: int = 262_144
    max_runs_per_session: int = 30
    session_seconds: float = 1800.0
    idle_seconds: float = 300.0
    run_seconds: float = 120.0
    permission_seconds: float = 60.0
    max_run_bytes: int = 5_000_000
    connections_per_ip: int = 3
    connections_total: int = 100
    connects_per_minute: int = 20
    runs_per_hour: int = 60
    trusted_proxy_hops: int = 0

    live_enabled: bool = False
    model_api_key: str | None = field(default=None, repr=False)
    model: str = "claude-haiku-5-5"
    model_base_url: str = "https://api.anthropic.com"
    model_effort: _Effort = "low"
    model_seconds: float = 60.0
    live_max_output_tokens: int = 1024
    live_max_turns: int = 8
    live_token_budget: int = 40000
    live_conversation_tokens: int = 150000
    live_runs_per_hour: int = 10
    live_runs_per_day: int = 300

    embeddings_enabled: bool = False
    embeddings_api_key: str | None = field(default=None, repr=False)
    embedding_model: str = "text-embedding-3-small"
    embeddings_base_url: str = "https://api.openai.com/v1"
    embeddings_seconds: float = 20.0
    embedding_relevance_floor: float = 0.3

    speech_enabled: bool = False
    speech_api_key: str | None = field(default=None, repr=False)
    speech_model: str = "nova-3"
    speech_language: str = "en"
    speech_base_url: str = "https://api.deepgram.com"
    speech_seconds: float = 20.0
    speech_max_bytes: int = 1_000_000
    speech_per_hour: int = 20
    speech_per_day: int = 300

    def __post_init__(self) -> None:
        for name in ("model", "embedding_model", "speech_model"):
            if not re.fullmatch(r"[A-Za-z0-9._:@-]{1,100}", getattr(self, name)):
                raise ValueError(
                    f"HARNESS_BUILDER_{name.upper()} must be a valid model id "
                    "of 1 to 100 characters."
                )
        _check_base_url("MODEL", self.model_base_url)
        _check_base_url("EMBEDDINGS", self.embeddings_base_url)
        _check_base_url("SPEECH", self.speech_base_url)
        if not re.fullmatch(r"[A-Za-z-]{2,10}", self.speech_language):
            raise ValueError("HARNESS_BUILDER_SPEECH_LANGUAGE must be 2 to 10 letters or hyphens.")
        if not 1000 <= self.speech_max_bytes <= 10_000_000:
            raise ValueError("HARNESS_BUILDER_SPEECH_MAX_BYTES must be between 1000 and 10000000.")
        if self.model_effort not in ("low", "medium", "high", "xhigh", "max"):
            raise ValueError(
                "HARNESS_BUILDER_MODEL_EFFORT must be low, medium, high, xhigh or max."
            )
        if not 0 < self.embedding_relevance_floor < 1:
            raise ValueError("HARNESS_BUILDER_EMBEDDING_RELEVANCE_FLOOR must be between 0 and 1.")
        for name in ("model_seconds", "embeddings_seconds", "speech_seconds"):
            seconds = getattr(self, name)
            if seconds <= 0 or not math.isfinite(seconds):
                raise ValueError(
                    f"HARNESS_BUILDER_{name.upper()} must be a finite positive number."
                )
        for name in (
            "speech_per_hour",
            "speech_per_day",
            "live_token_budget",
            "live_conversation_tokens",
            "live_runs_per_hour",
            "live_runs_per_day",
        ):
            if getattr(self, name) < 1:
                raise ValueError(f"HARNESS_BUILDER_{name.upper()} must be positive.")
        if not 1 <= self.live_max_output_tokens <= 16000:
            raise ValueError("HARNESS_BUILDER_LIVE_MAX_OUTPUT_TOKENS must be between 1 and 16000.")
        if not 1 <= self.live_max_turns <= 50:
            raise ValueError("HARNESS_BUILDER_LIVE_MAX_TURNS must be between 1 and 50.")

    @property
    def live_available(self) -> bool:
        """Return whether this process can accept live questions."""
        return self.live_enabled and bool(self.model_api_key)

    @property
    def embeddings_available(self) -> bool:
        """Return whether live retrieval can use OpenAI embeddings."""
        return self.embeddings_enabled and bool(self.embeddings_api_key)

    @property
    def speech_available(self) -> bool:
        """Return whether this process can transcribe audio."""
        return self.speech_enabled and bool(self.speech_api_key)

    @classmethod
    def from_env(cls) -> "Settings":
        """Build settings from HARNESS_BUILDER_* variables, falling back to the defaults."""
        origins = tuple(
            origin.strip().rstrip("/")
            for origin in os.environ.get("HARNESS_BUILDER_ALLOWED_ORIGINS", "").split(",")
            if origin.strip()
        )
        enabled = _enabled("LIVE")
        embeddings = _enabled("EMBEDDINGS")
        speech = _enabled("SPEECH")
        return cls(
            embeddings_enabled=embeddings,
            embeddings_api_key=(os.environ.get("OPENAI_API_KEY") or None) if embeddings else None,
            embedding_model=os.environ.get("HARNESS_BUILDER_EMBEDDING_MODEL", cls.embedding_model),
            embeddings_base_url=os.environ.get("HARNESS_BUILDER_EMBEDDINGS_BASE_URL")
            or cls.embeddings_base_url,
            embeddings_seconds=_number("EMBEDDINGS_SECONDS", cls.embeddings_seconds),
            embedding_relevance_floor=_number(
                "EMBEDDING_RELEVANCE_FLOOR", cls.embedding_relevance_floor
            ),
            speech_enabled=speech,
            speech_api_key=(os.environ.get("DEEPGRAM_API_KEY") or None) if speech else None,
            speech_model=os.environ.get("HARNESS_BUILDER_SPEECH_MODEL", cls.speech_model),
            speech_language=os.environ.get("HARNESS_BUILDER_SPEECH_LANGUAGE", cls.speech_language),
            speech_base_url=os.environ.get("HARNESS_BUILDER_SPEECH_BASE_URL")
            or cls.speech_base_url,
            speech_seconds=_number("SPEECH_SECONDS", cls.speech_seconds),
            speech_max_bytes=_number("SPEECH_MAX_BYTES", cls.speech_max_bytes),
            speech_per_hour=_number("SPEECH_PER_HOUR", cls.speech_per_hour),
            speech_per_day=_number("SPEECH_PER_DAY", cls.speech_per_day),
            live_enabled=enabled,
            model_api_key=(os.environ.get("ANTHROPIC_API_KEY") or None) if enabled else None,
            model=os.environ.get("HARNESS_BUILDER_MODEL", cls.model),
            model_base_url=os.environ.get("HARNESS_BUILDER_MODEL_BASE_URL") or cls.model_base_url,
            model_effort=cast(
                _Effort, os.environ.get("HARNESS_BUILDER_MODEL_EFFORT", cls.model_effort)
            ),
            model_seconds=_number("MODEL_SECONDS", cls.model_seconds),
            live_max_output_tokens=_number("LIVE_MAX_OUTPUT_TOKENS", cls.live_max_output_tokens),
            live_max_turns=_number("LIVE_MAX_TURNS", cls.live_max_turns),
            live_token_budget=_number("LIVE_TOKEN_BUDGET", cls.live_token_budget),
            live_conversation_tokens=_number(
                "LIVE_CONVERSATION_TOKENS", cls.live_conversation_tokens
            ),
            live_runs_per_hour=_number("LIVE_RUNS_PER_HOUR", cls.live_runs_per_hour),
            live_runs_per_day=_number("LIVE_RUNS_PER_DAY", cls.live_runs_per_day),
            allowed_origins=origins or DEFAULT_ORIGINS,
            max_body_bytes=_number("MAX_BODY_BYTES", cls.max_body_bytes),
            max_message_bytes=_number("MAX_MESSAGE_BYTES", cls.max_message_bytes),
            max_runs_per_session=_number("MAX_RUNS_PER_SESSION", cls.max_runs_per_session),
            session_seconds=_number("SESSION_SECONDS", cls.session_seconds),
            idle_seconds=_number("IDLE_SECONDS", cls.idle_seconds),
            run_seconds=_number("RUN_SECONDS", cls.run_seconds),
            permission_seconds=_number("PERMISSION_SECONDS", cls.permission_seconds),
            max_run_bytes=_number("MAX_RUN_BYTES", cls.max_run_bytes),
            connections_per_ip=_number("CONNECTIONS_PER_IP", cls.connections_per_ip),
            connections_total=_number("CONNECTIONS_TOTAL", cls.connections_total),
            connects_per_minute=_number("CONNECTS_PER_MINUTE", cls.connects_per_minute),
            runs_per_hour=_number("RUNS_PER_HOUR", cls.runs_per_hour),
            trusted_proxy_hops=_number("TRUSTED_PROXY_HOPS", cls.trusted_proxy_hops, hops=True),
        )
