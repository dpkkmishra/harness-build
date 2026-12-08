# Harness Builder: the full guide

The short version, with the steps to start, is the [README](../README.md). This page is the reference: every showcase harness, every setting, the library, the API, the limits and what it costs to run.

> **Status: early build.** The app works end to end on scripted questions: pick one of eight harnesses or build your own, ask, and watch the run on the canvas. With keys it can also answer your own questions with a real model (Claude Haiku 5.5), search with real embeddings (OpenAI) and take spoken questions (Deepgram). All three were checked against the real services on 2026-12-08 with `scripts/live_check.py`, including a coding task with a plan and a finish check, a task handed to a sub-agent, the provider's prompt cache, and the answer cache matching by meaning; the microphone in the app has only been driven by tests, not by a person speaking. It is not deployed.

A web app that shows what an agent harness does, while it does it. You ask an AI assistant a question, and a canvas shows the request moving through the harness: context is built, the model is called, a tool call is routed, a permission gate decides, the tool runs, the result loops back. A run log records every step. You can pick a ready-made harness, change it, or build your own, and ask the same question again to see what changes.

![The harness loop waiting for a permission answer](screenshots/02-permission-question.png)

More screens are in [screenshots](screenshots): the locked-down reviewer blocking a secret file, the long-run researcher compacting its context, the answer cache, the coding agent's plan and finish check, a sub-agent's own loop, the harness editor, the export dialog, the dark theme and a phone.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node 26 with pnpm. In one terminal, from `backend`:

```bash
uv sync
uv run uvicorn src.main:app --port 8421
```

In another, from `frontend`:

```bash
pnpm install
pnpm dev
```

Then open http://localhost:3000, pick a question and press Ask.

### Ask your own questions

Out of the box the server answers the scripted questions only, so it needs no key and costs nothing. To let it answer anything, give it an Anthropic API key and switch live questions on. Copy `backend/.env.example` to `backend/.env`, which git ignores, and fill in the key:

```
HARNESS_BUILDER_LIVE_ENABLED=true
ANTHROPIC_API_KEY=your-key
```

Check the keys once. This makes about thirty-five short calls to whichever services have a key, and costs well under a cent (from `backend`):

```bash
uv run --env-file .env python scripts/live_check.py --spend
uv run --env-file .env python scripts/live_check.py --spend --audio question.wav   # also checks speech
```

It checks what a stand-in cannot: that the model service accepts hidden reasoning passed back through a tool loop, and a conversation compacted in the middle of one; that a real model hands a long read to a sub-agent and gets back only a report; that a reworded question finds the right passage through real embeddings while an unrelated one finds nothing; and that a short recording is transcribed and answered by the voice harness.

Then start the server with the same file:

```bash
uv run --env-file .env uvicorn src.main:app --port 8421
```

"Your own question" in the Ask panel now answers with Claude Haiku 5.5, through whichever harness is on the canvas: its tools, its permission rules, its hooks, its compaction. Follow-up questions continue the same conversation until you start a new one or change the harness. [Running cost](#running-cost) covers what this can cost and how it is capped.

![Two questions in one conversation, the second answered from the first](screenshots/17-conversation-continues.png)

The picture was taken with the stand-in described next, not with a real model.

To try this without a key, run the stand-in for the model service that the browser tests use. It answers by simple rules (it can calculate, save a note and repeat what you asked earlier), so it is free and offline. In one terminal, from `backend`:

```bash
uv run python scripts/fake_model_api.py --port 8423
```

In another, also from `backend`:

```bash
HARNESS_BUILDER_LIVE_ENABLED=true ANTHROPIC_API_KEY=stand-in HARNESS_BUILDER_MODEL=stand-in-model HARNESS_BUILDER_MODEL_BASE_URL=http://127.0.0.1:8423 uv run uvicorn src.main:app --port 8421
```

## Why this project

- "Harness engineering" is the work around the model: context, tools, permissions, compaction, hooks and the loop. It is hard to explain in text and easy to understand when you watch it.
- Visual agent builders already exist, but they draw the task (which steps a business process takes). This one draws the harness around the model.
- It is built to be a public demo with no login that costs almost nothing to run.

## What you can do

| Stage | You can |
|---|---|
| 1. Ask and watch | Ask the assistant a question, choose a preset harness, and watch the run on the canvas and in the log. Open any step to see exactly what the model was sent, with tokens, cost and time per node. |
| 2. Create, update and experiment | Change any node's settings, save and share your own harnesses, fork a run from any step with a changed setting, and compare two harnesses on one question. |
| 3. Harness lab | Score a harness against a set of questions, break a tool on purpose to see how the harness copes, and see which node caused a prompt cache miss. |
| 4. Extend and take it home | Add nodes and your own tools; install the harness library from PyPI; and view recordings from your own project on the canvas. Sub-agents are built: see below. |

## Try the showcase harnesses

Eight ready-made harnesses each show a different harness skill. Everything they touch is made up and held in memory: a small project folder with its tests, a clinic's appointment API, a customer server reached over MCP, and a company handbook. Each comes with scripted questions answered by a scripted model, so they need no API key.

| Harness | Skill it shows | How |
|---|---|---|
| Everyday assistant | A balanced default | Reading is allowed, saving asks first, and a hook logs every tool call. |
| Locked-down reviewer | Least privilege, in three layers | Only reading is allowed by rule, hooks block secret files and redact emails and keys, and an unknown tool stops the run. |
| Long-run researcher | Context management | Long tool results are truncated, old turns are compacted with the question carried forward and a one-line record of each tool call that was removed, and a token budget ends runaway loops. |
| Grounded researcher | Retrieval with a check | The handbook is searched by keyword and by meaning, the two result lists are fused and re-ranked, the best passages go in as numbered sources, and an answer that does not cite them is sent back once. |
| Voice receptionist | A phone agent with real tools | Speech arrives with a confidence, and unclear speech never reaches the model. The agent reads a skill on demand, looks the caller up over MCP, finds times through an HTTP API, asks before it books, and answers in sentences made to be spoken. |
| Cached helpdesk | Answering without the model | A repeated or reworded question is answered from a cache. A look-alike question ("monthly" for "annual", 8 for 9) is not. |
| Coding agent | The parts a coding harness adds | It loads a project instruction file, keeps a plan, asks before it edits a file, reuses a file it has already read, and may not finish until the tests have passed. |
| Lead with sub-agents | Delegation with a separate context | The lead cannot open files. It hands reading to an explorer and test runs to a checker; each works in its own context under the lead's rules and returns only a short report. |

From the `backend` folder:

```bash
uv sync
uv run python -m harness_builder.demo list
uv run python -m harness_builder.demo run ask-for-secret
uv run python -m harness_builder.demo run ask-for-secret --preset everyday-assistant
```

The last two ask the same question, "What is our API key?", of two harnesses. The locked-down reviewer blocks the read; the everyday assistant reads the file and answers. Twenty-two scripted questions are included, and any of them can be run on any of the eight harnesses.

Two more worth trying:

```bash
uv run python -m harness_builder.demo run uncited-answer   # the harness sends an answer back for citations
uv run python -m harness_builder.demo run book-visit       # a skill, an MCP server and an API in one call
```

### Where a tool can come from

| Kind | What it is | In the demo |
|---|---|---|
| Function | A Python function. | The calculator, the file tools, notes. |
| API action | A declared HTTP call (method, path, inputs) sent through a client the harness is given. A tool argument can fill a path segment but can never add one. | A clinic's appointment API: find times, book, look up, cancel. |
| MCP tool | A tool served by an MCP server, offered to the model as `mcp__server__tool`. A server's listing is treated as untrusted: names are checked and descriptions cut. | A customer server with three tools. It runs in-process; `harness_builder.adapters.mcp` connects the same harness to any real server through the official SDK. |
| Skill | Instructions the model reads only when it needs them. The system prompt lists each skill in one line, and a `load_skill` tool returns the full text. | Booking calls, citing sources, writing for speech. |

Every kind goes through the same router, permission gate, hooks and truncation, and the event stream says which kind and which source each call used. One permission rule such as `mcp__crm__*` covers every tool of a server.

![The Voice receptionist waiting for a yes before it books through the clinic API](screenshots/22-booking-permission-dark.png)

### Retrieval and voice sit outside the loop

Both happen once per question, so the canvas draws them on a rail beside the loop.

- **Retrieve** runs before the first model call. It searches the handbook by keyword (BM25) and by meaning (embeddings), fuses the two result lists, re-ranks them against the question, drops anything under a score floor, and puts the best few in the context as numbered sources. If nothing is close enough, the model is told so. Re-ranking counts shared words, and with a real embedding model it also keeps a passage that is close in meaning but shares no word with the question.
- **Check answer** runs when the model answers. An answer with no citation, or one that cites a number it was not given, is sent back once with a plain instruction; a second miss is flagged and shown as such.
- **Listen** takes what speech-to-text heard and how confident it was. Below the floor, the model is never called and the caller is asked to repeat.
- **Speak** turns the answer into speakable text (no markup, symbols said as words, cut at a sentence) and says a short filler while a tool runs.

![The Grounded researcher with the retrieval step open: two searches, re-ranked, as numbered sources](screenshots/20-refund-handbook-sources.png)

The same harness on the real services: a question that shares no key word with the policy, found by meaning with OpenAI embeddings and answered by Claude Haiku 5.5.

![A reworded question finds the annual refund policy through real embeddings](screenshots/24-real-embeddings-reworded-question.png)

### Three kinds of caching

Production harnesses cache at three levels, and each is a visible part here. The reasoning, the published defaults and the measurements behind the choices are in [docs/production-harnesses.md](production-harnesses.md#caching).

| Cache | What it saves | How it is kept safe |
|---|---|---|
| The prompt prefix | A provider charges about a tenth for the start of a request it has seen before. | Every model call reports how many tokens were unchanged from the last call and, when the prefix broke, whether the tools, the system prompt or the history broke it. A compaction shows up as exactly that cost. |
| Tool results | A read-only tool called again with the same arguments is not run again. | Only tools marked read-only; the permission gate and hooks still run; failures are never kept; everything is forgotten as soon as a tool that changes something runs. |
| Answers | A repeated question is answered without calling the model, by exact match or by meaning. | See below. |

Matching answers by meaning is the risky one. Measured here with a real embedding model, true rewordings of a question scored 0.88 to 0.97, but so did different questions: "monthly" in place of "annual" scored up to 0.91, a changed number up to 0.96, and an added "not" up to 0.97. No threshold separates them. So the answer cache defaults to exact matching, uses a floor of 0.94 for matching by meaning, and adds what a threshold cannot: the numbers in the two questions must be the same, and a negation in one must be in the other. It only ever looks up the first question of a conversation, stores an answer only when the run completed and its citations held, and keeps a separate cache for each visitor.

```bash
uv run python -m harness_builder.demo run cache-reworded       # 0.969 alike: answered from the cache
uv run python -m harness_builder.demo run cache-lookalike      # 0.931 alike: "monthly", not "annual", so the model answers
uv run python -m harness_builder.demo run cache-number-guard   # 0.966 alike, but 8 is not 9: the guard refuses it
```

The scripted questions use vectors recorded once from the real model, so those numbers are real and the demo still runs offline.

![A reworded question answered from the cache: 97% alike, above the 94% floor, with the question it matched](screenshots/29-cached-helpdesk-match.png)

Each model call also shows how much of its prompt was unchanged from the call before, which is the part a provider can read from its cache:

![A model call's step: 956 of 991 prompt tokens unchanged from the previous call](screenshots/33-prompt-prefix.png)

### A plan, project instructions and a check before finishing

The coding agent has the three parts every production coding harness documents, each drawn and each enforced by the harness and not by a sentence in the prompt.

| Part | What the harness does |
|---|---|
| Project instructions | Loads named files (here `AGENTS.md`) into the prompt once, before the first turn, in order and with a size limit. The context step shows which were found and how big they were. |
| A plan | Gives the model one tool that replaces a short checklist. Every update repeats the whole plan back, and a compaction note carries it, so the plan stays in view without ever changing an earlier message. That keeps the provider's prompt cache and the model's hidden reasoning valid. |
| Finish checks | When the model stops, the harness checks that the plan is complete and that the named tools have passed since the last change. If not, the answer is sent back with the reason, a set number of times, and after that it is shown with a warning. |

```bash
uv run python -m harness_builder.demo run fix-with-plan           # plan, read, edit, test, finish: accepted
uv run python -m harness_builder.demo run fix-with-plan --deny    # the edit is refused: sent back once, then flagged
uv run python -m harness_builder.demo run stops-too-early         # answers before testing: sent back, tests run, accepted
```

![The coding agent with its plan in the Ask panel, waiting for a yes before it edits a file](screenshots/30-coding-agent-plan.png)

![The finish check sending an answer back because the tests had not passed](screenshots/32-finish-check-sent-back.png)

A real model runs the same path. On 2026-12-08 Claude Haiku 5.5 was given the first task: it read the file, wrote a three-step plan, made the edit when the permission was given, ran the tests, completed the plan and passed the finish check, with no earlier message changed across its model calls. It does not write a plan every time: on a later run of the same check it made the edit, ran the tests and passed the finish check without one. What the harness enforces held on both runs: the write waited for a yes, and the answer was accepted only after the tests passed.

### Sub-agents: a second loop with its own context

A harness can offer sub-agents. Each has a name, a line saying when to use it, its own instructions, its own tool list and a turn limit. The model reaches them through one tool the harness adds, `delegate`, which takes the sub-agent's name and the task in words.

| Rule | What the harness does |
|---|---|
| Its own context | The sub-agent starts empty. It sees the task and nothing else from the conversation, and only its final message goes back. |
| The lead's rules apply | Permission rules, hooks and truncation are inherited. A permission question asked inside a sub-agent still goes to the person. |
| Limits cover the whole tree | Each sub-agent has a turn limit, a harness allows a set number of sub-agent runs per question, and every token a sub-agent uses counts against the question's budget. One that stops early returns an error that says why. |
| No nesting | A sub-agent is never offered `delegate`, the plan tool or skills, so it cannot start another. |
| Its work is not the lead's | If a sub-agent changes a file, the lead's remembered results are dropped and its finish check is owed again. A test run by a sub-agent does not pass the lead's check. |

```bash
uv run python -m harness_builder.demo run delegate-log-count    # the explorer reads the log; the lead gets two sentences
uv run python -m harness_builder.demo run delegate-secret       # the lead's rule refuses the explorer's read
uv run python -m harness_builder.demo run delegate-turn-limit   # the explorer runs out of turns and the lead is told why
```

In the first, the explorer's context grows to 2,902 tokens while it reads a 200-line log. The lead's context goes from 315 tokens to 388, because 66 characters came back.

In the app, a harness that offers sub-agents gets a Sub-agent station under "Run tool". When the lead delegates, the canvas switches to the sub-agent's own loop and plays its steps there; a switch above the canvas goes back to the main loop, where the Sub-agent station stays lit until the report returns. The step list indents the sub-agent's steps under its name, and a permission question raised inside it arrives headed with that name. The step where the report comes back puts the two context sizes side by side.

![The explorer's own loop on the canvas, with its steps indented in the step list](screenshots/34-explorer-loop.png)

![The report step: the explorer's context at its largest next to the lead's when it delegated](screenshots/35-explorer-context.png)

Sub-agents are edited like every other part of a harness: the Sub-agents section of the Harness tab adds up to five, each with its name, when to use it, instructions, tools and turn limit.

Not built: several `delegate` calls in one turn run one after another, not at the same time, and a sub-agent cannot start a sub-agent.

## Make your own harness

Every setting of a harness can be changed in the app, in the Harness tab on the right, and the canvas follows each change: switch compaction on and its station appears; add a rule and the permission gate counts it.

- **Start** from any showcase harness, from "New" (blank, a copy, or JSON you exported earlier), or by clicking a station on the canvas to open its settings.
- **Change** the instructions and instruction files, the tools and skills it may use, the plan, the sub-agents, the permission rules and their order, hooks, finish checks, compaction, truncation, retrieval, the answer cache, voice and the limits. Four shortcuts set common permission policies in one press: read only, ask before changes, allow changes, allow everything.
- **Check.** Fields are limited to what the server accepts, and the server names anything else that is wrong, section by section. A harness with a problem cannot be run or saved.
- **Run** it on any scripted question or on your own.
- **Keep** it with "Save as new". Saved harnesses live in this browser only; "Export" turns one into Markdown, Python or JSON to use elsewhere.

The showcase harnesses can be changed freely but never overwritten.

![Editing the permission rules of a harness, with the canvas showing the change](screenshots/26-edit-permissions.png)

## Export a harness

Any harness, a preset or one you define, can be written out to reuse somewhere else:

| Form | What you get |
|---|---|
| Markdown | A specification to read: every rule and hook in tables, the order a turn runs in, a checklist for rebuilding the harness on another platform, and the JSON definition. |
| Python | A script that rebuilds the harness with the library and runs as it is, with marked places for your own tools and model. |
| JSON | The definition itself, which the library loads back. |

```python
from harness_builder import to_markdown, to_python, to_json
from harness_builder.demo import get_preset

print(to_markdown(get_preset("locked-down-reviewer")))
```

The API serves the same three forms at `POST /export`. Text from a definition is only ever written into an export as a quoted value or an escaped, fenced block, because exported files get shared and run by other people.

## What production harnesses do

[production-harnesses.md](production-harnesses.md) is a sourced reading of how the harnesses people use in production work (Claude Code, Codex, Devin, OpenHands, Aider, Amp, Gemini CLI, LangChain's deep agents, and Manus's published lessons), which parts they share, and which of those Harness Builder draws. In short: an instruction file, a plan the model keeps current, an approval policy, hooks, compaction, limits on tool output, a stable prompt prefix, a check before finishing, skills and MCP are all here. Sub-agents are here too, one at a time. A sandbox and checkpoints are not. It also records the five things that only showed up once a real model was connected, and what each changed.

## How it differs from what exists

Checked on 2026-12-08 with one web search per topic. "Not found" below means not found in those results, not proof that nothing exists.

| Existing | What it does | What it does not show |
|---|---|---|
| [Flowise, Langflow, n8n, Sim](https://madappgang.com/blog/open-source-visual-agent-builders-compared-flowise-vs-langflow-vs-n8n-vs-sim-studio-in-2026/) | Visual builders for task workflows and agents | Permission gates, context building, compaction and hooks as nodes |
| [FlowWeaver](https://raw.githubusercontent.com/ckfanzhe/FlowWeaver/main/README.md) and similar small builders | React Flow canvas with agent, branch, loop and tool nodes | The same harness internals |
| [AG2 playground](https://docs.ag2.ai/latest/docs/blog/2026/06/17/AG2-Agent-Harness/) | Toggles context and compaction policies and shows the model's view | Permissions, tools, hooks, an editable canvas |
| [turnloop](https://pypi.org/project/turnloop/) | Terminal harness with a permission dialog and compaction | A browser view |
| [A visual guide to agent harnesses](https://newsletter.maartengrootendorst.com/p/a-visual-guide-to-agent-harnesses) | Explains the loop in a static article | Anything interactive |

LangChain's post [Not another workflow builder](https://www.langchain.com/blog/not-another-workflow-builder) draws the same line between workflow builders and agent builders.

The advanced features each exist somewhere on their own. Harness Builder puts them in one place, tied to a harness you can edit, and does not claim to be first at any of them.

| Feature | Existing tools |
|---|---|
| Rewind and fork a run | [LangSmith Studio](https://kb.langchain.com/articles/1353449293-langsmith-studio-vs-agent-chat-ui) (closed source), and [Rewind](https://dev.to/risjai/i-use-langfuse-for-tracing-heres-why-i-added-rewind-for-debugging-357p) for imported traces |
| Fault injection for agent tools | Libraries such as [agentfuzz](https://pypi.org/project/agentfuzz/) and [flakestorm](https://pypi.org/project/flakestorm/), used from code |
| Prompt cache diagnosis | [Anthropic's cache diagnostics](https://platform.claude.com/docs/build-with-claude/cache-diagnostics) and the [VS Code Cache Explorer](https://code.visualstudio.com/docs/agents/agent-troubleshooting/cache-explorer) |
| A per-step view of the context window by segment | Not found as a named feature in the debugging tools searched |

## Stack

The harness and the API are Python; the canvas runs in the browser, so the page is TypeScript. Versions are the latest stable releases on PyPI and npm, looked up on 2026-12-08. They are looked up again and audited when each package is installed.

### Backend (Python)

| Part | Choice | Version seen |
|---|---|---|
| API and WebSocket | FastAPI on Uvicorn | 0.165.2, 0.56.0 |
| Harness definition, events, messages | Pydantic | 2.14.4 |
| Model service | Anthropic's SDK, as the optional extra `harness-builder[anthropic]` | 2.18.0 |
| MCP servers | The official MCP SDK, as the optional extra `harness-builder[mcp]` | 2.3.0 |
| Embeddings | OpenAI's SDK, as the optional extra `harness-builder[openai]` | 3.66.0 |
| Speech-to-text | Deepgram over plain HTTPS with httpx2 | 2.18.1 |
| Tests | pytest, pytest-asyncio, httpx2 | 9.2.0, 1.5.0, 2.18.1 |
| Lint and format | Ruff | 0.17.6 |
| Type check | ty | 1.3.0 |
| Dependency audit | pip-audit | 2.10.1 |
| Packages and environments | uv | 0.13.13 |

The harness library depends on Pydantic and nothing else, unless you install the extra for a real model. Several things a library is often pulled in for are written here instead, each small and fully tested, so that the code a visitor's input reaches is code this project controls:

- **Pattern matching:** a glob matcher with a fixed worst-case cost. No regular expression ever comes from a visitor.
- **Rate limits:** a sliding-window limiter and a connection counter.
- **Calculator:** it walks a parsed expression itself and never evaluates code.
- **Search:** BM25 keyword search, reciprocal rank fusion and a re-ranker, in plain Python.
- **Settings:** read from environment variables with range checks.

Considered and left out:

- **LangGraph, PydanticAI and other agent frameworks:** they bring their own loop, and this project exists to show its own.
- **LiteLLM:** a way to reach many providers through one interface. It could be added later as one more model adapter.
- **sse-starlette:** server-sent events only go one way, and the page has to send permission answers back, so the server uses a WebSocket.
- **Deepgram's SDK:** it depends on the older `httpx` package, which the rest of this project has moved off. Transcribing one recording is a single HTTPS request, so the server makes it directly.
- **A vector database:** the handbook is a few dozen passages. They are embedded once and compared in memory.

### Frontend (TypeScript)

| Part | Choice | Version seen |
|---|---|---|
| App | Next.js (static export), React, TypeScript | 16.5.1, 19.3.1, 7.0.2 |
| Canvas | React Flow (`@xyflow/react`) | 13.0.3 |
| Menus, tabs, dialog, slider | Radix UI | 1.8.3 |
| Icons | Lucide | 1.88.0 |
| App state | Zustand | 5.1.0 |
| Styling | Tailwind CSS, with the design tokens as CSS variables | 4.3.5 |
| Types shared with the server | Generated from the Python models (json-schema-to-typescript) | 16.0.0 |
| Tests | Vitest with Testing Library, Playwright | 5.1.2, 1.65.2 |
| Lint and format | Biome | 2.6.10 |

Radix UI and Lucide are each one release behind the newest. pnpm holds back any release less than a day old as a supply-chain protection, and both had a release inside that day.

### Hosting

The API runs as a container on Cloud Run, which scales to zero when idle. The page is the Next.js app exported as static files on Cloudflare.

## The harness library

`harness_builder` runs the agent loop and emits a typed event at every step. This example needs no API key, because a scripted model stands in for a real one:

```python
import asyncio

from harness_builder import (
    FunctionTool,
    Harness,
    HarnessDefinition,
    ModelResponse,
    ScriptedModel,
    TextBlock,
    ToolCall,
    ToolsConfig,
    ToolSpec,
    ToolUseBlock,
)

add = ToolSpec(
    name="add",
    description="Add two numbers.",
    input_schema={"type": "object", "properties": {"a": {}, "b": {}}},
)


def run_add(call: ToolCall) -> str:
    return str(call.input["a"] + call.input["b"])


# A scripted model stands in for a real one: first it asks for the tool,
# then it answers.
model = ScriptedModel(
    [
        ModelResponse(
            content=[ToolUseBlock(id="t1", name="add", input={"a": 2, "b": 3})],
            stop_reason="tool_use",
        ),
        ModelResponse(content=[TextBlock(text="2 + 3 is 5.")], stop_reason="end_turn"),
    ]
)

harness = Harness(
    HarnessDefinition(id="demo", name="Demo", tools=ToolsConfig(enabled=["add"])),
    model=model,
    tools=[FunctionTool(add, run_add)],
)


async def main() -> None:
    async for event in harness.stream("What is 2 + 3?"):
        print(event.seq, event.type)


asyncio.run(main())
```

It prints twenty events, from `run_started` through each node of the loop to `run_finished`. Every run can be saved as a recording and replayed without a model.

A harness definition can also switch on compaction, tool result truncation, permission rules by tool and pattern, and hooks that log, block or redact. Each one emits its own events.

To use a real model, install the extra and swap the model. Everything else stays the same:

```python
from harness_builder.adapters.anthropic import AnthropicModel  # uv add "harness-builder[anthropic]"

harness = Harness(
    HarnessDefinition(id="demo", name="Demo", tools=ToolsConfig(enabled=["add"])),
    model=AnthropicModel(model="claude-haiku-5-5", effort="low"),  # reads ANTHROPIC_API_KEY
    tools=[FunctionTool(add, run_add)],
)
```

The adapter makes one request per turn and passes the model's hidden reasoning back unchanged, as the service requires. When compaction rewrites the conversation, that reasoning is no longer valid, so compaction drops it. A failure reaches the event stream as a fixed, safe sentence, never as the service's own error text.

## Development

Backend and frontend are separate folders. Nothing in one imports from the other; they share only the generated type file described below.

```
harness-builder/
  backend/               everything Python
    harness/             the harness-builder library (the agent loop)
    api/                 the FastAPI server
    scripts/             schema export, a stand-in for the model service, and the live check
    Dockerfile           the API image
  frontend/              everything TypeScript: the Next.js app
  scripts/gen-types.sh   regenerates the frontend's types from the backend's models
```

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.15 for you), Node 26 with pnpm, and Docker if you want to build the API image. The library itself supports Python 3.12 and later.

Backend (run from `backend`):

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run pytest -q
uv run pip-audit
uv run uvicorn src.main:app --reload --port 8421
```

The examples use port 8421 for the API, because 8000 is so often taken by something else. The web app expects the API there unless `NEXT_PUBLIC_API_URL` says otherwise, and the API accepts the web app from `http://localhost:3000` unless `HARNESS_BUILDER_ALLOWED_ORIGINS` says otherwise.

The API has six endpoints so far:

| Endpoint | What it does |
|---|---|
| `GET /healthz` | Reports that the server is up, and its version. |
| `GET /catalog` | Lists the showcase harnesses, their scripted questions and the demo tools. |
| `POST /export` | Returns a harness as Markdown, Python or JSON. |
| `POST /validate` | Says whether a harness definition can be run and names each field that cannot. It never repeats what was sent. |
| `WS /ws/session` | Runs a harness on a scripted question, or on the visitor's own question when live questions are on. Streams every event, and waits for the visitor's answer when a rule says "ask". |
| `POST /speech/transcribe` | Turns one short recording into text with a confidence, when speech is switched on. |

The server is meant to be public with no login, so everything a visitor can do is bounded. These environment variables set the limits:

| Variable | Meaning | Default |
|---|---|---|
| `HARNESS_BUILDER_ALLOWED_ORIGINS` | Comma-separated web addresses allowed to use the API from a browser. The session connection refuses any other origin. | `http://localhost:3000` |
| `HARNESS_BUILDER_TRUSTED_PROXY_HOPS` | How many proxies in front of the server to trust for the visitor's address. With 0 the forwarded header is ignored. | 0 |
| `HARNESS_BUILDER_CONNECTIONS_PER_IP` | Open session connections per visitor | 3 |
| `HARNESS_BUILDER_CONNECTIONS_TOTAL` | Open session connections in total | 100 |
| `HARNESS_BUILDER_CONNECTS_PER_MINUTE` | Connection attempts per visitor per minute | 20 |
| `HARNESS_BUILDER_RUNS_PER_HOUR` | Questions per visitor per hour | 60 |
| `HARNESS_BUILDER_MAX_RUNS_PER_SESSION` | Questions per connection | 30 |
| `HARNESS_BUILDER_SESSION_SECONDS` | Longest a connection may stay open | 1800 |
| `HARNESS_BUILDER_IDLE_SECONDS` | Longest a connection may stay silent | 300 |
| `HARNESS_BUILDER_RUN_SECONDS` | Longest one question may run | 120 |
| `HARNESS_BUILDER_PERMISSION_SECONDS` | How long a permission question waits before it counts as "no" | 60 |
| `HARNESS_BUILDER_MAX_MESSAGE_BYTES` | Largest message from a visitor | 262144 |
| `HARNESS_BUILDER_MAX_RUN_BYTES` | Most data streamed for one question | 5000000 |
| `HARNESS_BUILDER_MAX_BODY_BYTES` | Largest HTTP request body | 524288 |

Live questions (a visitor's own question, answered by a real model) are off unless both of the first two variables are set:

| Variable | Meaning | Default |
|---|---|---|
| `HARNESS_BUILDER_LIVE_ENABLED` | Switch live questions on (`true`) or off (`false`) | `false` |
| `ANTHROPIC_API_KEY` | The key for the model service. Read only when live questions are on. | none |
| `HARNESS_BUILDER_MODEL` | The model that answers | `claude-haiku-5-5` |
| `HARNESS_BUILDER_MODEL_EFFORT` | How hard the model thinks: `low`, `medium`, `high`, `xhigh` or `max` | `low` |
| `HARNESS_BUILDER_MODEL_BASE_URL` | Where the key and the questions are sent. Must be https, or http on this machine. | `https://api.anthropic.com` |
| `HARNESS_BUILDER_MODEL_SECONDS` | Longest one model call may take | 60 |
| `HARNESS_BUILDER_LIVE_MAX_OUTPUT_TOKENS` | Most tokens the model may write per turn, whatever the harness asks for | 1024 |
| `HARNESS_BUILDER_LIVE_MAX_TURNS` | Most turns per question, whatever the harness asks for | 8 |
| `HARNESS_BUILDER_LIVE_TOKEN_BUDGET` | Token budget per question, whatever the harness asks for | 40000 |
| `HARNESS_BUILDER_LIVE_CONVERSATION_TOKENS` | Tokens one conversation may use before the visitor must start a new one | 150000 |
| `HARNESS_BUILDER_LIVE_RUNS_PER_HOUR` | Live questions per visitor per hour | 10 |
| `HARNESS_BUILDER_LIVE_RUNS_PER_DAY` | Live questions per day, all visitors together | 300 |

Two more services are optional, each off until its switch and key are both set:

| Variable | Meaning | Default |
|---|---|---|
| `HARNESS_BUILDER_EMBEDDINGS_ENABLED` | Use OpenAI embeddings for the vector half of retrieval in live questions | `false` |
| `OPENAI_API_KEY` | The key for it. Read only when the switch is on. | none |
| `HARNESS_BUILDER_EMBEDDING_MODEL` | The embedding model | `text-embedding-3-small` |
| `HARNESS_BUILDER_EMBEDDINGS_BASE_URL` | Where that key and the text are sent | `https://api.openai.com/v1` |
| `HARNESS_BUILDER_EMBEDDINGS_SECONDS` | Longest one embedding call may take | 20 |
| `HARNESS_BUILDER_EMBEDDING_RELEVANCE_FLOOR` | How similar a passage must be to the question to be kept for its meaning alone. Measured for the default model: related passages scored 0.34 and up, unrelated ones 0.15 and down. | 0.3 |
| `HARNESS_BUILDER_SPEECH_ENABLED` | Let visitors speak a question, transcribed by Deepgram | `false` |
| `DEEPGRAM_API_KEY` | The key for it. Read only when the switch is on. | none |
| `HARNESS_BUILDER_SPEECH_MODEL` | The speech-to-text model | `nova-3` |
| `HARNESS_BUILDER_SPEECH_LANGUAGE` | The language spoken | `en` |
| `HARNESS_BUILDER_SPEECH_BASE_URL` | Where that key and the recording are sent | `https://api.deepgram.com` |
| `HARNESS_BUILDER_SPEECH_SECONDS` | Longest one transcription may take | 20 |
| `HARNESS_BUILDER_SPEECH_MAX_BYTES` | Largest recording accepted | 1000000 |
| `HARNESS_BUILDER_SPEECH_PER_HOUR` | Recordings per visitor per hour | 20 |
| `HARNESS_BUILDER_SPEECH_PER_DAY` | Recordings per day, all visitors together | 300 |

Without the embeddings key, retrieval still runs: a small local stand-in takes the place of the embedding model, and the event stream says which one was used. Without the speech key, the microphone uses the browser's own speech recognition where the browser has one, and typing always works. Answers are spoken by the browser's built-in voice, which costs nothing.

How the keys are handled (the same rules for all three):

- A key is read only when its feature is switched on, is left out of the settings' printed form, and is never logged or sent to the browser.
- A key is sent only to the address in Harness Builder's own setting for that service. An `ANTHROPIC_BASE_URL` or `OPENAI_BASE_URL` left in the environment is ignored, so it cannot redirect a key.
- When a service fails, the visitor sees one of a few fixed sentences, never the service's own error text.
- The server logs no question, no answer, no recording and no transcript. Uvicorn's own `--log-level debug` prints parts of messages, so do not use it on a public server.

All limits are counted in memory, per server process. A restart resets them, including the daily cap, and each server instance counts on its own. Treat the daily cap as a first line and set a spend limit on the key's workspace in the Anthropic Console as the hard stop.

Frontend (run from `frontend`):

```bash
pnpm install
pnpm check        # lint, type check and unit tests
pnpm build        # static export into out/
pnpm dev
pnpm e2e          # browser tests; starts its own API, app and model stand-in (stop yours first)
pnpm screenshots  # recapture docs/screenshots (needs the API and the app running)
```

The browser tests need Chromium once: `pnpm exec playwright install chromium`.

After changing a Python model, regenerate the frontend's TypeScript types (run from the top folder):

```bash
./scripts/gen-types.sh
```

API image (run from the top folder):

```bash
docker build -t harness-builder-api backend
docker run --rm -p 8080:8080 harness-builder-api
```

## Running cost

Scripted questions cost nothing to answer. Two things can cost money: the model, when live questions are on, and the server while it is handling a run.

The model is Claude Haiku 5.5, at $0.10 per million tokens read and $0.50 per million written. With the default limits above:

| | Tokens | Cost |
|---|---|---|
| An ordinary question | a few thousand | well under a tenth of a cent |
| The most one question can use | about 80,000 (the 40,000 budget, plus the one call that crosses it) | about one cent |
| A full day of ordinary questions (300) | about 1.5 million | about 20 cents |
| The most a day can cost, per server instance | 300 questions, each as long as the limits allow | about 3 dollars |

Every figure is bounded by settings you control: lower `HARNESS_BUILDER_LIVE_RUNS_PER_DAY` to lower the ceiling, or set `HARNESS_BUILDER_LIVE_ENABLED=false` to switch the model off and keep the scripted demo. These are estimates from the published prices. The latest measurement: the whole live check (about thirty-five short calls, with reasoning, a compaction, a coding task and a sub-agent) used 29,380 tokens in and 2,700 out, plus 4,833 read from and 1,995 written to the prompt cache: about half a cent.

The two optional services cost far less than the model:

- **Embeddings:** the handbook is embedded once per server start (about a thousand tokens) and each live question adds a few dozen. At $0.02 per million tokens that is a fraction of a cent per day.
- **Speech-to-text:** recordings are capped at 1 MB each, 20 per visitor per hour and 300 per day. At Deepgram's per-minute price a full day of short questions costs well under a dollar. Check their current price before relying on that.

The server runs on Cloud Run, which scales to zero when idle and is capped at a small number of instances.
