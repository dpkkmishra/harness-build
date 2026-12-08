"""Short reference documents for the demo search tool."""

import re

from .._model import Model


class Document(Model):
    """A titled passage from the bundled harness reference."""

    title: str
    text: str


DOCUMENTS = (
    Document(
        title="The agent loop",
        text="On each turn the harness builds a request and calls the model. "
        "If the model asks for tools, the harness processes the calls in order. "
        "The loop can then continue with the results or stop at a limit.",
    ),
    Document(
        title="The context window",
        text="Each request includes the system prompt, the available tools and the conversation. "
        "The harness estimates the tokens for each part and records the counts "
        "before calling the model.",
    ),
    Document(
        title="Compaction",
        text="When the estimated context exceeds the trigger, the harness can replace older "
        "messages with a short note. It keeps recent messages together with their tool calls "
        "and can carry the question forward. It skips a cut that would not reduce the estimate.",
    ),
    Document(
        title="Tool result truncation",
        text="Truncation keeps the first part of a long tool result and adds a line giving the "
        "number of omitted characters. The model sees the shortened result on its next turn. "
        "The event for the finished tool still contains the full result.",
    ),
    Document(
        title="The permission gate",
        text="Before running a known tool, the harness checks the rules that match its name "
        "and arguments. Deny takes priority over ask, and ask takes priority over allow. "
        "The default applies when no rule matches. An ask decision needs a resolver to allow it.",
    ),
    Document(
        title="Hooks",
        text="After permission is granted, a hook can log the call or block it before it runs. "
        "After the tool finishes, hooks can log the result or redact matching text before "
        "the model sees it. Hooks in each phase run in the order given.",
    ),
    Document(
        title="Tool calls and results",
        text="Each call names a tool and supplies its arguments and an identifier. "
        "The harness uses that identifier to pair the result with the call. "
        "It sends the results of one turn together in a single user message.",
    ),
    Document(
        title="Turn and token limits",
        text="After a tool turn, the harness checks the total tokens used and the number of "
        "turns taken. If both limits are reached, the token budget determines the status. "
        "A final model answer ends the run before either limit is checked.",
    ),
)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.lower()))


def search_documents(query: str, limit: int = 3) -> list[Document]:
    """Rank passages by distinct matching words, keeping document order for ties."""
    words = _words(query)
    if not words or limit <= 0:
        return []
    scores = [(len(words & _words(f"{doc.title} {doc.text}")), doc) for doc in DOCUMENTS]
    ranked = sorted(scores, key=lambda pair: pair[0], reverse=True)
    return [doc for score, doc in ranked if score][:limit]
