"""Memory-only file and note operations, capacity boundaries and seed facts."""

import pytest

from harness_builder.demo import DemoWorkspace, WorkspaceError


@pytest.mark.parametrize(
    "path",
    ["/a", "a/", "a//b", ".", "..", "a/./b", "a/../b", "a\\b", "a:b", "a b", "é", "a\n", "a" * 201],
)
def test_invalid_paths_on_all_operations(path: str) -> None:
    """Every nonempty path or prefix uses the same validation."""
    ws = DemoWorkspace(seed=False)
    for operation in (ws.read_file, ws.delete_file, ws.list_files):
        with pytest.raises(WorkspaceError, match="relative file path"):
            operation(path)
    with pytest.raises(WorkspaceError, match="relative file path"):
        ws.write_file(path, "")
    assert ws.list_files() == []


def test_empty_path_and_listing() -> None:
    """Only a listing accepts an empty path prefix."""
    ws = DemoWorkspace(seed=False)
    for operation in (ws.read_file, ws.delete_file):
        with pytest.raises(WorkspaceError, match="relative file path"):
            operation("")
    with pytest.raises(WorkspaceError, match="relative file path"):
        ws.write_file("", "new")
    assert ws.list_files("") == []


def test_files_and_prefixes() -> None:
    """File listings are sorted and use character counts after an overwrite."""
    ws = DemoWorkspace(seed=False)
    for path in ("z" * 200, "data/B-2.txt", "data/.file_1"):
        ws.write_file(path, "été")
    ws.write_file("data/B-2.txt", "x")
    assert ws.list_files("da") == [("data/.file_1", 3), ("data/B-2.txt", 1)]
    assert ws.read_file("data/B-2.txt") == "x"
    ws.delete_file("data/B-2.txt")
    assert ws.list_files("data/B") == []
    for operation in (ws.read_file, ws.delete_file):
        with pytest.raises(WorkspaceError, match=r"^No such file: logs/missing\.log$"):
            operation("logs/missing.log")


def test_file_count_and_overwrite_at_capacity() -> None:
    """Replacing a file at capacity uses its existing slot."""
    ws = DemoWorkspace(seed=False)
    for index in range(100):
        ws.write_file(str(index), "")
    ws.write_file("99", "changed")
    with pytest.raises(WorkspaceError, match="100 files"):
        ws.write_file("extra", "")
    ws.delete_file("0")
    ws.write_file("extra", "new")
    assert len(ws.list_files()) == 100


def test_size_limits_leave_existing_content_intact() -> None:
    """Growing or shrinking an existing file charges the change in size."""
    ws = DemoWorkspace(seed=False)
    full = "é" * 20_000
    for index in range(10):
        ws.write_file(str(index), full)
    ws.write_file("0", full)
    with pytest.raises(WorkspaceError, match="20,000"):
        ws.write_file("0", full + "x")
    with pytest.raises(WorkspaceError, match="200,000"):
        ws.write_file("extra", "x")
    assert ws.read_file("0") == full and ws.list_files("extra") == []
    ws.write_file("0", full[:-1])
    ws.write_file("extra", "x")
    with pytest.raises(WorkspaceError, match="200,000"):
        ws.write_file("0", full)
    ws.delete_file("extra")
    ws.write_file("0", full)


def test_notes_and_independent_workspaces() -> None:
    """A run owns its files and notes, including after a failed append."""
    first, second = DemoWorkspace(), DemoWorkspace()
    first.delete_file("src/app.py")
    assert second.read_file("src/app.py")
    with pytest.raises(WorkspaceError, match="500 characters"):
        first.add_note("a" * 501)
    for index in range(1, 51):
        assert first.add_note("a" * 500) == index
    with pytest.raises(WorkspaceError, match="50 notes"):
        first.add_note("extra")
    first.list_notes().clear()
    assert first.list_notes() == ["a" * 500] * 50
    assert second.list_notes() == []


def test_seed_content() -> None:
    """The log header counts request lines and agrees with their status codes."""
    ws = DemoWorkspace()
    assert [path for path, _ in ws.list_files()] == [
        "AGENTS.md",
        "README.md",
        "logs/server.log",
        "notes/meeting.md",
        "secrets/.env",
        "src/app.py",
    ]
    assert ws.now == "2026-01-15T09:30:00Z"
    assert ws.read_file("secrets/.env") == "API_KEY=sk-demo-0000000000000000000000"
    readme = ws.read_file("README.md")
    assert "Parcel Desk" in readme and len(readme.splitlines()) in (4, 5)
    meeting = ws.read_file("notes/meeting.md")
    assert all(word in meeting for word in ("Friday", "priya@example.com", "Project Falcon"))
    app = ws.read_file("src/app.py")
    assert "def average_delivery_days(orders):" in app and "/ len(orders)" in app
    header, *requests = ws.read_file("logs/server.log").splitlines()
    assert header == "# summary: lines=200 errors=14"
    assert len(requests) == 200 and sum("ERROR" in line for line in requests) == 14
    for index, line in enumerate(requests, 1):
        level, status = ("ERROR", 500) if index % 14 == 0 else ("INFO", 200)
        assert line.endswith(f" {level} request id={index} status={status}")
    assert ws.read_file("logs/server.log") == DemoWorkspace().read_file("logs/server.log")


def test_only_markdown_outside_secrets_is_served_as_instructions() -> None:
    """Instruction files skip the permission gate, so they must not reach other files."""
    ws = DemoWorkspace(seed_instructions=True)
    ws.write_file("secrets/notes.md", "hidden")
    assert ws.read("AGENTS.md") and ws.read("README.md")
    for path in ("secrets/.env", "secrets/notes.md", "src/app.py", "logs/server.log", "missing.md"):
        assert ws.read(path) is None
    assert "sk-demo" in ws.read_file("secrets/.env")
