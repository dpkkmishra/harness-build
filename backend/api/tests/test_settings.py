import os

import pytest

from src.settings import Settings

LIMITS = [
    ("max_message_bytes", 262144, 2048),
    ("max_runs_per_session", 30, 1),
    ("session_seconds", 1800.0, 1.5),
    ("idle_seconds", 300.0, 0.5),
    ("run_seconds", 120.0, 0.75),
    ("permission_seconds", 60.0, 0.25),
    ("max_run_bytes", 5000000, 1024),
    ("connections_per_ip", 3, 2),
    ("connections_total", 100, 5),
    ("connects_per_minute", 20, 7),
    ("runs_per_hour", 60, 9),
    ("trusted_proxy_hops", 0, 10),
]


@pytest.mark.parametrize(("field", "default", "override"), LIMITS)
def test_environment_limit(monkeypatch, field, default, override):
    """Each limit reads its own variable and reports invalid configuration by name."""
    name = f"HARNESS_BUILDER_{field.upper()}"
    monkeypatch.delenv(name, raising=False)
    assert getattr(Settings.from_env(), field) == default
    monkeypatch.setenv(name, str(override))
    assert getattr(Settings.from_env(), field) == override
    invalid = ["", "many", "-1"]
    if field == "trusted_proxy_hops":
        invalid.extend(["11", "0.5"])
    else:
        invalid.append("0")
    invalid.extend(["nan", "inf", "-inf"] if isinstance(default, float) else ["1.2"])
    for value in invalid:
        monkeypatch.setenv(name, value)
        with pytest.raises(ValueError, match=name):
            Settings.from_env()


@pytest.mark.parametrize(
    ("field", "default", "override", "invalid"),
    [
        (
            "model",
            "claude-haiku-5-5",
            "AZaz09._:@-" * 9 + "x",
            ["", "bad id", "a/b", "é", "a" * 101],
        ),
        ("embedding_model", "text-embedding-3-small", "ABC-1_.:@", ["", "a/b", "é", "a" * 101]),
        ("speech_model", "nova-3", "ABC-1_.:@", ["", "a/b", "é", "a" * 101]),
        ("speech_language", "en", "zh-Hant", ["", "e", "EN_us", "fr1", "éé", "e" * 11]),
        ("embeddings_seconds", 20.0, 0.25, ["", "0", "-1", "nan", "inf"]),
        ("speech_seconds", 20.0, 1.5, ["", "0", "-1", "nan", "inf"]),
        ("speech_per_hour", 20, 8, ["0", "-1", "1.5"]),
        ("speech_per_day", 300, 12, ["0", "-1", "1.5"]),
        ("speech_max_bytes", 1000000, 1000, ["999", "10000001", "1.5"]),
        (
            "embeddings_base_url",
            "https://api.openai.com/v1",
            "http://localhost:5555/v1",
            ["http://example.com", "ftp://localhost", "https://user:pw@host"],
        ),
        (
            "speech_base_url",
            "https://api.deepgram.com",
            "http://[::1]:5555",
            ["http://example.com", "https://example.com/?x=1", "https://"],
        ),
        ("model_effort", "low", "max", ["", "HIGH", "extreme"]),
        ("model_seconds", 60.0, 0.5, ["", "0", "-1", "nan", "inf"]),
        ("live_max_output_tokens", 1024, 16000, ["0", "-1", "16001", "1.5"]),
        ("live_max_turns", 8, 50, ["0", "51", "1.5"]),
        ("live_token_budget", 40000, 1, ["0", "-1", "1.5"]),
        ("live_conversation_tokens", 150000, 2, ["0", "-1", "1.5"]),
        ("live_runs_per_hour", 10, 3, ["0", "-1", "1.5"]),
        ("live_runs_per_day", 300, 4, ["0", "-1", "1.5"]),
    ],
)
def test_service_settings(monkeypatch, field, default, override, invalid):
    """Read and validate each service setting and limit independently."""
    variable = f"HARNESS_BUILDER_{field.upper()}"
    monkeypatch.delenv(variable, raising=False)
    assert getattr(Settings.from_env(), field) == default
    monkeypatch.setenv(variable, str(override))
    assert getattr(Settings.from_env(), field) == override
    for value in invalid:
        monkeypatch.setenv(variable, value)
        with pytest.raises(ValueError, match=variable):
            Settings.from_env()


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max"])
def test_effort_levels(monkeypatch, effort):
    """Every supported effort level is selectable."""
    monkeypatch.setenv("HARNESS_BUILDER_MODEL_EFFORT", effort)
    assert Settings.from_env().model_effort == effort


@pytest.mark.parametrize(
    ("raw", "enabled"), [(None, False), ("1", True), ("0", False), ("TrUe", True), ("FALSE", False)]
)
def test_enable_and_key(monkeypatch, raw, enabled):
    """Only an enabled server reads a key and empty credentials count as unset."""
    if raw is None:
        monkeypatch.delenv("HARNESS_BUILDER_LIVE_ENABLED", raising=False)
    else:
        monkeypatch.setenv("HARNESS_BUILDER_LIVE_ENABLED", raw)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert Settings.from_env().model_api_key is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    settings = Settings.from_env()
    assert settings.live_enabled is enabled
    assert settings.model_api_key is None and not settings.live_available
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-private-key")
    settings = Settings.from_env()
    assert settings.model_api_key == ("fake-private-key" if enabled else None)
    assert settings.live_available is enabled
    assert "fake-private-key" not in repr(settings)


@pytest.mark.parametrize("value", ["", "yes", "2", "false!"])
def test_invalid_enable(monkeypatch, value):
    """Reject ambiguous spellings of the live switch."""
    monkeypatch.setenv("HARNESS_BUILDER_LIVE_ENABLED", value)
    with pytest.raises(ValueError, match="HARNESS_BUILDER_LIVE_ENABLED"):
        Settings.from_env()


@pytest.mark.parametrize(
    "value",
    [
        "https://api.anthropic.com",
        "https://gateway.example.com/claude",
        "http://localhost:8423",
        "http://127.0.0.1:8423",
        "http://[::1]:8423",
    ],
)
def test_model_base_url_accepted(monkeypatch, value):
    """The key may go to an https address, or to plain http on this machine only."""
    monkeypatch.setenv("HARNESS_BUILDER_MODEL_BASE_URL", value)
    assert Settings.from_env().model_base_url == value


@pytest.mark.parametrize(
    "value",
    [
        "http://example.com",
        "http://localhost.example.com",
        "ftp://example.com",
        "example.com",
        "https://",
        "https://user:secret@example.com",
        "https://example.com/?next=x",
        "https://example.com/#x",
        "http://localhost:notaport",
    ],
)
def test_model_base_url_rejected(monkeypatch, value):
    """Refuse an address that would expose the key or is not an address at all."""
    monkeypatch.setenv("HARNESS_BUILDER_MODEL_BASE_URL", value)
    with pytest.raises(ValueError, match="HARNESS_BUILDER_MODEL_BASE_URL"):
        Settings.from_env()


def test_model_base_url_ignores_the_sdk_variable(monkeypatch):
    """An ANTHROPIC_BASE_URL left in the environment never decides where the key goes."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://somewhere-else.invalid")
    monkeypatch.delenv("HARNESS_BUILDER_MODEL_BASE_URL", raising=False)
    assert Settings.from_env().model_base_url == "https://api.anthropic.com"


@pytest.mark.parametrize(
    ("feature", "key"), [("embeddings", "OPENAI_API_KEY"), ("speech", "DEEPGRAM_API_KEY")]
)
def test_optional_service_switch_and_private_key(monkeypatch, feature, key):
    switch = f"HARNESS_BUILDER_{feature.upper()}_ENABLED"
    monkeypatch.delenv(switch, raising=False)
    monkeypatch.setenv(key, "secret-for-test")
    get = os.environ.get

    def guarded_get(name, *args):
        assert name != key, "disabled feature read its key"
        return get(name, *args)

    with monkeypatch.context() as context:
        context.setattr(os.environ, "get", guarded_get)
        for value in (None, "false", "0"):
            if value is not None:
                monkeypatch.setenv(switch, value)
            settings = Settings.from_env()
            assert getattr(settings, feature + "_enabled") is False
            assert getattr(settings, feature + "_api_key") is None
            assert getattr(settings, feature + "_available") is False
    for value in ("1", "TrUe"):
        monkeypatch.setenv(switch, value)
        monkeypatch.setenv(key, "secret-for-test")
        settings = Settings.from_env()
        assert getattr(settings, feature + "_api_key") == "secret-for-test"
        assert getattr(settings, feature + "_available") is True
        assert "secret-for-test" not in repr(settings)
        monkeypatch.setenv(key, "")
        settings = Settings.from_env()
        assert getattr(settings, feature + "_api_key") is None
        assert getattr(settings, feature + "_available") is False
    monkeypatch.setenv(switch, "yes")
    with pytest.raises(ValueError, match=switch):
        Settings.from_env()
