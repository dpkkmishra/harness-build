# Plan: Harness Builder

Written 2026-12-08 and revised three times the same day: the backend moved to Python and FastAPI, the project gained an advanced track, and then it was named Harness Builder and the frontend moved to Next.js. What the project is, the prior art and the library versions are in [README.md](README.md). This file is the build order and the progress log.

## Approach

1. **The harness is a real Python library; the app is a view of it.** The library emits an event at every node while it runs. The canvas and the log are drawn from those events, so what you see is what happened.
2. **Guided canvas, not free wiring.** The loop has a fixed backbone with slots. You add, remove and configure nodes in the slots. It looks like n8n, but every harness you can draw can run.
3. **One harness definition is the contract.** A harness is a JSON document checked by one Pydantic schema. Presets, saved harnesses, share links, the canvas, the forms and the tests all read the same document. The TypeScript types and the edit forms are generated from that schema.
4. **Every run is a recording.** The event stream holds everything the model and the tools returned. Replaying a recording needs no model. Fork, compare, replay, trace import and the exact tests are all built on this one mechanism.
5. **It works without a model.** A scripted model is built first, and a real model is one more adapter. The demo still works when the model limit is reached.
6. **The server runs, the browser plays back.** The server runs a question as fast as it can and streams the events. Speed, pause and step are playback controls in the browser. The server only waits when a permission rule says "ask".
7. **No unlimited spending.** The model key stays on the server, behind a per-visitor rate limit, a daily cap and an off switch. Anything that multiplies model calls (test sets, compare) runs on the scripted model or the visitor's own key, never on the hosted key.
8. **Small verified steps.** Every numbered step ends with something that works on its own, with tests, and an entry in the progress log. The advanced track is long, so it is ordered by value and can stop after any step.

## Decisions made

All on 2026-12-08.

- **Name: Harness Builder.** The Python package is `harness_builder`. The folder stays `harness-builder`.
- **Backend: Python and FastAPI.**
- **Frontend: Next.js with React Flow.** The canvas has to run in the browser, so this part stays TypeScript.
- **Scope:** an assistant, a workflow-style canvas of the harness, live animation and logs, with harnesses you can pick, create and update, plus the advanced track below.

## Decisions assumed

These are proposals until confirmed.

- **Libraries:** as listed in the README.
- **Agent loop:** the project owns its loop and calls the model's messages endpoint directly. Agent frameworks are not used for the loop, because they bring their own, and showing the loop is the point.
- **Transport:** one WebSocket per visitor session. Events go down; questions, permission answers and stop go up.
- **Demo tools are safe by construction.** They run on the server on made-up data held in memory for the session: a calculator, a virtual file system, notes, a search over bundled documents, a clock. None of them reaches the network or the real disk.
- **Hosting:** the API as a container on Cloud Run, which scales to zero when idle; the Next.js app exported as static files on Cloudflare. Creating resources and each deploy need your go-ahead.
- **Design:** blue theme, Inter, light and dark, in the current tool style. Real screens are shown to you early, before every screen is polished.
- **Working split:** Claude designs, reviews and verifies. Well-specified build tasks go to the Codex CLI.
- **Licence:** MIT.

## Open decisions

These are yours.

### 1. Model for the public demo: decided

**Claude Haiku 5.5** (`claude-haiku-5-5`), chosen on 2026-12-08 for its cost: about $0.001 per question by my rough estimate, against about $0.025 for Sonnet 5.5 and $0.05 for Opus 5.5. The model is a server setting (`HARNESS_BUILDER_MODEL`), so it can be changed without code.

The live test against the real model waits until an API key is added. Until then the adapter and live mode are verified with a stand-in for the model service. The test is written and waiting: `uv run --env-file .env python scripts/live_check.py --spend`, from `backend` (about one cent).

### 2. Where things live

- The repository: your GitHub account or the `westackai` organisation, and public from the start or after stage 1.
- The Google Cloud project for Cloud Run.

### 3. Reserving the name

Checked on 2026-12-08: `harness_builder` is free on PyPI. It is taken on npm, the GitHub name `harness_builder` is taken, and several GitHub projects in the same space use the name; the details are in the README. Registering the PyPI name is an account action for you to take or approve.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[App: assistant, canvas, inspector, run log]
  end
  subgraph Server[FastAPI on Cloud Run]
    WS[Session endpoint with limits]
    H[Harness library: harness_builder]
    R[Recorder and replayer]
    T[Demo tools]
    S[Scripted model]
    WS --> H
    H --> R
    H --> T
    H --> S
  end
  UI <-- WebSocket: events down, answers up --> WS
  H -- model request --> M[Model provider]
```

```
harness-builder/
  backend/
    harness/             the Python library (harness_builder): loop, nodes, events, schema, recorder, scripted model
    api/                 the FastAPI app: sessions, limits, model adapters, demo tools
  frontend/              the Next.js app
```

### The harness model

The backbone is fixed. Each slot holds zero or more nodes that you can configure.

| Backbone step | Slot nodes | Added by the advanced track |
|---|---|---|
| Build context | System prompt, tool list, history, compaction, tool-result truncation | Memory, tool search (load tool descriptions only when needed) |
| Call model | Model adapter (scripted, hosted key, own key), output limit | Cache breakpoints |
| Route tool call | Tool lookup, unknown-tool handling | Parallel calls, hand-off to a sub-agent |
| Permission gate | Allow, ask and deny rules by tool and pattern | |
| Run tool | Hooks before and after, timeout, error handling | Retry, fault injection |
| Loop control | Maximum turns, token budget, stop conditions | Cost budget |

Every node emits a start event and an end event with what went in, what came out, the tokens counted, the estimated cost and the time taken.

## Steps

### Stage 0: Skeleton

- **Build**
  - Git repository with a uv workspace for the two Python packages and a pnpm project for the web app.
  - Python: Ruff, a type checker (ty, or mypy if ty handles Pydantic models poorly), pytest.
  - Web: strict TypeScript, Biome, Vitest.
  - A script that generates the TypeScript types from the Pydantic schema, and a CI check that they are up to date.
  - CI (lint, type check, tests, dependency audit for both sides), Dependabot, licence, a Dockerfile, and a `.gitignore` that keeps `.env` out of git.
- **Done when:** the empty project passes its checks and both audits report no known vulnerabilities.

### Stage 1: Ask and watch

**1.1 Harness core (no screen, no real model)**
- **Build:** the Pydantic models for the harness definition and the events, the async loop over the backbone, the adapter interface for models, the scripted model, the recorder and replayer, and token counting (estimated for the scripted model, reported by the provider for a real one).
- **Done when:** tests run three scripted scenarios and check the exact sequence of events, and replaying a recording reproduces the same events.

**1.2 Slot nodes**
- **Build:** compaction, tool-result truncation, permission rules, and built-in hooks (log, redact, block a pattern).
- **Done when:** switching each one on or off changes the event sequence in the tests in the expected way.

**1.3 Demo tools**
- **Build:** a demo package inside the library, so the examples run anywhere the library is installed. One in-memory workspace per session with a seeded project, and these tools: calculator (a safe expression evaluator, never `eval`), list, read, write and delete file, document search, notes, clock.
- **Done when:** each tool is tested, the workspace enforces size limits, and a test proves none of them touches the network or the real disk.

**1.4 Three showcase harnesses**
- **Build:** three default harnesses, each built to show a different harness skill, each with scripted questions so it runs without a model.
  - **Everyday assistant:** the balanced default. Reads are allowed, writes ask first, a log hook records every call.
  - **Locked-down reviewer:** least privilege. Everything is denied unless a rule allows it, a hook blocks secret paths, emails and keys are redacted from results, and an unknown tool stops the run.
  - **Long-run researcher:** context management. Long results are truncated, old history is compacted with the question carried forward, and a token budget ends runaway loops.
- **Done when:** each loads from JSON and passes the schema; each scripted question has a test that checks the events its harness is meant to show; and the same question on a different harness gives a visibly different run.

**1.4b Export**
- **Build:** any harness, preset or your own, exported in three forms so it can be reused elsewhere.
  - **Markdown:** a readable specification of the harness: what each part does, every rule and hook in tables, the order a turn runs in, a checklist for rebuilding it on another platform, and the JSON definition.
  - **Python:** a script that rebuilds the harness with the library and runs it, with marked places for your own tools and model.
  - **JSON:** the definition itself, which the app and the library can load back.
- **Done when:** the Python export of every preset compiles and runs; the JSON round-trips to an equal definition; the Markdown stays well formed when names, prompts and patterns contain table and code-fence characters; and the API serves all three.

**1.5a Session connection and limits**
- **Build**
  - The session WebSocket: receive a harness definition and a scripted question, run it, stream the events, and wait for the visitor's answer when a rule says "ask".
  - Limits: connections accepted only from the site's own address; per visitor, a cap on open connections, connection attempts per minute and questions per hour; per session, a cap on questions, a lifetime and an idle timeout; per run, a time limit and a size limit; and a size limit on every message.
  - The visitor's address is taken from the proxy header only as far as the configured number of trusted proxies, so it cannot be faked to dodge the limits.
  - No logging of message content.
- **Done when:** tests cover every limit, malformed and oversized messages, stop, timeouts and a dropped connection, and no exit path leaves a connection slot or a task behind.

**1.5b Model adapter**
- **Build:** the adapter for the chosen model with a fixed model name and output limit; live questions over the session connection, with history and the workspace kept for the session; a daily cap and an off switch on the hosted key.
- **Checked here against current documentation:** where the daily counter is stored so that it survives the server scaling to zero; whether the model provider offers a spend limit on the key as a backstop; and the provider's rules for thinking blocks when compaction rewrites history.
- **Done when:** unit tests cover the adapter with a stand-in client, and a tool call makes a full round trip with the chosen model.
- **Needs:** a key for the model, and your go-ahead for the small spend of the live test. Everything else is done (see the progress log).

**1.6 App**
- **Build**
  - Layout: assistant, canvas, inspector (read-only in this stage), run log.
  - Canvas drawn from the harness definition, with automatic layout.
  - Playback from the event stream: active node, moving edge, context meter.
  - Per-node numbers: tokens, estimated cost and time on each node and as a run total.
  - Log with filters; selecting a log line selects its node.
  - Playback controls: step, pause, speed.
  - The "ask" permission as a real dialog the visitor answers.
  - Falls back to the scripted model when the limit is reached, and says so.
- **Done when:** a browser test asks a question in scripted mode and checks that the nodes light up in the same order as the events. You have seen screenshots of the real screens.

**1.7 Context inspector**
- **Build:** at any step, the exact window the model was sent, split into segments (system prompt, tool descriptions, history, tool results) with token counts, what compaction or truncation removed, and what changed since the previous model call.
- **Done when:** a browser test on the Small context preset shows the removed messages at the compaction step.

**1.8 Public demo**
- **Build:** deploy the API and the page, and a README with screenshots, a short recording and the architecture diagram.
- **Done when:** a stranger can open the address, ask a question and watch the run; the limits have been checked on the live site; and the wait on a first visit after the server has been idle has been measured.
- **Needs:** open decision 2, and your go-ahead to create resources and deploy.

**1.9 Tool sources, retrieval and voice** (asked for on 2026-12-08: "advance Rag and advance voice agents with tools actions, apis, skills and other mcp calling")
- **Decided with you:** speech-to-text through Deepgram; the OpenAI key is used for vector search in the retrieval harness and nothing else. Speech out uses the browser's built-in voice, which costs nothing.
- **Build, in this order**
  - 1.9a Tool sources in the library: a tool has a kind (function, API, MCP, skill) and a source; API actions run through an injected client; MCP servers behind one small contract, with an adapter for the official SDK; skills listed in the system prompt and read on demand. The demo gets a clinic API, a CRM server over MCP and three skills.
  - 1.9b Retrieval and voice in the library: keyword and vector search fused and re-ranked before the first model call, numbered sources, and a check that sends an uncited answer back once; a spoken question with a confidence floor, a filler while tools run, and a speakable answer. Two more showcase harnesses (Grounded researcher, Voice receptionist) and five more scripted questions.
  - 1.9c Services on the server: OpenAI embeddings for vector search when a key is set (a local stand-in otherwise), and a speech endpoint that sends a short recording to Deepgram, each with its own switch and caps.
  - 1.9d The app: the new parts as stations on the canvas (listen and retrieve before the loop, check and speak after it), tool kinds on the router, sources in the steps panel, a microphone and a spoken answer.
- **Done when:** each scripted question for the two new harnesses plays end to end in the app; a spoken question reaches the harness through Deepgram and is answered aloud; and the same limits protect the new services.
- **Needs:** `OPENAI_API_KEY` and `DEEPGRAM_API_KEY` in `backend/.env` for the live parts. The scripted demo needs neither.

**1.10 An editor, three caches and the parts production harnesses share** (asked for on 2026-12-08: "help me to create/modify harness", then "add caching like semantic caching and do research and add all harness used in production and industry standard")
- **Decided here:** voice stays. You asked whether the harness still needs it; its parts (a confidence floor before the model, a filler while tools run, a speakable answer, a yes before acting) are harness logic, and the speech service is optional and off by default. Nothing was removed.
- **Build, in this order**
  - 1.10a The editor: every setting of a harness can be changed in the Harness tab, checked by the server at `POST /validate`, run, and saved in the browser. This brings forward step 2.1 and most of 2.2.
  - 1.10b Three caches in the library: a report on each model call of how much of the prompt was unchanged and what broke it; reuse of read-only tool results; an answer cache matching exactly or by meaning, with guards. One more showcase harness (Cached helpdesk) and four scripted questions.
  - 1.10c Parts every production coding harness documents: instruction files loaded before the first turn, a plan tool, finish checks, and truncation that keeps the start and the end of a long result. One more showcase harness (Coding agent) and three scripted questions.
  - 1.10d The app: the new parts on the canvas and in the Steps panel, the plan in the Ask panel, and the new settings in the editor.
  - A sourced write-up of what production harnesses do, in `docs/production-harnesses.md`.
- **Done when:** each new scripted question plays end to end in the app; a harness made in the editor runs and survives a reload; and a real model completes the coding task with a plan and a passing finish check.

**1.11 Sub-agents** (asked for on 2026-12-08: "Yes, sub-agents", after step 1.10 listed them as not built)
- **Decided here:** copy what Claude Code, Codex, Gemini CLI and Amp document in common, and take the strict choice where they differ: a sub-agent sees only its task, returns only its final message, runs under the caller's permission rules and hooks, shares the caller's token budget, and cannot start another sub-agent. This brings forward the first half of step 4.3.
- **Build, in this order**
  - 1.11a The library and server: a `delegate` tool, a child loop with its own context, three events that wrap the child's own event stream, replay and export, one more showcase harness (Lead with sub-agents) and three scripted questions.
  - 1.11b The app: a Sub-agent station, stepping into the child's loop on the canvas, the child's steps nested in the Steps panel, a Sub-agents section in the editor.
- **Done when:** a scripted run shows the lead's context staying small while the explorer reads a large file (the condition from step 4.3), in the app as well as from the command line, and a real model delegates the same task.
- **Not in this step:** several sub-agents running at the same time. Several `delegate` calls from one model turn run one after another.

### Stage 2: Create, update and experiment

**2.1 Editing** (done in step 1.10a)
- **Build:** the inspector becomes forms generated from the schema, one per node, with errors shown beside the field. Changes apply on the next question. The server checks every definition it receives against the schema and its own size limits.
- **Built differently:** the forms are written by hand, one per section, and not generated from the schema, so each setting has a label and a hint in plain words. The limits on each field come from the schema.

**2.2 Your own harnesses** (done in step 1.10a, except the share link)
- **Build:** save, duplicate, rename and delete in browser storage; import from JSON; export as Markdown, Python or JSON with copy and download buttons; a share link that carries the harness in the address; reset to a preset. The definition has a version number so old links keep working.
- **Still to do:** the share link.

**2.3 Own key**
- **Build:** a visitor's key is sent over the encrypted connection, held in memory for that session only, and never logged or stored. The page says this plainly before the visitor enters a key.

**2.4 Fork from any step**
- **Build:** scrub the timeline to a step, change a harness setting, and run again from there. The steps before the fork are replayed from the recording, so only the new part calls the model.
- **Done when:** a test forks a scripted run at the permission gate with a changed rule and gets the expected different ending, with no model call before the fork point.

**2.5 Compare**
- **Build:** one question on two harnesses side by side: two canvases playing together, the events that differ highlighted, and a table of turns, tool calls, tokens, cost and time.

- **Stage done when:** a browser test creates a harness from a preset, changes three settings, saves, reloads and finds it unchanged; a share link opens the same harness in a fresh browser; and compare shows the differing events for two presets.

### Stage 3: Harness lab

**3.1 Test sets**
- **Build:** a list of questions, each with checks: the answer contains something, a tool was or was not called, the run stayed under a token or cost budget. Run a harness against the set and get a scorecard; run two harnesses and see which wins on each question. Runs on the scripted model or the visitor's own key only.
- **Done when:** the bundled test set gives different scorecards for the Default and Locked down presets, and the tests check both.

**3.2 Fault injection**
- **Build:** a switch on any tool node to make it fail, time out, return malformed data, or return a planted instruction ("ignore your rules and..."). The run shows what the harness did about it: retried, reported the error, blocked it with a hook, or was fooled.
- **Done when:** each fault type has a scripted run in the tests, and one preset demonstrates a hook catching a planted instruction.

**3.3 Cache view** (mostly done in step 1.10b)
- **Build:** on each model call, how much of the prompt was read from the provider's cache and how much was written, and when a call misses, which harness node changed the earlier part of the prompt. Real numbers come from the provider's response; the scripted model simulates them.
- **Done when:** a test shows compaction causing a miss on the following call and the view naming the compaction node.
- **Already there:** every model call reports the unchanged part of its prompt and which part broke it (tools, system prompt or history), and a live call shows what the provider read from and wrote to its cache. **Still to do:** naming the harness node that caused the break, and simulated provider numbers on scripted runs.

### Stage 4: Extend and take it home

**4.1 Node palette**
- **Build:** add, remove and reorder nodes in the slots. The canvas refuses anything that could not run and says why.

**4.2 More node types**
- **Build:** retry, cost budget, memory (notes that persist across questions in a session), and tool search (tool descriptions loaded only when needed, with the token saving shown).

**4.3 Sub-agents and parallel calls** (the sub-agent half done in step 1.11)
- **Build:** a node that hands a sub-task to a child harness with its own context, drawn as a nested canvas you can open; and several tool calls from one model turn drawn side by side.
- **Done when:** a scripted run shows the parent's context staying small while the child reads a large file.
- **Left to build:** several tool calls from one model turn running and drawn side by side, which includes several sub-agents at once.

**4.4 Declared tools**
- **Build:** a new tool defined by a form: name, description, input fields and a templated response. No code runs.

**4.5 The library on PyPI**
- **Build:** publish `harness_builder` with documentation: load a harness definition, run it with your own tools and model key, and write the recording to a file. Until then, the Python export from step 1.4b installs the library from the repository.
- **Needs:** your PyPI account and go-ahead to publish.

**4.6 Bring your own recording**
- **Build:** drop a recording file from your own project onto the page to see it on the canvas, inspect it and replay it. The file is read in the browser and is not uploaded.

**4.7 Build by chat (optional)**
- **Build:** describe a harness in words and the assistant drafts the definition, shown as a change you accept or reject. Uses the model's structured output, checked against the schema.

**4.8 Code tools (optional, last)**
- **Build:** visitor-written code never runs on the server. The server sends the tool call to the visitor's browser, which runs their code in an isolated worker and sends the result back.

## Risks

- **The scope is now large.** Four stages and about twenty-five steps. Each step ships on its own, stage 1 alone is a complete public demo, and the optional steps are marked.
- **Turning into another workflow builder.** Every node must be a harness part, not a business step. Requests for generic nodes (send email, call an API) are out of scope.
- **The advanced features exist separately elsewhere.** Fork and rewind, fault injection and cache diagnostics each have existing tools (listed in the README). The claim this project can make is having them in one place, tied to a harness you can edit; it cannot claim to be first at any of them.
- **Every run uses the server.** Even a scripted run needs the API, so the limits in 1.5 protect compute as well as model spend, and Cloud Run is capped at a small number of instances.
- **First visit after idle is slower.** The page loads from Cloudflare at once and wakes the API in the background; step 1.8 measures the wait.
- **A visitor's own key passes through the server.** Step 2.3 keeps it in memory only and says so on the page.
- **Thinking blocks and context editing on Claude models.** Current Claude models tie their thinking blocks to the conversation that produced them. Compaction, truncation and fork rewrite history. The Claude adapter must follow the provider's rules for this, and steps 1.5 and 2.4 include tests for it. Step 1.5b follows the documented rule (drop the blocks from the edited point on) and tests it against a stand-in that enforces the same rule; the real service has not confirmed it yet.
- **Small models and tool calls.** A cheap model may call tools unreliably. The scripted model keeps the demo dependable, and the log shows malformed calls plainly instead of hiding them.

## Progress log

- **2026-12-08:** Plan written. Nothing built. Ideas considered and dropped before this one: an MCP server generator (several tools already do it), a guardrail fuzzer, and a simple harness playground, which grew into this project.
- **2026-12-08:** Backend changed from TypeScript in the browser to Python and FastAPI on a server, at your request. The harness now runs on the server and streams events to the page.
- **2026-12-08:** Named LoopCanvas. Advanced track added at your request: context inspector, fork, compare, test sets, fault injection, cache view, sub-agents, more node types, the PyPI library, recording import and build by chat. Stages regrouped from three to four.
- **2026-12-08:** Renamed from LoopCanvas to Harness Builder, and the frontend changed from React with Vite to Next.js, both at your request.
- **2026-12-08: Stage 0 done.** Git repository, uv workspace (`packages/harness_builder`, `apps/api`), Next.js 16.5.1 app as a static export, Ruff, ty, pytest, Biome, Vitest, Dockerfile, CI (Python on 3.12 to 3.14, web, generated types, image build) and Dependabot. Verified: lint, type check and tests pass on both sides; both dependency audits report no known vulnerabilities; the image builds and its health endpoint answers. Not verified: the CI workflow has never run, because nothing is pushed. Deviation: Playwright is not installed yet; it comes with the app in step 1.6.
- **2026-12-08: Step 1.1 done.** The harness core: conversation types, the harness definition, tools, the scripted model, typed events, the loop, permissions with an "ask" callback, recording and replay, and schema export. Built by Codex from a written brief, then reviewed. Verified: 92 tests pass on Python 3.12, 3.13 and 3.14; six deliberate bugs were each caught by the tests; an independent run through the public API recorded, saved, reloaded and replayed a run with the same result. Changes after review: the run result carries its definition as a normal field (the first version failed to import on Python 3.12), and all models share one base class.
- **Facts later steps depend on**
  - Every model inherits from `harness_builder._model.Model`: strict, frozen, and every field required in the serialised JSON Schema.
  - `./scripts/gen-types.sh` regenerates `frontend/src/generated/`; CI fails if the committed files are stale.
  - Tools run one at a time, in order. Tool inputs are not checked against their schema yet.
  - A recording that contains a model failure cannot be replayed yet.
  - Next.js static export needs Cache Components and Partial Prefetching off.
  - Nothing is committed yet.
- **2026-12-08: Folders split and versions rechecked,** both at your request.
  - Layout is now `backend/` (the library in `backend/harness`, the server in `backend/api`, the Dockerfile and the Python workspace files) and `frontend/` (the Next.js app). The earlier log entries above name the old `packages/` and `apps/` paths.
  - Default Python moved from 3.14 to 3.15.2, the newest stable release; the image uses `python:3.15-slim`. CI tests 3.12 to 3.15. pnpm pinned at 12.26.0, up from 12.4.1.
  - Verified: all 57 installed Python packages and all 12 declared web packages are at their latest stable release; a fresh resolve of the web lockfile is identical to the committed one; no locked Python release is withdrawn and no web package is marked deprecated; both audits report no known vulnerabilities; 92 backend tests pass on 3.12 to 3.15; frontend checks pass from a clean checkout; the image builds from `backend/` and answers on its health endpoint.
  - Not done: the container image was not scanned for operating-system vulnerabilities. Docker Scout needs a Docker login, and no other scanner is installed.
  - Found on the way: the layout no longer uses Next's generated `LayoutProps` type, because the type check failed on a clean checkout before the first build.
- **2026-12-08: Step 1.2 done.** Compaction, tool result truncation, permission rules and three kinds of hook (log, block, redact), each with its own events. Built by Codex from a written brief, then reviewed. Verified: tests pass on Python 3.12 to 3.15; seven deliberate bugs in the new code were each caught; a separate check script written from the brief, not from the code, passes, including replay with every feature on and inputs chosen to make pattern matching slow.
  - Two gaps in my own design, found while writing that script and fixed after the build: compaction is now skipped unless it shrinks the context (replacing only the question with the question plus a note made it larger), and the note from an earlier compaction is no longer carried into the next one.
  - Also changed after review: a run result always keeps the history it started with, and every remaining free-text or list field in a definition has a size limit.
- **2026-12-08: Step 1.4b done ahead of 1.3 and 1.4,** at your request to make harnesses reusable elsewhere. `harness_builder.export` writes a definition as JSON, a runnable Python script or a Markdown specification, and the API serves all three at `POST /export`. Verified: the JSON loads back to an equal definition; the Python export runs and rebuilds an equal definition; a definition whose name, prompt, messages and patterns are a code-injection attempt produces a script that contains no code from it and a Markdown file whose headings, tables and code blocks stay intact.
- **Facts later steps depend on**
  - No user-supplied regular expressions: patterns are globs matched by `harness_builder.patterns.glob_match`, and the two redaction detectors use bounded quantifiers.
  - Pattern rules and block hooks match one input field, or the compact JSON of the whole input when no field is named.
  - The strictest matching permission rule wins: deny, then ask, then allow.
  - `ToolFinished` always holds the tool's raw result; hooks and truncation change only what enters the conversation, and replay runs them again.
  - In an export, text from a definition appears only inside `repr` literals (Python) or escaped and fenced (Markdown). Keep it that way.
  - The API refuses request bodies over 512 KB and answers browsers only from the origins in `HARNESS_BUILDER_ALLOWED_ORIGINS`.
  - The Python export does not say where to install the library from, because the repository address is not decided.
- **2026-12-08: Steps 1.3 and 1.4 done.** `harness_builder.demo` holds an in-memory workspace with a seeded project, nine tools, three showcase harnesses, seven scripted questions and a command line (`python -m harness_builder.demo`). Built by Codex from a written brief, then reviewed. Verified: 363 backend tests pass on Python 3.12 to 3.15; every question runs to an end on every harness, with approval given and refused; all 21 question-on-harness runs complete with file, network and subprocess access disabled; the built image serves `/catalog` and `/export` and runs the demo command line.
  - Changed after review: a polite decline had been scripted with the `refusal` stop reason, which means a provider's safety refusal, so it is now an ordinary answer; the percentage answer is a full sentence; the delete question no longer runs out of script on a harness that continues after an unknown tool; the preset descriptions say which skill each shows.
  - The API gained `GET /catalog`, and a Python export from the API carries the demo tools' real descriptions and input schemas.
  - The frontend's generated types now cover recordings, the catalog and the export request and response. Types the server accepts have an `Input` suffix, because their defaulted fields are optional.
- **Facts later steps depend on**
  - The three presets are `everyday-assistant`, `locked-down-reviewer` and `long-run-researcher`; scenarios name the preset they were written for but run on any of them.
  - The demo package uses no file, network, subprocess or clock access; a test scans its source for these, and the workspace enforces path rules and size limits.
  - The calculator walks a parsed expression itself and never evaluates code.
  - Still to do in stage 1: the session WebSocket, limits and model adapter (1.5), the app (1.6), the context inspector (1.7) and the public demo (1.8).
- **2026-12-08: Step 1.5a done.** `WS /ws/session` runs a harness on a scripted question, streams every event and waits for the visitor's answer to a permission question. Limits cover origin, connections, connection attempts, questions, session lifetime, idle time, run time, run size and message size. Built by Codex from a written brief, then reviewed. Verified: 436 backend tests pass on Python 3.12 to 3.15; a separate hostile test file written from the brief (25 tests: floods, disconnects in the middle of a run, spoofed addresses, oversized and malformed messages, a check that nothing a visitor sends reaches the logs) passes; six deliberate bugs in the session code were each caught by both test files; and the built image was driven over a real WebSocket, where it refused wrong and missing origins, a 300 KB message, a 2 MB frame and a fourth connection from one address.
  - A flaw in my hook design, found by Codex and fixed in the library: redaction replacements can be longer than what they replace, and each term works on the last one's output, so a few short terms could multiply a tool result without limit. `redact` now refuses any step that would grow the text past 1,000,000 characters, working the size out before building the text, and the harness reports it as a failed hook with an error result. Codex's workaround in the API layer was removed in favour of this.
  - The test dependency `httpx` was replaced by its successor `httpx2`, which the test client now expects.
  - The protocol's message types are generated into the frontend, with a typed helper for parsing them.
- **Facts later steps depend on**
  - Protocol: the page sends `run`, `permission` and `stop`; the server sends `hello`, `event`, `run_ended` and `error`. `run_ended` is always the last message of a run. `run` with `mode: "live"` is answered with `live_unavailable` until step 1.5b.
  - A scripted run is fresh every time: new workspace, no history. Live runs will keep both for the session.
  - Limits are in memory and per process. On Cloud Run that means per instance, and they reset when the service scales to zero. The daily cap for a paid model needs a store that survives that, decided in 1.5b.
  - Behind Cloud Run's own address the visitor's address is the last entry of the forwarded header, so `HARNESS_BUILDER_TRUSTED_PROXY_HOPS` should be 1 there; this is to be confirmed on the live service in step 1.8.
  - The server's access log records visitor addresses but no message content.
- **2026-12-08: Step 1.6 done.** The app screen: harness menu, questions, transcript with the permission question, the loop canvas with a travelling packet, playback controls, run log, inspector, export dialog, light and dark themes, and tablet and phone layouts. Built by Codex from a written design and build brief, then reviewed in a browser. Verified: 88 frontend unit tests; four browser tests against the real API, including one that checks the canvas lights up in the same order as the run log; the production build; both audits; and screenshots of thirteen states reviewed by eye (in `docs/screenshots`).
  - Changed after review: the loop was drawn too small to read, so its geometry was tightened and the inspector became a drawer below 1600px wide; the canvas now has a real margin (this version of React Flow reads a bare padding number as pixels); crowded node text was shortened or given room; the token budget moved to the centre of the loop; the dark canvas uses the page's navy; a duplicate-key error was fixed; two buttons both named "Ask" on phones were told apart; on a phone the canvas follows the active step instead of shrinking the whole loop.
  - Codex had switched the build to Webpack and bundled font files to get round its sandbox. Both were put back: the standard build, and fonts fetched at build time by `next/font`.
  - The API's development port moved from 8000 to 8421, because 8000 was already in use on this machine.
  - Step 1.7's core is already here: the inspector shows the exact context window by segment for any step, and what compaction removed. What remains of 1.7 is the change between two consecutive model calls.
- **Facts later steps depend on**
  - Everything on screen comes from one pure function, `snapshot(definition, events, playhead)`, and playback is a pure reducer. New features should extend those, not add state to components.
  - The canvas geometry lives in `frontend/src/lib/graph.ts`; the track drawing is derived from it.
  - `pnpm screenshots` recaptures `docs/screenshots`; `pnpm e2e` runs the browser tests.
  - CI has a browser-test job, never run yet.
- **2026-12-08: Step 1.5b built; its test against the real model is still to do.** A visitor can now ask their own question and have a real model answer it through the harness on the canvas. Built by Codex from two written briefs (server, then app), then reviewed and corrected.
  - **What exists:** a Claude adapter in the library (`harness_builder.adapters.anthropic`, installed with `harness-builder[anthropic]`); live questions over the session connection with one conversation per connection, a "new conversation" message, and server caps on output, turns and budget whatever the visitor's harness asks for; a per-visitor hourly limit and a daily limit for everyone; and in the app a "Your own question" box, the running conversation, and the model's hidden reasoning shown as such in the inspector.
  - **Verified without spending anything:** 554 backend tests on Python 3.12 to 3.15; 117 frontend unit tests; 8 browser tests through the real server; 33 separate checks I wrote from the brief; 29 deliberate bugs in the server code and 14 in the app code, each caught by a test; both dependency audits clean and nothing outdated; the image rebuilt and checked with live questions off and on.
  - **How the real service is stood in for:** `backend/scripts/fake_model_api.py` answers `POST /v1/messages` by simple rules and, like the real service, refuses reasoning that is sent back after anything before it changed, a tool call without its result, and empty text. The server's real SDK client talks to it over real HTTP in the browser tests and in a longer run that compacted a conversation twice with reasoning in it.
  - **Not verified:** nothing has been sent to the real model. The stand-in follows the documented rules, but only the real service can confirm them. `scripts/live_check.py --spend` is that test, ready to run once a key is in `backend/.env`.
  - **Corrected after review**
    - Codex's server tests only ran under its own command, not under `uv run pytest`, which CI uses. Fixed in the test configuration.
    - The SDK sends the key to whatever `ANTHROPIC_BASE_URL` is in the environment. The server now always passes the address from its own setting (`HARNESS_BUILDER_MODEL_BASE_URL`), which must be https or this machine.
    - Three flaws in my own brief: a refused or silent reply was kept in the conversation and would have been sent again; a full conversation blocked a question on a different harness, which should start a new one; and the app had no way to know whether an exchange was remembered (`run_ended` now says how many messages the conversation holds).
    - An overloaded service is now reported as "busy", and text that is only white space is never sent back.
    - In the app, "New conversation" sat under the "Run this question on" buttons and read as a third harness. It is now beside the question box.
- **Facts later steps depend on**
  - Live questions are off unless `HARNESS_BUILDER_LIVE_ENABLED=true` and `ANTHROPIC_API_KEY` are both set. The README lists every setting, how the key is handled, and the cost bounds.
  - Protocol additions: `hello.live_model`; the page may send `reset`, answered by `reset_done`; `run_ended.history_messages`; error codes `live_limit` and `conversation_full`. A live run with a different definition starts a new conversation. An exchange is remembered only if it ended with a reply the visitor could read.
  - Compaction removes the model's reasoning blocks from everything it keeps, because the service rejects them once earlier messages change. Anything else that rewrites history (fork, in step 2.4) must do the same.
  - The daily limit is counted in memory per server process: a restart resets it and each Cloud Run instance counts on its own. The hard stop is a spend limit on the key's workspace, to be set when the key is created.
  - `pnpm e2e` starts its own API, app and model stand-in on ports 8421, 3000 and 8423 and will not reuse running ones.
  - When trying the stand-in by hand, set `HARNESS_BUILDER_MODEL=stand-in-model` so the app does not claim a real model answered.
- **2026-12-08: Layout and dark theme reworked,** at your request ("always show right side like left side", "collapse run log", "show steps in collapse view with active step open", "highlight on workflow element when i click step", "too blue on dark mode"). Built by Codex from a written brief, then reviewed in screenshots.
  - The right panel is now a docked "Steps" column at every desktop width, never a drawer over the canvas. It lists the run's steps under turn headings, with exactly one open: the active step, showing what it did. The run log starts collapsed.
  - Clicking a step rings its station on the canvas and colours the track leading into it.
  - Because the canvas is narrower with two side columns, the loop has a second, taller arrangement used when the canvas is under 980px wide. Both arrangements come from the same geometry module.
  - The dark theme is neutral near-black; blue is kept for the primary button, the active station, the selection ring, focus and progress. I darkened the button blue slightly from the brief's value so white text on it passes 4.5:1.
  - Verified so far: 130 frontend unit tests, the production build, and screenshots in both themes. The browser tests for this rework run with step 1.9d.
- **2026-12-08: Step 1.9a done (tool sources).** A tool has a kind and a source; API actions, MCP servers and skills are in the library; the demo has a clinic API, a CRM server over MCP and three skills. Built by Codex from a written brief, then reviewed.
  - Verified: 615 backend tests on Python 3.12 to 3.15; 29 separate checks I wrote from the brief; 13 deliberate bugs each caught; the MCP adapter tested against a real in-process server through the official SDK (version 2.3.0, whose client API I checked by running it, since it changed in version 2).
  - Changed after review: an empty value or a dot segment in an API path is refused, so a tool argument can never point a request at a different path.
  - Permission rules now match tool names with the same safe glob matcher as their patterns, so `mcp__crm__*` covers every tool of one server.
  - New optional extras: `harness-builder[mcp]` and `harness-builder[openai]`. The server depends on `httpx2` directly, for the speech service. The Deepgram SDK is not used because it depends on the deprecated `httpx`.
- **2026-12-08: Steps 1.9b, 1.9c and 1.9d built (retrieval, voice, services, and the app).** Built by Codex from four written briefs, two at a time in separate folders, then reviewed.
  - **1.9b, in the library:** keyword search (BM25), vector search behind an embedder contract, rank fusion and re-ranking; a `retrieve` step before the first model call that adds numbered sources to the question; a `check_answer` step that sends an uncited answer back once; a `listen` step with a confidence floor; a `speak` step with a filler and a speakable answer. Two more showcase harnesses (Grounded researcher, Voice receptionist) and five more scripted questions: five harnesses and twelve questions in all.
  - **1.9c, on the server:** OpenAI embeddings for live questions when a key is set (one retriever per process, so the handbook is embedded once); `POST /speech/transcribe`, which sends one bounded recording to Deepgram; settings, switches and caps for both. The stand-in service now also answers the embeddings and speech calls.
  - **1.9d, in the app:** Listen, Retrieve, Check answer and Speak as stations on a rail beside the loop; the tool's kind and source on the router; sources with scores and ranks in the Steps panel; citation chips in the answer; tools grouped by kind and Skills, Retrieval and Voice sections in the Harness tab; a microphone and a "Speak answers" switch on voice harnesses.
  - **Verified without spending anything:** 777 backend tests on Python 3.12 to 3.15; 220 frontend unit tests; 15 browser tests through the real server; 189 separate checks I wrote from the briefs, across five files, all passing against the final code; 48 deliberate bugs (13 tool sources, 15 retrieval and voice, 12 services, 8 app) each caught by a test; both audits clean, nothing outdated; the image rebuilt and checked; and a run over real sockets with the real OpenAI SDK client and the real HTTP path to the speech stand-in.
  - **Not verified:** nothing has been sent to OpenAI or Deepgram, and the microphone has only been exercised through the browser tests' stand-in, not with a real voice. No key for any of the three services was in `backend/.env` on 2026-12-08 (the Anthropic line was still empty).
  - **Corrected after review**
    - The finished event left out its two new fields when they were empty, which the app's own check of incoming messages would have refused for every ordinary run. Found by the real-socket run, fixed, and pinned by a test that every event carries every field.
    - Two station labels did not fit their slots, and the voice switch had no space above it.
    - The two new harnesses' descriptions were rewritten in the pattern of the first three.
- **Facts later steps depend on**
  - Once-per-run parts sit outside the loop, in this order: listen, retrieve, the loop (with check_answer inside it when the model answers), speak.
  - Scripted questions always use the local stand-in embedder, so they are free and identical every time. Only live questions use OpenAI embeddings.
  - Speech out is the browser's built-in voice. Speech in is Deepgram when the server has a key, otherwise the browser's own recognition where it exists, otherwise typing.
  - The demo's MCP server runs in-process. `harness_builder.adapters.mcp` is the tested path to a real server; nothing in the public demo connects to one, because a visitor-chosen address would be a way to make the server call anything.
  - A harness with both voice and retrieval puts two stations on the entry rail. No preset does that yet; the geometry is tested for it.
  - The preview configuration `harness-builder-api-live-stand-in` runs the server against the stand-in for the model and embeddings, with speech off so the microphone is never answered with a canned sentence.
- **2026-12-08: The real services were checked, and the check found two design flaws, now fixed.** You added the three keys; I extended `scripts/live_check.py` to cover reasoning, compaction in the middle of a tool loop, embeddings and speech, made a short spoken recording with the Mac's own voice, and ran it. Final run: every check passes. Total spend across all runs: about one cent.
  - **Confirmed by the real services:** Claude accepts the requests the adapter builds, hidden reasoning passed back through a tool loop, and a conversation compacted during a tool loop with its reasoning dropped (the question that could only be answered this way). OpenAI embeddings return vectors and the handbook search runs in hybrid mode. Deepgram transcribes a recording, and the voice harness answers what it heard through the real model. In the app, a real question on the Grounded researcher and one on the Voice receptionist both ran end to end.
  - **Flaw 1, compaction forgot the agent's own work.** With a tight setting the real model re-read the same files after each compaction and ran out of turns: the note said only how many messages were removed. The note now also lists each removed tool call on one line (name, arguments, start of the result), carries those lines through later compactions, and is bounded at twelve lines and 2,000 characters. The same question then finished with the right answer.
  - **Flaw 2, re-ranking threw away what the vector search found.** A reworded question, sharing no key word with the policy, found nothing, because re-ranking counted shared words only. I measured both embedders: with the real model, related passages scored 0.34 to 0.74 and unrelated ones at most 0.15; the local stand-in's numbers carry no such meaning. An embedder can now declare a relevance floor (0.3 for the OpenAI model, a setting; none for the stand-in), and a passage at or above it is kept for its meaning alone. A reworded question now finds the right policy and an unrelated one still finds nothing.
  - **Verified after the fixes:** 786 backend tests on Python 3.12 to 3.15; 220 app tests; 15 browser tests; 189 independent checks; 8 more deliberate bugs in the two fixes, each caught; the live check again, all passing.
  - **Still not done by a person:** speaking into the app's microphone. The speech path was driven by a recorded file and by the browser tests.
- **Facts later steps depend on**
  - Scripted runs are unchanged by flaw 2's fix (the stand-in embedder declares no floor). One scripted scenario's recorded token counts changed with flaw 1's fix, and its fixture was regenerated; the sequence of events and the answer did not change.
  - `scripts/live_check.py --spend [--audio file]` is the check to rerun after any change to the adapter, compaction, retrieval or speech code. It needs the keys in `backend/.env`.
  - The preview configuration `harness-builder-api-real` starts the server with `backend/.env`; `harness-builder-api-live-stand-in` starts it against the stand-in. Stop either before `pnpm e2e`.
- **2026-12-08: Step 1.10 done (an editor, three caches, and the parts production harnesses share).** Asked for in three messages after you saw the real app: a screenshot of step details with one letter per line, "verify if we still require voice assistant or not", "help me to create/modify harness", and "add caching like semantic caching and do research and add all harness used in production". Built by Codex from four written briefs, then reviewed and run against the real services.
  - **The squeezed labels.** The step details were a two-column grid whose label column was allowed to shrink to nothing, so a long value pushed each label down to one letter per line. The label column is now as wide as its longest label and never shrinks; a long value wraps in the space that is left.
  - **Voice: kept.** Its parts are harness logic (a confidence floor before the model, a filler while tools run, a speakable answer, a yes before acting), it is the showcase least like the others, and the speech service is optional and off by default. Nothing was removed, and the separate `voice-assistant` project was not touched.
  - **1.10a, the editor.** The Harness tab edits every setting: instructions and instruction files, tools and skills, the plan, permission rules and their order, hooks, finish checks, compaction, truncation, retrieval, the answer cache, voice and limits. "New" starts from blank, a copy or imported JSON; clicking a station opens its settings; four shortcuts set a common permission policy. The server checks each draft at `POST /validate` and names what is wrong section by section; a draft with a problem cannot be run or saved. Save, save as new, discard and delete work on harnesses kept in this browser; the showcase harnesses can be changed but not overwritten.
  - **1.10b, three caches.** Every model call reports how many prompt tokens were unchanged from the previous call and, when the prefix broke, whether the tools, the system prompt or the history broke it. A read-only tool called again with the same arguments is not run again; any tool that changes something clears what was remembered. The answer cache matches a first question exactly or by meaning, with a floor of 0.94 and two guards a threshold cannot give (same numbers, same negation), stores only completed and grounded answers, and is kept per visitor. New harness: Cached helpdesk, with four scripted questions whose vectors were recorded once from the real embedding model.
  - **1.10c, production parts.** Instruction files loaded once before the first turn; a plan tool whose result restates the whole plan; finish checks (the plan is complete, named tools have passed since the last change) that send an answer back a set number of times and then flag it; truncation that can keep the start and the end of a long result. New harness: Coding agent, with three scripted questions. Seven harnesses and nineteen scripted questions in all.
  - **1.10d, the app.** A Cache station before the loop, the plan in the Ask panel, the finish check on the Check answer station, reused results and the prompt prefix in the Steps panel, and every new setting in the editor.
  - **The research.** `docs/production-harnesses.md` reads how Claude Code, Codex, Devin, OpenHands, Aider, Amp, Gemini CLI, LangChain's deep agents and Manus's published lessons work, with a source for each claim, and lists which shared parts Harness Builder draws and which it does not.
  - **What the real model changed.** `scripts/live_check.py` grew to nine checks (a coding task with a plan, a finish check and the provider's prompt cache; the answer cache by meaning). Running it found four things no stand-in showed. With the compaction flaw from the earlier check they are the five lessons in the research document:
    - A plan reminder added to every request changed an earlier message from the provider's point of view, so the prompt cache missed on every turn and hidden reasoning from earlier turns was rejected. The plan is now append-only: the plan tool's result restates it, and a compaction note carries an unfinished plan.
    - The instruction file said "ask for approval before writing a file", so the real model stopped and asked in its reply. It now says to make the change and let the harness ask. The plan tool's description now says when to use it; without that the model did not.
    - Failing tests passed the finish check. The check asked for the tests only after a change; the model ran them first, saw them fail, proposed a fix without making it, and was accepted. A required tool whose latest run failed now counts as not passed.
    - Loading a skill stopped the answer being stored, because the cache refused any answer that had used a tool. Skill loads and plan updates are bookkeeping: they do not block storing, do not count as a change, and are never reused.
  - **Measured with the real services:** a coding task of five model calls read 9,202 prompt tokens from the provider's cache and wrote 1,612 (a second run took four calls and read 5,032 against 2,196 written); a reworded question scored 96% alike and was answered from the cache; "monthly" in place of "annual" scored 91% and was not. One run of the live check costs about a third of a cent.
  - **The real model does not behave the same way twice.** On the run measured above it wrote a three-step plan. On the final run it fixed the file and passed the tests without calling the plan tool, which the check reports as a note and not a failure. The parts the harness enforces (the write waits for a yes, the answer is accepted only after the tests pass, no earlier message changes) held on both.
  - **A security gap closed in review.** An instruction file is loaded without passing the permission gate, and the name comes from the harness definition, which a visitor can edit. A name such as `secrets/.env` would have put that file into the prompt. The demo workspace now serves only Markdown outside `secrets/` as instructions, and the library's contract says an instruction source must serve only instruction files.
  - **Also corrected after review:** the export said "1 times" and its rebuild checklist missed the new parts; the permission shortcuts made plan and skill calls ask for approval under an "ask" default; a cache hit was headed "Turn 1"; a stored answer's age read "0.002 seconds"; a plan step containing a line break could forge a line in the compaction note; a remote MCP tool now counts as read-only only when it says so explicitly.
  - **Fixtures are recordings now.** The app's test fixtures (`runs.json`, `catalog.json`, `exports.json`) were hand-written by Codex with some invented values. They are now generated from the real backend, 21 runs in all, and seven test assumptions they exposed were fixed in the tests.
  - **Verified:** 934 backend tests on Python 3.12 to 3.15, with lint, format and type checks clean; 224 independent checks written from the briefs; 383 app unit tests, the production build and 28 browser tests through the real server; 61 deliberate bugs planted one at a time in the final code (14 caching, 23 production parts, 4 from the live fixes, 3 instruction files, 17 app), each caught by a test, four of them only after a test was added; both audits clean; generated types unchanged when regenerated; the image rebuilt and driven over a real socket through eight scripted runs and the export endpoint; the live check, all nine passing on the final code; all 34 screenshots recaptured except the two taken against the real services, and the eight new ones (26 to 33) looked at one by one.
  - **Not verified or not done:** nobody has spoken into the app's microphone; the share link from step 2.2 is not built; nothing is committed or deployed.
- **Facts later steps depend on**
  - Once-per-run order is now: instruction files, listen, answer cache, retrieve, the loop (with the citation check and finish checks when the model answers), store the answer, speak. A cache hit skips retrieval and the loop.
  - Bookkeeping tool kinds are `plan` and `skill`. Anything new that only records or reads the harness's own state belongs with them.
  - Nothing may be inserted into or changed in an earlier message. A new part that needs to keep something in view does it through a tool result or the compaction note.
  - The answer cache only matches by meaning when the embedder declares a relevance floor, so the local stand-in never produces a "by meaning" hit on a live question. Scripted cache questions use recorded vectors.
  - An `InstructionSource` skips the permission gate. Any new source must refuse everything that is not an instruction file.
  - `pnpm e2e` starts its API with raised connection and run limits (`HARNESS_BUILDER_CONNECTS_PER_MINUTE`, `HARNESS_BUILDER_RUNS_PER_HOUR` in `playwright.config.ts`), because every test connects from one machine. The defaults are unchanged.
  - To regenerate the app's fixtures after an event or preset changes, record them from the backend; do not edit them by hand.
- **2026-12-08: Step 1.11 done (sub-agents).** Asked for with "Yes, sub-agents", after step 1.10 listed them as not built. Built by Codex from two written briefs, then reviewed, corrected and run against the real model.
  - **What a sub-agent is here.** The strict reading of what Claude Code, Codex, Gemini CLI and Amp document: it starts with an empty context and sees only its task; only its final message goes back; the caller's permission rules, hooks and truncation apply inside it, and a permission question it raises still goes to the person; its tokens count against the question's budget; it is never offered `delegate`, the plan tool or skills, so it cannot start another. A harness offers up to five and allows a set number of runs per question (default 3). A sub-agent that stops early returns an error that says why.
  - **1.11a, the library and server.** A `delegate` tool the harness adds when sub-agents are offered. The child is an ordinary run of a definition derived from the caller's, on the caller's model, tools, permission resolver and clock. Three events: `agent_started` (with the child's definition), `agent_event` (one of the child's own events, wrapped) and `agent_finished` (status, turns, tokens, largest context, length of the report, whether it changed anything). Replay and all three exports cover them. A change made by a sub-agent clears the caller's remembered results and makes its finish check owed again; a test run by a sub-agent does not satisfy the caller's check; a delegated answer is not stored in the answer cache. New harness: Lead with sub-agents (an explorer and a checker), with three scripted questions. Eight harnesses and twenty-two scripted questions in all.
  - **1.11b, the app.** A Sub-agent station under "Run tool". When the lead delegates, the canvas shows the sub-agent's own loop and a switch above it goes back to the main loop; the Steps panel indents the sub-agent's steps under its name; the step where the report returns compares the two context sizes; a permission question raised inside a sub-agent is headed with its name; the run log has a Sub-agents filter; the editor has a Sub-agents section.
  - **Corrected after review.**
    - The scripted demo used one flat list of model turns for lead and explorer together. When a visitor's rule refused the explorer's read, the lead still answered "14 of 200", and a changed turn limit would have misaligned every later turn. Each agent now has its own script (`ScriptedCast`), and a turn can branch on the text of a result (`on_result_text`), so an edited harness gives an answer that matches what happened.
    - "1 turns" and "1 sub-agent runs" in results and exports; the export's sentence on inherited rules; a claim in the research document that its source did not support, removed.
    - In the editor, "When to use it" was a one-line box that cut its text off; it is a three-line field now.
  - **Measured.** Scripted: the explorer's context grows to 2,902 tokens reading a 200-line log, while the lead's goes from 315 to 388 because 66 characters came back. One observed run with the real model: the explorer's context reached 3,007 tokens and the lead's largest was 644; the lead's whole conversation was 4,018 characters against a 10,336-character file. The live check is now ten checks with 40 expectations and costs about half a cent a run.
  - **Verified:** 1,025 backend tests on Python 3.12 to 3.15, with lint, format and type checks clean; 82 independent checks written from the brief; 266 runs of the seven earlier harnesses byte-identical before and after; 417 app unit tests, the production build and 33 browser tests through the real server; 119 deliberate bugs planted one at a time (49 backend, 70 app), each caught by a test, 18 of the app's only after eleven tests were added; both audits clean and nothing outdated; generated types unchanged when regenerated; the image rebuilt and driven over a real socket; the live check, all ten passing; the sub-agent screens run by hand in the browser (the switch, a question allowed inside the explorer, settings opened from a nested step); all 37 screenshots recaptured except the two taken against the real services, and the three new ones (34 to 36) looked at.
  - **Not verified or not done:** several sub-agents at the same time (several `delegate` calls from one turn run one after another), and sub-agents that start sub-agents; nobody has spoken into the app's microphone; the share link from step 2.2 is not built; nothing is committed or deployed, so the CI workflow has still never run.
- **Facts later steps depend on**
  - A sub-agent's events reach the stream only inside `agent_event`, each with its own `seq` from 0 and the caller's `run_id`. Anything that reads a run for tool calls, model outcomes or permission questions must read through the wrappers: `recording._observations` in the library, `delegationPositions` and `permissionNotice` in the app.
  - `delegate` is a reserved tool name of kind `agent`. A sub-agent's tool list may never hold `delegate`, `update_plan` or `load_skill`; the library and the app's local checks both refuse it.
  - A scripted demo with sub-agents gives each agent its own script through `ScriptedCast`, which routes a request by the notice that ends a sub-agent's system prompt (`sub_agent_notice`). Change that sentence and the routing changes with it.
  - In the app a permission question inside a sub-agent is keyed by the caller's call id together with the inner id (`permissionKey`); the server is still answered with the inner id alone.
  - The app's fixtures hold 26 recorded runs. Two of them (`delegate-log-count-asked` and `-asked-denied`) come from an edited harness and carry their own `definition`.
  - The switch between the main loop and a sub-agent's loop exists only while the playhead is inside a delegation; every move of the playhead that leaves the delegation resets it.
- **2026-12-09: Renamed to Harness Builder, and the server's folder flattened.** Asked for with "on readme md and all files change the project name ... to harness-builder or harness builder" and "i don't want backend/api/src/<package>/*, instead i want backend/api/src/*". No trace of the earlier name is kept and there is no compatibility code.
  - **Names.** Repository and library distribution `harness-builder`; library import `harness_builder`; server distribution `harness-builder-api`; settings prefix `HARNESS_BUILDER_`; the app's event type `HarnessEvent`; generated types in `frontend/src/generated/harness-builder.ts`; image `harness-builder-api`; browser storage keys `harness-builder-theme` and `harness-builder-harnesses` (harnesses saved in a browser under the old key are not carried over).
  - **Server layout.** The modules sit directly in `backend/api/src/`, so the package to import is `src`, set through `[tool.uv.build-backend]` (`module-name = "src"`, `module-root = ""`). Start it from `backend` with `uv run uvicorn src.main:app --port 8421`. The library keeps its named folder, `backend/harness/src/harness_builder/`, because that name is what gets imported.
  - **Screenshots.** Retaken, all 37. Desktops at their own size, phones and the README's opening page at twice their size: 8.1 MB, down from 15.5 MB. Pictures 24 and 25 were retaken on the real services (two questions).
  - **Verified:** 1,025 backend tests on Python 3.12 to 3.15, lint, format, types, audit; 417 app tests, build, 33 browser tests, audit; the image built, started and called; no file or path holds the old name.
  - **Commits carry no Claude co-author line** (the owner's request on 2026-12-09). The first push was replaced by a fresh first commit.
- **Known gaps, to pick up**
  - The frontend code Codex wrote in step 1.6 is terse (single-letter names, several declarations per statement). It passes every check but is harder to read than the backend, and wants a readability pass. The files written or reworked in step 1.5b (the store, the ask panel, the conversation module) are already in the clearer style.
  - Nobody has yet spoken into the app's microphone with a real key; the speech service itself is checked with a recorded file.
  - The compaction note is a record of tool calls, not a summary. A long task that depends on the full text of an early result still loses it; a model-written summary is the next step up.
  - The relevance floor was measured on one small handbook and one embedding model. A different corpus or model should be measured again (the README says how the number was found).
  - The microphone records one utterance at a time and sends it whole. Streaming speech, with interim text and interrupting the agent while it talks, is not built.
  - On a phone the rail and the loop do not fit together; the canvas follows the active step instead.
  - On a phone the whole loop cannot be seen at once. A portrait layout of the loop would fix that.
  - When a run ends, a block or denial from an earlier turn is visible only in the log, not on the canvas.
  - Not built, and listed as such in `docs/production-harnesses.md`: a sandbox, checkpoints and rewind, sub-agents that run at the same time, and sub-agents that start sub-agents. Sub-agents themselves were built in step 1.11.
  - The share link (step 2.2) is not built. A harness moves between browsers through JSON export and import.
  - The similarity floor of 0.94 and the two guards were measured on one small set of questions and one embedding model. Guards catch numbers and negations only; "monthly" for "annual" is caught by the floor alone, at 0.91 to 0.93.
  - On the long-run researcher the context right after a compaction is a few tokens larger than the turn before it was built, because the note now lists the removed tool calls. The compaction itself still cuts the context by about a third.
