"""Export a harness definition as JSON, a Python script or a Markdown specification.

Every piece of text in a definition can come from an anonymous visitor, and an
exported file may be shared and run by someone else. So nothing from a
definition is ever written into code or comments directly: in the Python
export it appears only inside literals produced by `repr`, and in Markdown it
is escaped or fenced.
"""

import json
import re
from collections.abc import Sequence
from typing import Literal

from .definition import HarnessDefinition
from .hooks import BlockHook, Hook, LogHook, RedactHook
from .permissions import PermissionRule
from .plan import PlanTool
from .skills import Skill, offered_skills, skill_tool
from .sub_agents import delegate_spec
from .tools import RESERVED_TOOLS, ToolSpec

type ExportFormat = Literal["json", "python", "markdown"]

_PLACEHOLDER_DESCRIPTION = "Describe what this tool does, for the model."
_DETECTOR_NAMES = {"email": "email addresses", "secret_key": "known secret key formats"}
_WHITESPACE = re.compile(r"\s+")
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>|~#])")
_BACKTICK_RUN = re.compile(r"`+")


def export_definition(
    definition: HarnessDefinition,
    export_format: ExportFormat,
    *,
    specs: Sequence[ToolSpec] = (),
    skills: Sequence[Skill] = (),
) -> str:
    """Export a definition in the named format."""
    if export_format == "json":
        return to_json(definition)
    if export_format == "python":
        return to_python(definition, specs=specs, skills=skills)
    return to_markdown(definition, specs=specs, skills=skills)


def to_json(definition: HarnessDefinition) -> str:
    """Write the definition as indented JSON that loads back to an equal definition."""
    return json.dumps(definition.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


# --- Python -----------------------------------------------------------------


def _tool_specs(names: Sequence[str], specs: Sequence[ToolSpec]) -> list[ToolSpec]:
    known = {spec.name: spec for spec in specs}
    return [
        known.get(name)
        or ToolSpec(
            name=name,
            description=_PLACEHOLDER_DESCRIPTION,
            input_schema={"type": "object", "properties": {}},
        )
        for name in names
        if name not in RESERVED_TOOLS
    ]


def to_python(
    definition: HarnessDefinition, *, specs: Sequence[ToolSpec] = (), skills: Sequence[Skill] = ()
) -> str:
    """Write a runnable harness with the enabled tool specs, stubs and offered skills."""
    names = list(definition.tools.enabled)
    for agent in definition.sub_agents.offered:
        names.extend(agent.tools)
    tools = _tool_specs(list(dict.fromkeys(names)), specs)
    selected = offered_skills(definition.skills, skills)

    lines = [
        '"""A harness exported from Harness Builder as a script.',
        "",
        "It needs the harness-builder library; its README says how to install it.",
        "Run this file as it is to check the wiring, then put your own code in the",
        'places marked "Your code".',
        '"""',
        "",
        "import asyncio",
        "",
        "from harness_builder import (",
        *[
            f"    {name},"
            for name in _imports(bool(tools), bool(selected), definition.cache.enabled)
        ],
        ")",
        "",
        "# Everything that defines the harness: prompt, tools, permissions, hooks and limits.",
        "DEFINITION = HarnessDefinition.model_validate(",
        f"    {_literal(definition.model_dump(mode='json'), 4)}",
        ")",
        "",
    ]
    if tools:
        lines += [
            "",
            "# Your code: the tools this harness enables. Each function receives the call",
            "# (call.input holds the model's arguments) and returns text for the model.",
            "# Raise harness_builder.ToolError to hand the model an error instead.",
        ]
        for index, spec in enumerate(tools, start=1):
            lines += [
                "",
                "",
                f"def tool_{index}(call: ToolCall) -> str:",
                f"    raise NotImplementedError({'Connect this tool: ' + spec.name!r})",
            ]
        lines += ["", "", "TOOLS = ["]
        for index, spec in enumerate(tools, start=1):
            lines += [
                "    FunctionTool(",
                "        ToolSpec.model_validate(",
                f"            {_literal(spec.model_dump(mode='json'), 12)}",
                "        ),",
                f"        tool_{index},",
                "    ),",
            ]
        lines += ["]", ""]
    if selected:
        lines += ["SKILLS = ["]
        for skill in selected:
            lines += [
                "    Skill.model_validate(",
                f"        {_literal(skill.model_dump(mode='json'), 8)}",
                "    ),",
            ]
        lines += ["]", ""]
    arguments = (", tools=TOOLS" if tools else "") + (", skills=SKILLS" if selected else "")
    if definition.cache.enabled:
        arguments += ", answer_cache=MemoryAnswerCache()"
    lines += [
        "",
        "# Your code: the model. Any object with a `name` and an async",
        "# `complete(request)` method works. This stand-in answers once without",
        "# calling a tool, so the script runs before you connect a real model.",
        "MODEL = ScriptedModel(",
        "    [",
        "        ModelResponse(",
        '            content=[TextBlock(text="Replace the scripted model with your own.")],',
        '            stop_reason="end_turn",',
        "        )",
        "    ]",
        ")",
        "",
        "",
        "# Supply instructions= to Harness to choose where project instruction files are read.",
        "# The caller supplies a retriever to Harness and speech-to-text input via heard.",
        *(
            ["# Supply a relevance-scored embedder to MemoryAnswerCache for semantic matching."]
            if definition.cache.enabled and definition.cache.match == "semantic"
            else []
        ),
        "async def main() -> None:",
        f"    harness = Harness(DEFINITION, model=MODEL{arguments})",
        '    async for event in harness.stream("Hello"):',
        "        print(event.seq, event.type)",
        "",
        "",
        'if __name__ == "__main__":',
        "    asyncio.run(main())",
        "",
    ]
    return "\n".join(lines)


def _imports(has_tools: bool, has_skills: bool, has_cache: bool) -> list[str]:
    names = ["Harness", "HarnessDefinition", "ModelResponse", "ScriptedModel", "TextBlock"]
    if has_cache:
        names.append("MemoryAnswerCache")
    if has_tools:
        names += ["FunctionTool", "ToolCall", "ToolSpec"]
    if has_skills:
        names.append("Skill")
    return sorted(names)


def _literal(value: object, indent: int) -> str:
    """Render JSON-like data as a Python literal, one item per line.

    Every string, keys included, is written with `repr`, which is the only way
    text from a definition reaches the script. The first line carries no
    indentation; the closing bracket sits at `indent`.
    """
    inner, outer = " " * (indent + 4), " " * indent
    if isinstance(value, dict) and value:
        rows = [f"{inner}{key!r}: {_literal(item, indent + 4)}," for key, item in value.items()]
        return "\n".join(["{", *rows, f"{outer}}}"])
    if isinstance(value, list) and value:
        rows = [f"{inner}{_literal(item, indent + 4)}," for item in value]
        return "\n".join(["[", *rows, f"{outer}]"])
    return repr(value)


# --- Markdown ---------------------------------------------------------------


def to_markdown(
    definition: HarnessDefinition, *, specs: Sequence[ToolSpec] = (), skills: Sequence[Skill] = ()
) -> str:
    """Write a readable specification of the harness, ending with its JSON definition."""
    context, tools, permissions, loop = (
        definition.context,
        definition.tools,
        definition.permissions,
        definition.loop,
    )
    compaction, truncation = context.compaction, context.truncation
    budget = "none" if loop.token_budget is None else f"{loop.token_budget:,} tokens"
    rule_count = _count(len(permissions.rules), "rule")
    load_line = (
        f'definition = HarnessDefinition.model_validate_json(Path("{definition.id}.json")'
        ".read_text())"
    )

    selected = offered_skills(definition.skills, skills)
    descriptions = {skill.name: skill.description for skill in selected}
    tool_specs = _tool_specs(definition.tools.enabled, specs)
    if definition.plan.enabled:
        tool_specs.append(PlanTool(definition.plan).spec)
    if definition.sub_agents.offered:
        tool_specs.append(delegate_spec(definition.sub_agents.offered))
    if selected:
        tool_specs.append(skill_tool(selected).spec)
    out = [f"# {_inline(definition.name)}", ""]
    if definition.description.strip():
        out += [_inline(definition.description), ""]
    out += [
        "This is a harness specification exported from Harness Builder. A harness is everything "
        "around the model: what it is told, which tools it may use, what needs permission, "
        "and when the run stops. Read it as documentation, or use the last two sections to "
        "rebuild the harness elsewhere.",
        "",
        "## At a glance",
        "",
        "| Part | Setting |",
        "|---|---|",
        f"| Tools | {len(tool_specs)} enabled |",
        f"| Permissions | {permissions.default} by default, {rule_count} |",
        f"| Hooks | {len(tools.hooks)} |",
        f"| Compaction | {_compaction_summary(definition)} |",
        f"| Result truncation | {_truncation_summary(definition)} |",
        f"| Limits | {_count(loop.max_turns, 'turn')}, token budget: {budget} |",
        "",
        "## How one turn runs",
        "",
        *_turn_steps(definition),
        "",
        "## Context",
        "",
        "### System prompt",
        "",
        *(_fenced(context.system_prompt, "text") if context.system_prompt else ["None."]),
        "",
        "### Compaction",
        "",
        (
            f"On. When the estimated context is over {compaction.trigger_tokens:,} tokens, older "
            f"messages are removed and replaced by a short note. The last "
            f"{_count(compaction.keep_last_messages, 'message')} always stay, and the kept part "
            "always starts at an assistant message so that no tool result loses the call that "
            "produced it. "
            + (
                "The current question is carried into the note."
                if compaction.keep_question
                else "The current question is not carried forward."
            )
            if compaction.enabled
            else "Off. The whole conversation is sent every turn."
        ),
        "",
        "### Tool result truncation",
        "",
        (
            f"On. A tool result longer than {truncation.max_result_chars:,} characters is cut to "
            "that length, with a line saying how much was left out. "
            + (
                "Keep the head and tail, with two thirds of the budget for the start."
                if truncation.keep == "head_and_tail"
                else "Keep the head of the result."
            )
            if truncation.enabled
            else "Off. Tool results are sent in full."
        ),
        "",
        *_retrieval_and_voice(definition),
        *_coding_sections(definition),
        *_sub_agents(definition),
        *_answer_cache(definition),
        "## Model",
        "",
        f"- Adapter: {definition.model.adapter}",
        f"- Output limit: {definition.model.max_output_tokens:,} tokens per call",
        "",
        *(
            ["Prompt caching is enabled for the provider.", ""]
            if definition.model.cache_prompt
            else []
        ),
        "## Tools",
        "",
        *_tool_table(tool_specs),
        *(
            ["Reuse successful read-only results within a run. A successful write clears them.", ""]
            if tools.reuse_results
            else []
        ),
        "- A call to a tool that is not enabled: "
        + (
            "the model gets an error and the run continues"
            if tools.on_unknown_tool == "error_result"
            else "the run stops"
        ),
        "",
        "### Hooks",
        "",
        *_hook_table(tools.hooks),
        "",
        "## Skills",
        "",
        "Skill instructions are loaded on demand with `load_skill`.",
        "",
        *(
            [
                f"- {_code(name)}: {_inline(descriptions.get(name, 'Description unavailable.'))}"
                for name in definition.skills.enabled
            ]
            or ["No skills enabled."]
        ),
        "",
        "## Permissions",
        "",
        f"Default: **{permissions.default}**. When several rules match a call, the strictest "
        "wins: deny, then ask, then allow. A pattern uses `*` for any run of characters and "
        "`?` for one character.",
        "",
        *_rule_table(permissions.rules),
        "",
        "## Loop limits",
        "",
        f"- Maximum turns: {loop.max_turns}",
        f"- Token budget: {budget}",
        "",
        "## Rebuild it with Harness Builder",
        "",
        f"Save the JSON at the end of this file as `{definition.id}.json`, then:",
        "",
        "```python",
        "from pathlib import Path",
        "",
        "from harness_builder import Harness, HarnessDefinition",
        "",
        load_line,
        "harness = Harness(definition, model=your_model, tools=your_tools"
        + (", instructions=your_workspace" if context.instruction_files else "")
        + (", skills=your_skills" if selected else "")
        + (", answer_cache=your_cache" if definition.cache.enabled else "")
        + ")",
        "```",
        "",
        "## Rebuild it on another platform",
        "",
        "Each line is one behaviour to implement and test:",
        "",
        *_checklist(definition),
        "",
        "## Definition",
        "",
        *_fenced(to_json(definition).rstrip("\n"), "json"),
        "",
    ]
    return "\n".join(out)


def _sub_agents(definition: HarnessDefinition) -> list[str]:
    config = definition.sub_agents
    if not config.offered:
        return []
    rows = [
        "## Sub-agents",
        "",
        "| Name | When to use it | Tools | Turn limit |",
        "|---|---|---|---|",
    ]
    for agent in config.offered:
        tools = ", ".join(_code(name) for name in agent.tools) or "None"
        rows.append(
            f"| {_code(agent.name)} | {_inline(agent.description)} | {tools} | {agent.max_turns} |"
        )
    for agent in config.offered:
        rows.extend(
            [
                "",
                f"### Instructions for {_code(agent.name)}",
                "",
                *_fenced(agent.system_prompt, "text"),
            ]
        )
    return [
        *rows,
        "",
        "Each sub-agent starts in its own context with only the task text. "
        "Only its final message returns to the caller. The caller's permission rules, "
        "hooks and result truncation apply inside it, and a permission question it raises "
        "still goes to the person. A sub-agent cannot start another sub-agent.",
        f"At most {_count(config.max_runs, 'sub-agent run')} may start per question. "
        "Their tokens count against the caller's budget.",
        "",
    ]


def _coding_sections(definition: HarnessDefinition) -> list[str]:
    out = []
    paths = definition.context.instruction_files
    if paths:
        out += [
            "## Project instructions",
            "",
            f"Read {_join([_code(path) for path in paths])} in order at the start of the run. "
            "Keep the first 8,000 characters of each file in the system prompt.",
            "",
        ]
    plan = definition.plan
    if plan.enabled:
        out += [
            "## Plan",
            "",
            f"The model uses `update_plan` to replace a list of up to "
            f"{plan.max_steps} steps. One step may be in progress at a time.",
        ]
        out.append(
            "Each update restates the whole plan, and a compaction carries it in its note, "
            "so unfinished work stays in front of the model without changing earlier messages."
        )
        out.append("")
    finish = definition.finish
    if finish.enabled:
        out += ["## Finish checks", ""]
        if finish.require_plan_done:
            out.append("Every step in the plan must be complete.")
        if finish.require_tools:
            names = _join([_code(name) for name in finish.require_tools])
            out.append(
                f"After a change, require a successful call to {names}. "
                "A call that failed has not passed, whether or not anything changed."
            )
        out += [_send_backs(finish.max_send_backs), ""]
    return out


def _answer_cache(definition: HarnessDefinition) -> list[str]:
    cache = definition.cache
    if not cache.enabled:
        return []
    return [
        "## Answer cache",
        "",
        "Look up the first question before retrieval. Always try a normalized exact match first.",
        (
            "Then search by meaning when a suitable embedder is available."
            if cache.match == "semantic"
            else "Only exact matches are accepted."
        ),
        f"The semantic similarity floor is {cache.min_similarity:g}.",
        (
            "Numbers and negations must agree for a semantic match."
            if cache.guard_details
            else "The numbers and negations guard is off."
        ),
        f"Keep answers for {cache.ttl_seconds} seconds, scoped to this definition and model.",
        "Skip follow-ups, unfinished runs, failed citation checks, questions over 2,000 characters "
        "and answers over 20,000 characters.",
        (
            "Tool-assisted answers may be stored."
            if cache.store_tool_answers
            else "Skip answers from runs that finished a tool call."
        ),
        "",
    ]


def _retrieval_and_voice(definition: HarnessDefinition) -> list[str]:
    lines = []
    search = definition.retrieval
    if search.enabled:
        lines.extend(
            [
                "## Retrieval",
                "",
                f"Search the supplied knowledge base once using {search.mode} search.",
            ]
        )
        if search.rewrite:
            lines.append("Also search a keywords-only version of the question.")
        lines.append(f"Take up to {search.top_k} candidates per search and combine their ranks.")
        if search.rerank:
            lines.append("Re-rank candidates by their coverage of the question.")
        lines.append(
            f"Keep up to {search.keep} numbered passages scoring at least {search.min_score:g}."
        )
        if search.require_citations:
            lines.append(
                "Answers with sources must cite at least one passage and use only valid numbers."
            )
            lines.append(
                "Request one rewrite, then flag an answer that still fails."
                if search.on_ungrounded == "retry"
                else "Flag an answer that fails the citation check."
            )
        else:
            lines.append("Accept answers without checking their citations.")
        lines.append("")
    voice = definition.voice
    if voice.enabled:
        lines.extend(
            [
                "## Voice",
                "",
                f"Ask the caller to repeat speech with confidence below {voice.min_confidence:g}.",
                f"Limit the spoken answer to {voice.max_spoken_chars} characters.",
            ]
        )
        if voice.filler:
            lines.append("Speak this filler before the first known tool call in each turn.")
            lines.extend(["", *_fenced(voice.filler, "text")])
        else:
            lines.append("Tool calls use no spoken filler.")
        lines.append("")
    return lines


def _join(parts: Sequence[str]) -> str:
    """Join a list the way a sentence does: a, b and c."""
    if len(parts) <= 1:
        return "".join(parts)
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}" if number == 1 else f"{number:,} {noun}s"


def _inline(text: str) -> str:
    """Make text safe for a line of running Markdown: one line, special characters escaped."""
    return _MARKDOWN_SPECIAL.sub(r"\\\1", _WHITESPACE.sub(" ", text).strip())


def _code(text: str) -> str:
    """Wrap text in an inline code span that survives backticks and table pipes."""
    flat = _WHITESPACE.sub(" ", text).replace("|", "\\|")
    longest = max((len(run) for run in _BACKTICK_RUN.findall(flat)), default=0)
    fence = "`" * (longest + 1)
    padded = f" {flat} " if flat.startswith("`") or flat.endswith("`") or not flat.strip() else flat
    return f"{fence}{padded}{fence}"


def _fenced(text: str, language: str) -> list[str]:
    """Fence a block with more backticks than any run inside it."""
    longest = max((len(run) for run in _BACKTICK_RUN.findall(text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{fence}{language}", *text.splitlines(), fence]


def _compaction_summary(definition: HarnessDefinition) -> str:
    compaction = definition.context.compaction
    return f"on, above {compaction.trigger_tokens:,} tokens" if compaction.enabled else "off"


def _truncation_summary(definition: HarnessDefinition) -> str:
    truncation = definition.context.truncation
    return f"on, at {truncation.max_result_chars:,} characters" if truncation.enabled else "off"


def _turn_steps(definition: HarnessDefinition) -> list[str]:
    tools = definition.tools
    steps = []
    if definition.context.compaction.enabled:
        steps.append("Compact the conversation, if it is over the limit.")
    steps += [
        "Build the context: the system prompt, the enabled tools and the conversation.",
        "Call the model.",
    ]
    per_call = [
        "Route it: a tool that is not enabled is not run.",
        "Permission gate: apply the rules, then the default.",
    ]
    if any(isinstance(hook, LogHook | BlockHook) for hook in tools.hooks):
        per_call.append("Before hooks, in order. A block hook that matches stops the call.")
    per_call.append("Run the tool.")
    if any(
        isinstance(hook, RedactHook) or (isinstance(hook, LogHook) and hook.when == "after_tool")
        for hook in tools.hooks
    ):
        per_call.append("After hooks, in order.")
    if definition.context.truncation.enabled:
        per_call.append("Truncate the result, if it is too long.")
    numbered = [f"{index}. {step}" for index, step in enumerate(steps, start=1)]
    number = len(steps) + 1
    numbered.append(f"{number}. For each tool the model asked for, one at a time:")
    numbered += [f"   - {step}" for step in per_call]
    if definition.retrieval.enabled and definition.retrieval.require_citations:
        number += 1
        numbered.append(
            f"{number}. When the model answers from supplied sources, check its citations. "
            "A requested rewrite starts another turn if the limits allow it."
        )
    if definition.finish.enabled:
        number += 1
        numbered.append(f"{number}. Check the finish requirements before accepting the answer.")
    numbered.append(
        f"{number + 1}. Check the limits: stop when the answer stands or a limit is "
        "reached, otherwise start the next turn."
    )
    return numbered


def _tool_table(specs: Sequence[ToolSpec]) -> list[str]:
    if not specs:
        return ["- Enabled: none"]
    rows = ["| Name | Kind | Source | Description |", "|---|---|---|---|"]
    for spec in specs:
        source = _inline(spec.source) if spec.source else "—"
        rows.append(
            f"| {_code(spec.name)} | {spec.kind} | {source} | {_inline(spec.description)} |"
        )
    return [*rows, ""]


def _hook_table(hooks: Sequence[Hook]) -> list[str]:
    if not hooks:
        return ["None."]
    rows = ["| # | Type | When | Tool | What it does |", "|---|---|---|---|---|"]
    for index, hook in enumerate(hooks):
        if isinstance(hook, LogHook):
            when = "before the tool" if hook.when == "before_tool" else "after the tool"
            detail = f"Logs: {_inline(hook.message)}" if hook.message.strip() else "Logs the call"
        elif isinstance(hook, BlockHook):
            when = "before the tool"
            target = f"field {_code(hook.field)}" if hook.field else "the whole input"
            detail = (
                f"Blocks the call when {target} matches {_code(hook.pattern)}. "
                f"Message: {_inline(hook.message)}"
            )
        else:
            when = "after the tool"
            parts = [_DETECTOR_NAMES[kind] for kind in hook.detect]
            if hook.terms:
                parts.insert(0, f"the words {', '.join(_code(term) for term in hook.terms)}")
            detail = f"Replaces {_join(parts)} with {_code(hook.replacement)}"
        tool = "every tool" if hook.tool == "*" else _code(hook.tool)
        rows.append(f"| {index} | {hook.type} | {when} | {tool} | {detail} |")
    return rows


def _rule_table(rules: Sequence[PermissionRule]) -> list[str]:
    if not rules:
        return ["No rules: the default applies to every call."]
    rows = ["| # | Tool | Field | Pattern | Decision |", "|---|---|---|---|---|"]
    for index, rule in enumerate(rules):
        tool = "every tool" if rule.tool == "*" else _code(rule.tool)
        field = _code(rule.field) if rule.field else "whole input"
        pattern = _code(rule.pattern) if rule.pattern is not None else "any"
        rows.append(f"| {index} | {tool} | {field} | {pattern} | {rule.decision} |")
    return rows


def _send_backs(limit: int) -> str:
    if limit == 0:
        return "An answer that fails a check is shown with a warning; it is never sent back."
    times = "once" if limit == 1 else f"up to {limit} times"
    return (
        f"Send an answer that fails a check back to the model {times}, with the reason. "
        "After that, show it with a warning."
    )


def _before_the_loop(definition: HarnessDefinition) -> list[str]:
    """What happens once, before the first model call, in the order it happens."""
    voice, cache, retrieval = definition.voice, definition.cache, definition.retrieval
    items = []
    if voice.enabled:
        items.append(
            f"Do not send speech heard with a confidence under {voice.min_confidence:g} to the "
            "model; ask the caller to repeat it."
        )
    if cache.enabled:
        match = "the same question, ignoring case and punctuation"
        if cache.match == "semantic":
            match += f", or one at least {cache.min_similarity:g} alike by meaning"
            if cache.guard_details:
                match += " with the same numbers and negations"
        items.append(
            f"Look the question up in the answer cache ({match}). On a hit, answer without "
            "calling the model. Never look up a follow-up question."
        )
    if retrieval.enabled:
        items.append(
            f"Search the knowledge source and add the best {_count(retrieval.keep, 'passage')} "
            "to the question as numbered sources."
        )
    return items


def _after_the_answer(definition: HarnessDefinition) -> list[str]:
    """What is checked or done once the model stops asking for tools."""
    voice, cache, retrieval, finish = (
        definition.voice,
        definition.cache,
        definition.retrieval,
        definition.finish,
    )
    items = []
    if retrieval.enabled and retrieval.require_citations:
        action = "send it back once" if retrieval.on_ungrounded == "retry" else "flag it"
        items.append(f"Check that the answer cites a source it was given; if not, {action}.")
    if finish.enabled:
        checks = []
        if finish.require_plan_done:
            checks.append("the plan is complete")
        if finish.require_tools:
            names = _join([_code(name) for name in finish.require_tools])
            checks.append(f"{names} passed since the last change")
        items.append(f"When the model stops, check that {_join(checks)}.")
        items.append(_send_backs(finish.max_send_backs))
    if cache.enabled:
        items.append(
            "Store the answer only for the first question of a conversation, and only when "
            "the run completed and every check passed."
        )
    if voice.enabled:
        items.append(
            "Say a short filler while tools run, and shorten the answer to "
            f"{voice.max_spoken_chars:,} characters of plain speech."
        )
    return items


def _checklist(definition: HarnessDefinition) -> list[str]:
    context, tools, permissions, loop = (
        definition.context,
        definition.tools,
        definition.permissions,
        definition.loop,
    )
    items = _before_the_loop(definition)
    if context.system_prompt:
        items.append("Send the system prompt above with every model request.")
    if context.instruction_files:
        names = _join([_code(name) for name in context.instruction_files])
        items.append(
            f"Load {names} into the system prompt once, before the first turn. Serve only "
            "files meant to be instructions: this read skips the permission rules."
        )
    if definition.model.cache_prompt:
        items.append(
            "Mark the prompt for the provider's cache, and never change anything before the "
            "newest message between calls."
        )
    items.append(
        "Offer the model only the enabled tools."
        if tools.enabled
        or definition.skills.enabled
        or definition.plan.enabled
        or definition.sub_agents.offered
        else "Offer the model no tools."
    )
    items.append(
        "When the model calls a tool that is not enabled, return an error result to it."
        if tools.on_unknown_tool == "error_result"
        else "When the model calls a tool that is not enabled, stop the run."
    )
    if permissions.rules:
        items.append(
            "Before running a tool, check the permission rules; the strictest match wins, "
            f"and with no match the answer is {permissions.default}."
        )
    else:
        items.append(f"Before running a tool, apply the default permission: {permissions.default}.")
    if permissions.default == "ask" or any(rule.decision == "ask" for rule in permissions.rules):
        items.append(
            "For an ask decision, pause and ask a person; without an answer, treat it as deny."
        )
    items.append("A denied call is not run; the model receives an error result instead.")
    if any(isinstance(hook, BlockHook) for hook in tools.hooks):
        items.append("Before a permitted tool runs, apply the block hooks from the table.")
    if any(isinstance(hook, RedactHook) for hook in tools.hooks):
        items.append("Redact tool results as the table says before the model sees them.")
    if tools.reuse_results:
        items.append(
            "Reuse the result of a read-only tool called again with the same arguments. "
            "Forget them all when a tool that changes something succeeds."
        )
    if definition.sub_agents.offered:
        items.append(
            "Implement `delegate` with the isolated contexts, tool lists and limits above."
        )
    if definition.plan.enabled:
        items.append(
            f"Give the model one tool that replaces a plan of up to {definition.plan.max_steps} "
            "steps. Return the whole plan in the tool's result, and carry it through compaction."
        )
    if context.truncation.enabled:
        kept = (
            "keeping the start and the end"
            if context.truncation.keep == "head_and_tail"
            else "keeping the start"
        )
        items.append(
            f"Cut tool results longer than {context.truncation.max_result_chars:,} characters, "
            f"{kept}, and say how much was left out."
        )
    if context.compaction.enabled:
        items.append(
            f"When the context is over {context.compaction.trigger_tokens:,} tokens, drop older "
            "messages, never separating a tool result from its call."
        )
    items.append("Run tool calls one at a time, in the order the model asked for them.")
    items.append("Return all tool results from one model turn together, in the same order.")
    items += _after_the_answer(definition)
    items.append(f"Stop after {_count(loop.max_turns, 'turn')} at most.")
    if loop.token_budget is not None:
        items.append(f"Stop once the run has used {loop.token_budget:,} tokens.")
    return [f"- [ ] {item}" for item in items]
