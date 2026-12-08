import json
import runpy
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2
import pytest

from harness_builder import HarnessDefinition, to_json, to_markdown, to_python
from harness_builder.demo import DEMO_TOOL_SPECS, PRESETS, SCENARIOS
from src import create_app
from src.settings import Settings

DEFINITION = HarnessDefinition(id="demo", name="Demo")
BODY = {"definition": DEFINITION.model_dump(mode="json"), "format": "json"}


def client(settings: Settings | None = None) -> httpx2.AsyncClient:
    transport = httpx2.ASGITransport(app=create_app(settings or Settings()))
    return httpx2.AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.parametrize(
    ("export_format", "filename", "media_type", "render"),
    [
        ("json", "demo.json", "application/json", to_json),
        ("python", "demo.py", "text/x-python", to_python),
        ("markdown", "demo.md", "text/markdown", to_markdown),
    ],
)
async def test_export_returns_each_format(
    export_format: str, filename: str, media_type: str, render: object
) -> None:
    async with client() as http:
        response = await http.post("/export", json={**BODY, "format": export_format})

    assert response.status_code == 200
    assert callable(render)
    assert response.json() == {
        "format": export_format,
        "filename": filename,
        "media_type": media_type,
        "content": render(DEFINITION),
    }


@pytest.mark.parametrize(
    "body",
    [
        {**BODY, "format": "yaml"},
        {"format": "json"},
        {**BODY, "extra": 1},
        {"definition": {"id": "Not A Slug", "name": "Demo"}, "format": "json"},
        {"definition": {"id": "demo", "name": "Demo", "unknown": True}, "format": "json"},
        {
            "definition": {
                "id": "demo",
                "name": "Demo",
                "context": {"system_prompt": "x" * 20_001},
            },
            "format": "json",
        },
    ],
)
async def test_export_rejects_invalid_requests(body: dict[str, object]) -> None:
    async with client() as http:
        response = await http.post("/export", json=body)

    assert response.status_code == 422


async def test_body_over_the_limit_is_refused_by_its_declared_length() -> None:
    async with client(Settings(max_body_bytes=200)) as http:
        response = await http.post("/export", content=b"x" * 201)

    assert response.status_code == 413
    assert response.json() == {"detail": "The request body is too large."}


async def test_body_over_the_limit_is_refused_when_sent_in_chunks() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(10):
            yield b"x" * 50

    async with client(Settings(max_body_bytes=200)) as http:
        response = await http.post(
            "/export", content=chunks(), headers={"content-type": "application/json"}
        )

    assert response.status_code == 413


async def test_body_at_the_limit_is_accepted() -> None:
    payload = json.dumps(BODY).encode()
    async with client(Settings(max_body_bytes=len(payload))) as http:
        response = await http.post(
            "/export", content=payload, headers={"content-type": "application/json"}
        )

    assert response.status_code == 200


async def test_only_listed_origins_may_call_from_a_browser() -> None:
    settings = Settings(allowed_origins=("https://app.example",))
    async with client(settings) as http:
        allowed = await http.post("/export", json=BODY, headers={"origin": "https://app.example"})
        other = await http.post("/export", json=BODY, headers={"origin": "https://evil.example"})

    assert allowed.headers["access-control-allow-origin"] == "https://app.example"
    assert "access-control-allow-origin" not in other.headers


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "HARNESS_BUILDER_ALLOWED_ORIGINS", " https://a.example/ , https://b.example ,"
    )
    monkeypatch.setenv("HARNESS_BUILDER_MAX_BODY_BYTES", "1000")
    assert Settings.from_env() == Settings(
        allowed_origins=("https://a.example", "https://b.example"), max_body_bytes=1000
    )


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HARNESS_BUILDER_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("HARNESS_BUILDER_MAX_BODY_BYTES", raising=False)
    assert Settings.from_env() == Settings(
        allowed_origins=("http://localhost:3000",), max_body_bytes=512 * 1024
    )


@pytest.mark.parametrize("value", ["0", "-5", "lots", "1.5"])
def test_settings_reject_a_bad_limit(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("HARNESS_BUILDER_MAX_BODY_BYTES", value)
    with pytest.raises(ValueError, match="HARNESS_BUILDER_MAX_BODY_BYTES"):
        Settings.from_env()


async def test_catalog_lists_presets_scenarios_and_tools() -> None:
    async with client() as http:
        response = await http.get("/catalog")

    assert response.status_code == 200
    body = response.json()
    assert [len(body[key]) for key in ("presets", "scenarios", "tools")] == [8, 22, 17]
    assert [item["read_only"] for item in body["tools"]] == [s.read_only for s in DEMO_TOOL_SPECS]
    assert [HarnessDefinition.model_validate(item) for item in body["presets"]] == list(PRESETS)
    assert [item["id"] for item in body["scenarios"]] == [scenario.id for scenario in SCENARIOS]
    assert all("script" not in item for item in body["scenarios"])
    assert set(body["scenarios"][0]) == {"id", "preset_id", "title", "question", "shows", "spoken"}
    assert {s["id"] for s in body["scenarios"] if s["spoken"]} == {"book-visit", "mumbled"}
    assert [item["name"] for item in body["tools"]] == [spec.name for spec in DEMO_TOOL_SPECS]


async def test_python_export_of_a_preset_carries_the_demo_tool_specs(tmp_path: Path) -> None:
    preset = PRESETS[1]
    body = {"definition": preset.model_dump(mode="json"), "format": "python"}
    async with client() as http:
        response = await http.post("/export", json=body)

    path = tmp_path / response.json()["filename"]
    path.write_text(response.json()["content"])
    namespace = runpy.run_path(str(path), run_name="exported")
    assert namespace["DEFINITION"] == preset
    by_name = {spec.name: spec for spec in DEMO_TOOL_SPECS}
    assert [tool.spec for tool in namespace["TOOLS"]] == [
        by_name[name] for name in preset.tools.enabled
    ]


@pytest.mark.parametrize("preset", PRESETS, ids=lambda preset: preset.id)
async def test_every_preset_exports_in_every_format(preset: HarnessDefinition) -> None:
    async with client() as http:
        for export_format in ("json", "python", "markdown"):
            response = await http.post(
                "/export",
                json={"definition": preset.model_dump(mode="json"), "format": export_format},
            )
            assert response.status_code == 200
            assert response.json()["content"]


async def test_catalog_skills_and_exports():
    from harness_builder.demo import demo_skills

    skills = demo_skills()
    definition = {
        "id": "clinic",
        "name": "Clinic",
        "skills": {"enabled": ["booking-calls"]},
        "tools": {"enabled": ["find_slots"]},
    }
    async with client() as http:
        catalog = (await http.get("/catalog")).json()
        assert catalog["skills"] == [{"name": s.name, "description": s.description} for s in skills]
        assert catalog["tools"] == [s.model_dump(mode="json") for s in DEMO_TOOL_SPECS]
        for fmt, render in [("markdown", to_markdown), ("python", to_python)]:
            response = await http.post("/export", json={"format": fmt, "definition": definition})
            assert response.json()["content"] == render(
                HarnessDefinition.model_validate(definition), specs=DEMO_TOOL_SPECS, skills=skills
            )


async def test_validate_accepts_every_preset() -> None:
    """A definition that can be run is reported as valid, with nothing to fix."""
    async with client() as http:
        for preset in PRESETS:
            response = await http.post("/validate", json=preset.model_dump(mode="json"))
            assert response.status_code == 200
            assert response.json() == {"valid": True, "problems": []}


async def test_validate_names_each_problem_without_repeating_the_input() -> None:
    """The editor learns which field is wrong; nothing the visitor typed is echoed back."""
    body = DEFINITION.model_dump(mode="json")
    body["name"] = "SECRET-NAME-" + "x" * 200
    body["loop"]["max_turns"] = 0
    body["sub_agents"]["max_runs"] = 11
    body["permissions"]["rules"] = [{"tool": "SECRET tool with spaces", "decision": "maybe"}]
    body["surprise"] = "SECRET-EXTRA"
    async with client() as http:
        response = await http.post("/validate", json=body)
    assert response.status_code == 200
    result = response.json()
    assert result["valid"] is False
    paths = {problem["path"] for problem in result["problems"]}
    assert {"name", "loop.max_turns", "sub_agents.max_runs", "surprise"} <= paths
    assert any(path.startswith("permissions.rules.0") for path in paths)
    assert all(problem["message"] for problem in result["problems"])
    assert "SECRET" not in response.text


async def test_validate_bounds_its_answer_and_its_input() -> None:
    """Many problems are cut to fifty, and an oversized body never reaches the check."""
    body = DEFINITION.model_dump(mode="json")
    body["permissions"]["rules"] = [{"tool": "not a tool name!", "decision": "maybe"}] * 50
    async with client() as http:
        response = await http.post("/validate", json=body)
        assert response.status_code == 200
        assert len(response.json()["problems"]) == 50
        not_an_object = await http.post("/validate", json=["a", "list"])
        assert not_an_object.status_code == 422
        huge = await http.post("/validate", content=b"{" + b" " * 600_000 + b"}")
        assert huge.status_code == 413
