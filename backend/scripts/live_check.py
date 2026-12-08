"""Check the paid services with real keys. This spends a little money (about a cent).

Run from the `backend` folder once `.env` holds the keys:

    uv run --env-file .env python scripts/live_check.py --spend
    uv run --env-file .env python scripts/live_check.py --spend --audio question.wav

Each service is checked only when its switch and key are set. The checks cover
what the stand-ins cannot prove:

- the model: that the service accepts the requests the adapter builds, that
  hidden reasoning survives a tool loop, and that a conversation compacted in
  the middle of a tool loop (reasoning dropped) is still accepted;
- a coding task: that a real model reads the project instructions, keeps the
  plan, passes the finish check, never has an earlier message changed under
  it, and that the provider really reads the marked prompt from its cache;
- a delegated task: that a real model hands a long read to a sub-agent, that the
  sub-agent's context is the large one, and that only its report comes back;
- embeddings: that vectors come back and the handbook search runs in hybrid mode;
- the answer cache: that a reworded question is answered from the cache by
  meaning without calling the model, and a look-alike question is not;
- speech: that a short recording is transcribed, and that what was heard runs
  through the voice harness. This needs `--audio` with a short recording.

Without `--spend` it only says what it would do.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

import httpx2
from anthropic import AsyncAnthropic
from openai import AsyncOpenAI

from harness_builder import (
    AnswerCache,
    CacheChecked,
    CacheStored,
    CompactionConfig,
    ContextBuilt,
    ContextCompacted,
    EmbeddingError,
    FinishChecked,
    Harness,
    HarnessDefinition,
    Heard,
    InstructionsLoaded,
    MemoryAnswerCache,
    Message,
    ModelCalled,
    ModelError,
    ModelRequest,
    ModelResponse,
    PermissionRequest,
    PlanUpdated,
    ProviderBlock,
    Retriever,
    RunFinished,
    RunResult,
    SubAgentEvent,
    SubAgentFinished,
    ToolFinished,
)
from harness_builder.adapters.anthropic import AnthropicModel
from harness_builder.adapters.openai import OpenAIEmbedder
from harness_builder.demo import DemoWorkspace, demo_retriever, demo_skills, demo_tools, get_preset
from harness_builder.retrieval import keywords
from src.settings import Settings
from src.speech import DeepgramTranscriber, SpeechError

# Dollars per million tokens for the default model, for prompts up to 100,000 tokens.
INPUT_PRICE = 0.10
OUTPUT_PRICE = 0.50
# What the provider charges for cached prompt tokens, as a share of the input price.
CACHE_READ_SHARE = 0.1
CACHE_WRITE_SHARE = 1.25
AUDIO_TYPES = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".m4a": "audio/mp4",
}


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


class _Explaining:
    """Pass calls to the adapter and keep the service's own reason when one fails.

    The adapter shows visitors a fixed sentence. The person running this check
    is the key's owner, so here the real reason is worth printing.
    """

    def __init__(self, model: AnthropicModel, reasons: list[str]) -> None:
        self.name = model.name
        self._reasons = reasons
        self._model = model

    async def complete(self, request: ModelRequest) -> ModelResponse:
        try:
            return await self._model.complete(request)
        except ModelError as exc:
            cause = exc.__cause__
            detail = getattr(cause, "message", "") or str(cause or "")
            self._reasons.append(f"{type(cause).__name__}: {detail}"[:500])
            raise


class _Approve:
    """Say yes to every permission question, as a person watching the run would."""

    async def resolve(self, request: PermissionRequest) -> bool:
        return True


class _Check:
    """Run questions and print one line per expectation."""

    def __init__(self) -> None:
        self.reasons: list[str] = []
        self.failed = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0

    async def ask(
        self,
        model: _Explaining,
        definition: HarnessDefinition,
        question: str,
        history: Sequence[Message] = (),
        heard: Heard | None = None,
        *,
        approve: bool = False,
        answer_cache: AnswerCache | None = None,
        retriever: Retriever | None = None,
    ) -> RunResult:
        workspace = DemoWorkspace.for_harness(definition)
        harness = Harness(
            definition,
            model=model,
            tools=demo_tools(workspace),
            skills=demo_skills(),
            instructions=workspace,
            retriever=demo_retriever() if retriever is None else retriever,
            answer_cache=answer_cache,
            permission_resolver=_Approve() if approve else None,
        )
        result = await harness.run(question, history=history, heard=heard)
        self.input_tokens += result.usage.input_tokens
        self.output_tokens += result.usage.output_tokens
        self.cache_read_tokens += result.usage.cache_read_input_tokens
        self.cache_write_tokens += result.usage.cache_creation_input_tokens
        return result

    def expect(self, passed: bool, what: str) -> None:
        _say(("  pass  " if passed else "  FAIL  ") + what)
        if not passed:
            self.failed += 1
            for reason in self.reasons:
                _say("        the service said: " + reason)
        self.reasons.clear()

    @staticmethod
    def note(what: str) -> None:
        _say("  note  " + what)


def _reasoning(result: RunResult) -> int:
    """Count the model replies in a run that came with hidden reasoning."""
    return sum(
        any(isinstance(block, ProviderBlock) for block in event.response.content)
        for event in result.events
        if isinstance(event, ModelCalled)
    )


async def check_model(run: _Check, quick: _Explaining, thoughtful: _Explaining) -> None:
    """Ask the model questions that exercise tools, memory, reasoning and compaction."""
    everyday = get_preset("everyday-assistant")

    _say("1. A tool call and back")
    first = await run.ask(quick, everyday, "Use the calculator to work out 17 * 23, then tell me.")
    tools = [event for event in first.events if isinstance(event, ToolFinished)]
    run.expect(first.status == "completed", f"the run completed (status: {first.status})")
    run.expect(any(event.tool_name == "calculator" for event in tools), "the calculator was called")
    run.expect("391" in first.answer, "the answer contains 391")
    calls = [event for event in first.events if isinstance(event, ModelCalled)]
    run.expect(
        bool(calls) and not calls[0].usage_estimated and calls[0].usage.input_tokens > 0,
        "the service reported real token usage",
    )

    _say("2. A follow-up question on the same conversation")
    second = await run.ask(
        quick,
        everyday,
        "What number did you just work out? Reply with the number only.",
        first.messages,
    )
    run.expect(second.status == "completed", f"the run completed (status: {second.status})")
    run.expect("391" in second.answer, "the model remembered 391")

    _say("3. Hidden reasoning passed back through a tool loop (higher effort)")
    third = await run.ask(
        thoughtful,
        everyday,
        "A shop sells pens at 17 each. I buy 23 and pay with a 500 note. "
        "Use the calculator for each sum, one call at a time, and tell me my change.",
    )
    run.expect(third.status == "completed", f"the run completed (status: {third.status})")
    run.expect("109" in third.answer, "the answer contains 109")
    reasoned = _reasoning(third)
    if reasoned:
        run.note(
            f"{reasoned} of the model's replies came with hidden reasoning, and it was accepted"
        )
    else:
        run.note("the model did not reason on this question, so reasoning was not exercised")

    _say("4. A conversation compacted in the middle of a tool loop")
    built = next(event for event in third.events if isinstance(event, ContextBuilt))
    tight = everyday.model_copy(
        update={
            "context": everyday.context.model_copy(
                update={
                    "compaction": CompactionConfig(
                        enabled=True,
                        # Just above the starting size, so two tool results force a compaction.
                        trigger_tokens=built.tokens.total + 60,
                        keep_last_messages=2,
                        keep_question=True,
                    )
                }
            )
        }
    )
    fourth = await run.ask(
        thoughtful,
        tight,
        "Do this one tool call at a time, waiting for each result: first list the files, "
        "then read notes/meeting.md, then read src/app.py. "
        "Then tell me who release questions should be sent to.",
    )
    compactions = sum(isinstance(event, ContextCompacted) for event in fourth.events)
    run.expect(
        fourth.status == "completed",
        f"the service accepted every request (status: {fourth.status})",
    )
    run.expect("priya" in fourth.answer.lower(), "the answer names the right person")
    if compactions:
        run.note(
            f"compacted {compactions} time(s) during the loop; "
            f"{_reasoning(fourth)} replies came with reasoning, which compaction then dropped"
        )
    else:
        run.note("the model finished before the conversation was compacted: not exercised")

    _say("5. A follow-up after compaction")
    fifth = await run.ask(
        thoughtful, tight, "Who was that again? Reply with the email address only.", fourth.messages
    )
    run.expect(
        fifth.status == "completed", f"the service accepted the history (status: {fifth.status})"
    )
    run.expect("priya@example.com" in fifth.answer.lower(), "the model still knows the answer")


async def check_coding(run: _Check, model: _Explaining) -> None:
    """Give the coding agent a real fix and watch the plan, the finish check and the cache."""
    _say("6. A coding task: instructions, plan, permission, finish check, prompt cache")
    result = await run.ask(
        model,
        get_preset("coding-agent"),
        "Fix the crash in src/app.py when there are no orders.",
        approve=True,
    )
    run.expect(
        result.status == "completed",
        f"the service accepted every request (status: {result.status})",
    )
    loaded = [event for event in result.events if isinstance(event, InstructionsLoaded)]
    run.expect(
        bool(loaded) and loaded[0].files[0].path == "AGENTS.md" and loaded[0].files[0].found,
        "the project instructions were loaded from AGENTS.md",
    )
    tools = [event for event in result.events if isinstance(event, ToolFinished)]
    run.expect(
        any(e.tool_name == "write_file" and not e.result.is_error for e in tools),
        "the model changed the file after the permission was given",
    )
    tests = [event for event in tools if event.tool_name == "run_tests"]
    run.expect(
        bool(tests) and tests[-1].result.content == "2 passed",
        "the last test run passed",
    )
    finished = result.events[-1]
    run.expect(
        isinstance(finished, RunFinished) and finished.finish_passed is True,
        "the finish check accepted the answer",
    )
    calls = [event for event in result.events if isinstance(event, ModelCalled)]
    compactions = sum(isinstance(event, ContextCompacted) for event in result.events)
    breaks = [e.prefix.broken_by for e in calls[1:] if e.prefix is not None and e.prefix.broken_by]
    run.expect(
        len(breaks) <= compactions,
        f"no request changed an earlier message across {len(calls)} model calls"
        + (f" (apart from {compactions} compaction(s))" if compactions else ""),
    )
    read = sum(event.usage.cache_read_input_tokens for event in calls)
    written = sum(event.usage.cache_creation_input_tokens for event in calls)
    run.expect(
        read > 0,
        f"the provider read {read:,} prompt tokens from its cache and wrote {written:,}",
    )
    plans = [event for event in result.events if isinstance(event, PlanUpdated)]
    sent_back = sum(
        isinstance(event, FinishChecked) and event.action == "sent_back" for event in result.events
    )
    if plans:
        done = sum(step.status == "completed" for step in plans[-1].steps)
        run.note(
            f"the model updated its plan {len(plans)} time(s); "
            f"it ended with {done} of {len(plans[-1].steps)} steps done"
        )
    else:
        run.note("the model did not use the plan tool on this task")
    run.note(
        f"{_reasoning(result)} replies came with hidden reasoning; "
        f"the answer was sent back {sent_back} time(s)"
    )


async def check_delegation(run: _Check, model: _Explaining) -> None:
    """Ask the lead about a long file it cannot open and watch it hand the reading on."""
    _say("7. A delegated task: a sub-agent with its own context")
    definition = get_preset("lead-with-sub-agents")
    result = await run.ask(model, definition, "How many requests failed in logs/server.log?")
    run.expect(
        result.status == "completed",
        f"the service accepted every request (status: {result.status})",
    )
    children = [event for event in result.events if isinstance(event, SubAgentFinished)]
    run.expect(bool(children), f"the model handed the task on ({len(children)} sub-agent run(s))")
    if not children:
        return
    inside = [event.event for event in result.events if isinstance(event, SubAgentEvent)]
    reads = [
        event
        for event in inside
        if isinstance(event, ToolFinished)
        and event.tool_name == "read_file"
        and not event.result.is_error
    ]
    run.expect(bool(reads), "a sub-agent read the file with a tool the lead does not have")
    lead_peak = max(e.tokens.total for e in result.events if isinstance(e, ContextBuilt))
    child_peak = max(child.peak_context_tokens for child in children)
    run.expect(
        child_peak > lead_peak,
        f"the sub-agent's context grew to {child_peak:,} tokens; "
        f"the lead's largest was {lead_peak:,}",
    )
    log = DemoWorkspace.for_harness(definition).read_file("logs/server.log")
    conversation = sum(len(message.model_dump_json()) for message in result.messages)
    line = log.splitlines()[40]
    run.expect(
        line not in "".join(message.model_dump_json() for message in result.messages),
        f"the lead's whole conversation is {conversation:,} characters; "
        f"the file it asked about is {len(log):,} and never entered it",
    )
    run.expect("14" in result.answer, f"the answer names the count: {result.answer[:120]!r}")
    calls = [event for event in [*result.events, *inside] if isinstance(event, ModelCalled)]
    run.expect(
        result.usage.total == sum(event.usage.total for event in calls),
        f"the run's token count includes the sub-agent's ({result.usage.total:,} over "
        f"{len(calls)} model calls)",
    )
    for child in children:
        run.note(
            f"{child.agent} ended {child.status} after {child.turns} turn(s) "
            f"and returned {child.answer_chars:,} characters"
        )


async def check_answer_cache(run: _Check, settings: Settings, model: _Explaining) -> None:
    """Ask, reword, and change one key word, with real vectors deciding what is alike."""
    _say("9. The answer cache, matching by meaning")
    client = AsyncOpenAI(
        api_key=settings.embeddings_api_key,
        base_url=settings.embeddings_base_url,
        timeout=settings.embeddings_seconds,
        max_retries=1,
    )
    try:
        embedder = OpenAIEmbedder(model=settings.embedding_model, client=client)
        helpdesk = get_preset("cached-helpdesk")
        cache = MemoryAnswerCache(embedder)
        retriever = demo_retriever(embedder)

        async def ask(question: str) -> tuple[RunResult, CacheChecked | None, int]:
            result = await run.ask(
                model, helpdesk, question, answer_cache=cache, retriever=retriever
            )
            checked = next((e for e in result.events if isinstance(e, CacheChecked)), None)
            return result, checked, sum(isinstance(e, ModelCalled) for e in result.events)

        first, checked, calls = await ask(
            "How long do I have to ask for a refund on an annual plan?"
        )
        run.expect(
            first.status == "completed" and checked is not None and not checked.hit and calls > 0,
            "the first question missed the cache and the model answered",
        )
        stored = next((e for e in first.events if isinstance(e, CacheStored)), None)
        if stored is None or not stored.stored:
            reason = "nothing was reported" if stored is None else stored.reason
            run.note(f"the answer was not stored ({reason}), so matching was not exercised")
            return
        run.expect(True, "the grounded answer was stored")

        again, checked, calls = await ask(
            "how long do i have to ask for a refund on an annual plan"
        )
        run.expect(
            checked is not None and checked.hit and checked.kind == "exact" and calls == 0,
            "the same question in other letter case is answered from the cache, no model call",
        )
        reworded, checked, calls = await ask(
            "How long do I have to request a refund for an annual plan?"
        )
        alike = (
            "none" if checked is None or checked.similarity is None else f"{checked.similarity:.0%}"
        )
        run.expect(
            checked is not None and checked.hit and checked.kind == "semantic" and calls == 0,
            f"a reworded question is answered from the cache by meaning ({alike} alike)",
        )
        run.expect(reworded.answer == first.answer, "it gets the stored answer word for word")
        other, checked, calls = await ask(
            "How long do I have to ask for a refund on a monthly plan?"
        )
        alike = (
            "none" if checked is None or checked.similarity is None else f"{checked.similarity:.0%}"
        )
        run.expect(
            checked is not None and not checked.hit and calls > 0,
            f"a look-alike question about the monthly plan is not reused ({alike} alike)",
        )
        run.expect(
            "seven" in other.answer.lower() or "7" in other.answer,
            "and it gets the monthly policy, seven days",
        )
        del again
    finally:
        await client.close()


async def check_embeddings(run: _Check, settings: Settings) -> None:
    """Embed a little text and run the handbook search with real vectors."""
    _say("8. Embeddings and the handbook search")
    client = AsyncOpenAI(
        api_key=settings.embeddings_api_key,
        base_url=settings.embeddings_base_url,
        timeout=settings.embeddings_seconds,
        max_retries=1,
    )
    try:
        embedder = OpenAIEmbedder(model=settings.embedding_model, client=client)
        try:
            vectors = await embedder.embed(["annual plan refund", "hardware warranty"])
        except EmbeddingError as exc:
            cause = exc.__cause__
            run.reasons.append(f"{type(cause).__name__}: {getattr(cause, 'message', cause)}"[:500])
            run.expect(False, "vectors came back")
            return
        run.expect(
            len(vectors) == 2 and len(vectors[0]) > 100,
            f"two vectors came back ({len(vectors[0])} numbers each)",
        )
        config = get_preset("grounded-researcher").retrieval
        retriever = demo_retriever(embedder)
        question = "How long do I have to ask for a refund on an annual plan?"
        found = await retriever.retrieve(question, [question, keywords(question)], config)
        run.expect(
            found.mode_used == "hybrid" and found.embedder == settings.embedding_model,
            f"the search ran in {found.mode_used} mode with {found.embedder}",
        )
        run.expect(
            bool(found.passages) and "annual" in found.passages[0].source.lower(),
            "the annual refund policy is the first source",
        )
        # No word in common with the policy: only a search by meaning can find it.
        reworded = "Can I get my money back after paying for twelve months up front?"
        by_meaning = await retriever.retrieve(reworded, [reworded], config)
        run.expect(
            bool(by_meaning.passages) and "annual" in by_meaning.passages[0].source.lower(),
            "a reworded question, sharing no key word, still finds the annual refund policy",
        )
        unrelated = "What is the capital of France?"
        nothing = await retriever.retrieve(unrelated, [unrelated], config)
        run.expect(not nothing.passages, "an unrelated question finds no source")
    finally:
        await client.close()


async def check_speech(
    run: _Check, settings: Settings, model: _Explaining, audio: bytes, content_type: str
) -> None:
    """Transcribe one recording, then answer it through the voice harness."""
    _say("10. Speech-to-text and the voice harness")
    async with httpx2.AsyncClient(timeout=settings.speech_seconds) as http:
        transcriber = DeepgramTranscriber(
            client=http,
            base_url=settings.speech_base_url,
            api_key=settings.speech_api_key or "",
            model=settings.speech_model,
            language=settings.speech_language,
        )
        try:
            heard = await transcriber.transcribe(audio, content_type)
        except SpeechError:
            run.expect(False, "the recording was transcribed (check the key and the model name)")
            return
    run.expect(bool(heard.transcript.strip()), "the recording was transcribed")
    run.note(
        f'heard "{heard.transcript}" with {heard.confidence:.0%} confidence, '
        f"{heard.duration_ms / 1000:.1f} seconds"
    )
    receptionist = get_preset("voice-receptionist")
    spoken = Heard(confidence=heard.confidence, duration_ms=heard.duration_ms, source="deepgram")
    result = await run.ask(model, receptionist, heard.transcript, heard=spoken)
    run.expect(
        result.status in ("completed", "unclear_speech"),
        f"the voice harness finished (status: {result.status})",
    )
    kinds = sorted(
        {event.kind for event in result.events if event.type == "tool_routed" and event.kind}
    )
    run.note(f"tool kinds used: {', '.join(kinds) or 'none'}")
    finished = result.events[-1]
    run.note(f'spoken answer: "{getattr(finished, "spoken", None)}"')


async def check(settings: Settings, audio: bytes | None, content_type: str) -> int:
    """Run every check whose service is switched on and return how many expectations failed."""
    run = _Check()
    client = AsyncAnthropic(
        api_key=settings.model_api_key,
        base_url=settings.model_base_url,
        timeout=settings.model_seconds,
        max_retries=1,
    )
    try:
        quick = _Explaining(
            AnthropicModel(model=settings.model, client=client, effort=settings.model_effort),
            run.reasons,
        )
        thoughtful = _Explaining(
            AnthropicModel(model=settings.model, client=client, effort="high"), run.reasons
        )
        await check_model(run, quick, thoughtful)
        await check_coding(run, thoughtful)
        await check_delegation(run, quick)
        if settings.embeddings_available:
            await check_embeddings(run, settings)
            await check_answer_cache(run, settings, quick)
        else:
            _say(
                "8 and 9. Embeddings and the answer cache: skipped "
                "(HARNESS_BUILDER_EMBEDDINGS_ENABLED and OPENAI_API_KEY not set)"
            )
        if not settings.speech_available:
            _say(
                "10. Speech: skipped (HARNESS_BUILDER_SPEECH_ENABLED and DEEPGRAM_API_KEY not set)"
            )
        elif audio is None:
            _say("10. Speech: skipped (pass --audio with a short recording to check it)")
        else:
            await check_speech(run, settings, quick, audio, content_type)
    finally:
        await client.close()
    input_cost = (
        run.input_tokens
        + run.cache_read_tokens * CACHE_READ_SHARE
        + run.cache_write_tokens * CACHE_WRITE_SHARE
    ) * INPUT_PRICE
    cost = (input_cost + run.output_tokens * OUTPUT_PRICE) / 1_000_000
    _say(
        f"\nThe model used {run.input_tokens:,} tokens in and {run.output_tokens:,} out, "
        f"plus {run.cache_read_tokens:,} read from and {run.cache_write_tokens:,} written to "
        f"its prompt cache: about ${cost:.4f} at the default model's prices. "
        "Embeddings and a few seconds of speech add a small fraction of a cent."
    )
    return run.failed


def main() -> int:
    """Refuse to spend unless asked to, then run the checks."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--spend", action="store_true", help="really call the paid services")
    parser.add_argument("--audio", type=Path, help="a short recording for the speech check")
    arguments = parser.parse_args()
    settings = Settings.from_env()
    if not settings.live_available:
        _say("Live questions are off. Set HARNESS_BUILDER_LIVE_ENABLED=true and ANTHROPIC_API_KEY.")
        return 2
    _say(f"Model: {settings.model}   Service: {settings.model_base_url}")
    if not arguments.spend:
        _say(
            "This makes about thirty-five short calls to the paid services. Add --spend to run it."
        )
        return 2
    audio = None
    content_type = ""
    if arguments.audio is not None:
        content_type = AUDIO_TYPES.get(arguments.audio.suffix.lower(), "")
        if not content_type:
            _say(f"Unsupported recording type. Use one of: {', '.join(sorted(AUDIO_TYPES))}")
            return 2
        audio = arguments.audio.read_bytes()
        if len(audio) > settings.speech_max_bytes:
            _say(f"That recording is over the {settings.speech_max_bytes:,} byte limit.")
            return 2
    failed = asyncio.run(check(settings, audio, content_type))
    _say("All checks passed." if not failed else f"{failed} check(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
