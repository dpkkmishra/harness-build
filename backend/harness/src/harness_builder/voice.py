"""Input from speech-to-text and deterministic text for a speech synthesizer."""

import re
from typing import Literal

from pydantic import Field

from ._model import Model
from .retrieval import CITATION

type SpeechSource = Literal["deepgram", "browser", "typed", "scripted"]


class Heard(Model):
    confidence: float = Field(ge=0, le=1)
    duration_ms: int = Field(ge=0, le=120_000)
    source: SpeechSource


_LINK = re.compile(r"\[([^\[\]\n]{1,4000})\]\([^()\n]{0,4000}\)")
_ITEM = re.compile(r"^(?:[-*+•]|[0-9]{1,9}[.)])\s")
_QUOTES = re.compile(r"(?<!\w)['\u2019]|['\u2019](?!\w)")
_SYMBOLS = str.maketrans(
    {
        "%": " percent ",
        "&": " and ",
        "+": " plus ",
        "=": " equals ",
        "@": " at ",
        '"': "",
        "“": "",
        "”": "",
        "\u2018": "",
        "`": "",
        "*": "",
        "_": "",
    }
)
_MORE = "I can tell you more if you like."


def speakable(text: str, max_chars: int) -> str:
    """Flatten common Markdown and fit the reply, including its closing offer."""
    lines = []
    for line in text.splitlines():
        line = line.strip().lstrip("># ").strip()
        if line.startswith(("```", "~~~")):
            fence = line[:3]
            if fence not in line[3:]:
                continue
            line = line.replace(fence, "")
        item = _ITEM.match(line)
        if item:
            line = line[item.end() :]
        line = CITATION.sub("", _LINK.sub(r"\1", line))
        line = _QUOTES.sub("", line.translate(_SYMBOLS)).strip()
        if item and line and line[-1] not in ".!?":
            line += "."
        lines.append(line)
    spoken = " ".join(" ".join(lines).split())
    spoken = re.sub(r" ([.,!?])", r"\1", spoken)
    if len(spoken) <= max_chars:
        return spoken
    limit = max_chars - len(_MORE) - 1
    if limit <= 0:
        return _MORE[: max(0, max_chars)]
    prefix = spoken[:limit]
    ends = (i + 1 for i, char in enumerate(prefix) if char in ".!?" and spoken[i + 1].isspace())
    sentence = max(ends, default=0)
    if sentence:
        prefix = prefix[:sentence]
    elif not spoken[limit].isspace():
        prefix = prefix.rpartition(" ")[0]
    return f"{prefix.rstrip()} {_MORE}".lstrip()
