"""Load bounded, ordered project instructions from an application-owned workspace."""

from collections.abc import Sequence
from typing import Annotated, Protocol

from pydantic import AfterValidator, Field

from ._model import Model

MAX_INSTRUCTION_CHARS = 8000


def _relative(path: str) -> str:
    if path.startswith("/") or ".." in path.split("/"):
        raise ValueError("Use a relative instruction name without parent segments.")
    return path


type InstructionPath = Annotated[
    str,
    Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._/-]+$"),
    AfterValidator(_relative),
]


class InstructionSource(Protocol):
    """Where instruction files come from. The application owns it.

    Instruction files reach the prompt without passing the permission gate or
    any hook, so a source must serve only files meant to be instructions and
    answer None for everything else.
    """

    def read(self, path: str) -> str | None: ...


class InstructionFile(Model):
    path: InstructionPath
    found: bool
    characters: int
    truncated: bool


class LoadedInstruction(Model):
    """Keep the visible prefix and original size so replay never needs the omitted text."""

    path: InstructionPath
    text: str | None = Field(max_length=MAX_INSTRUCTION_CHARS)
    characters: int = Field(ge=0)

    @classmethod
    def load(cls, path: str, source: InstructionSource | None) -> "LoadedInstruction":
        try:
            text = source.read(path) if source is not None else None
        except Exception:
            text = None
        return cls(
            path=path,
            text=text[:MAX_INSTRUCTION_CHARS] if text is not None else None,
            characters=len(text) if text is not None else 0,
        )

    def metadata(self) -> InstructionFile:
        return InstructionFile(
            path=self.path,
            found=self.text is not None,
            characters=self.characters,
            truncated=self.characters > MAX_INSTRUCTION_CHARS,
        )

    def section(self) -> str:
        if self.text is None:
            return ""
        section = f"Project instructions from {self.path}:\n{self.text}"
        omitted = self.characters - len(self.text)
        if omitted:
            section += f"\n[Truncated: {omitted} characters omitted.]"
        return section


def load_instructions(
    paths: Sequence[str], source: InstructionSource | None
) -> list[LoadedInstruction]:
    by_path = {path: LoadedInstruction.load(path, source) for path in dict.fromkeys(paths)}
    return [by_path[path] for path in paths]
