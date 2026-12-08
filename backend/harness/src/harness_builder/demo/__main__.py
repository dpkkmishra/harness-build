"""List and run the bundled scenarios from the command line."""

import argparse
import asyncio
import sys
from collections.abc import Sequence

from ..events import (
    AnswerChecked,
    CacheChecked,
    CacheStored,
    ContextBuilt,
    ContextCompacted,
    ContextRetrieved,
    Event,
    FinishChecked,
    HookRan,
    InstructionsLoaded,
    LoopChecked,
    ModelCalled,
    ModelFailed,
    NodeStarted,
    PermissionDecided,
    PlanUpdated,
    RunFinished,
    RunStarted,
    SpeechHeard,
    SpeechSpoken,
    SubAgentEvent,
    SubAgentFinished,
    SubAgentStarted,
    ToolFinished,
    ToolResultTruncated,
    ToolRouted,
)
from .presets import PRESETS
from .scenarios import SCENARIOS, run_scenario
from .tools import demo_skills


def _detail(event: Event) -> str:
    match event:
        case SubAgentStarted():
            return f"{event.agent} receives task: {event.task}"
        case SubAgentEvent():
            return f"{event.agent} #{event.event.seq} {event.event.type} {_detail(event.event)}"
        case SubAgentFinished():
            return (
                f"{event.agent} {event.status} after {event.turns} turns, "
                f"peak context {event.peak_context_tokens} tokens, "
                f"report {event.answer_chars} characters"
            )
        case RunStarted():
            return event.harness_name
        case InstructionsLoaded():
            return ", ".join(
                f"{f.path} ({'missing' if not f.found else str(f.characters) + ' characters'}"
                f"{', truncated' if f.truncated else ''})"
                for f in event.files
            )
        case PlanUpdated():
            return ", ".join(f"{s.step} ({s.status})" for s in event.steps) or "empty plan"
        case FinishChecked():
            return f"{event.action.replace('_', ' ')} {event.feedback()}".rstrip()
        case NodeStarted():
            return event.node
        case CacheChecked():
            if event.skipped:
                return "skipped follow-up"
            outcome = f"{event.kind} hit" if event.hit else "miss"
            if event.rejected:
                outcome += f" ({event.rejected.replace('_', ' ')})"
            if event.similarity is not None:
                outcome += f", similarity {event.similarity:.3f}"
            if event.matched_question is not None:
                outcome += f" — {event.matched_question}"
            return outcome
        case CacheStored():
            return event.reason.replace("_", " ")
        case ToolFinished():
            return f"{event.tool_name} (reused)" if event.reused else event.tool_name
        case ContextRetrieved():
            return (
                f"{event.mode_used} search kept {len(event.passages)} of {event.candidates}: "
                + ", ".join(p.source for p in event.passages)
            )
        case AnswerChecked():
            return f"{event.action} (citations {event.citations}, unknown {event.unknown})"
        case SpeechHeard():
            return f"{event.source} confidence {event.confidence:.2f}: {event.transcript}"
        case SpeechSpoken():
            return f"{event.kind}: {event.text}"
        case ContextBuilt():
            return f"{event.tokens.total} tokens"
        case ContextCompacted():
            return f"{event.removed_messages} messages removed"
        case ModelCalled():
            prefix = event.prefix
            detail = f"{prefix.reused_tokens}/{prefix.total_tokens} estimated prefix tokens shared"
            if prefix.broken_by:
                detail += f", prefix changed at {prefix.broken_by}"
            return f"{event.response.stop_reason}, {detail}"
        case ModelFailed():
            return event.error
        case ToolRouted():
            return f"{event.tool_name} ({'known' if event.known else 'unknown'})"
        case PermissionDecided():
            return f"{event.tool_name} {event.decision} ({event.source})"
        case HookRan():
            return f"{event.tool_name} {event.outcome} {event.message}".rstrip()
        case ToolResultTruncated():
            return f"{event.tool_name} kept {event.kept_chars} of {event.original_chars} characters"
        case LoopChecked():
            return event.decision
        case RunFinished():
            return f"{event.status} (cached)" if event.cached else event.status
        case _:
            return event.tool_name


def main(argv: Sequence[str] | None = None) -> int:
    """List the examples or write the events and final answer from one run."""
    parser = argparse.ArgumentParser(prog="python -m harness_builder.demo")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List the presets, scenarios and skills.")
    run = commands.add_parser("run", help="Run one scripted scenario.")
    run.add_argument("scenario_id")
    run.add_argument("--preset", metavar="PRESET_ID")
    run.add_argument("--deny", action="store_true", help="Refuse every permission request.")
    args = parser.parse_args(argv)
    if args.command == "list":
        for preset in PRESETS:
            sys.stdout.write(f"{preset.id}  {preset.name}  {preset.description}\n")
            for scenario in SCENARIOS:
                if scenario.preset_id == preset.id:
                    sys.stdout.write(f"  {scenario.id}  {scenario.title}\n")
        sys.stdout.write("Skills\n")
        for skill in demo_skills():
            sys.stdout.write(f"  {skill.name}  {skill.description}\n")
        return 0

    try:
        result = asyncio.run(
            run_scenario(args.scenario_id, preset_id=args.preset, approve=not args.deny)
        )
    except KeyError as exc:
        sys.stderr.write(f"Unknown id: {exc.args[0]}\n")
        return 2
    for event in result.events:
        indent = "    " if isinstance(event, SubAgentEvent) else ""
        sys.stdout.write(f"{indent}{event.seq} {event.type} {_detail(event)}\n")
    sys.stdout.write(f"Status: {result.status}\nAnswer: {result.answer}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
