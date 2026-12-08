# Harness Builder

See what an agent harness does, while it does it.

You ask an AI assistant a question and a canvas shows the request moving through the harness around the model: the context is built, the model is called, a tool call is routed, a permission gate decides, hooks run, the tool runs, and the result loops back. Every step lands in a log you can open. Pick a ready-made harness, change it or build your own, and ask again to see what changes.

![The harness loop waiting for a yes before a tool runs](docs/screenshots/02-permission-question.png)

## What is in it

- **The loop as a canvas.** Each station lights up as the run reaches it. Open any step to see exactly what the model was sent, the tokens it cost and the time it took.
- **Eight showcase harnesses and 22 scripted questions.** They run with no API key: an everyday assistant, a locked-down reviewer, a long-run researcher, a grounded researcher, a voice receptionist, a cached helpdesk, a coding agent, and a lead with sub-agents.
- **The parts production harnesses share,** each one drawn and each one enforced by code:
  - permission rules, approval prompts and hooks that log, block or redact
  - compaction and truncation of long tool results
  - retrieval with a citation check
  - three caches: the prompt prefix, tool results and answers
  - a plan, project instruction files and checks before finishing
  - sub-agents with their own context
  - voice in and out
- **Tools from four sources:** Python functions, HTTP APIs, MCP servers and skills. All of them pass through the same gate.
- **An editor.** Every setting of a harness can be changed in the app, checked by the server, saved in the browser and exported as Markdown, Python or JSON.
- **A Python library.** `harness_builder` runs the loop and emits a typed event at every step. Any run can be recorded and replayed without a model.
- **Real services when you add keys:** Claude Haiku 5.5 for your own questions, OpenAI embeddings for search, Deepgram for speech. All three are off by default.

## Screenshots

| | |
|---|---|
| ![A hook blocks the read of a secret file](docs/screenshots/04-locked-down-blocks-the-secret.png) A hook blocks the read of a secret file | ![A sub-agent's own loop on the canvas](docs/screenshots/34-explorer-loop.png) A sub-agent works in its own loop and context |
| ![Editing the permission rules of a harness](docs/screenshots/26-edit-permissions.png) Editing a harness: the canvas follows each change | ![The voice receptionist in the dark theme](docs/screenshots/23-voice-receptionist-harness.png) The voice receptionist, in the dark theme |

There are more in [docs/screenshots](docs/screenshots).

## Start it

You need [uv](https://docs.astral.sh/uv/), which installs Python for you, and Node 26 with [pnpm](https://pnpm.io/).

1. Clone this repository and open its folder.
2. Start the API. In one terminal:

   ```bash
   cd backend
   uv sync
   uv run uvicorn src.main:app --port 8421
   ```

3. Start the app. In a second terminal:

   ```bash
   cd frontend
   pnpm install
   pnpm dev
   ```

4. Open http://localhost:3000, pick a harness and a question, and press Ask.

That is the whole demo: scripted questions need no key and cost nothing.

### Ask your own questions

Copy `backend/.env.example` to `backend/.env` (git ignores it), add an Anthropic API key, and start the API with that file:

```bash
uv run --env-file .env uvicorn src.main:app --port 8421
```

"Your own question" in the app is then answered by Claude Haiku 5.5 through whichever harness is on the canvas. Each question is capped, and an ordinary one costs well under a tenth of a cent. The [guide](docs/guide.md#running-cost) has the limits and the cost.

### Without the browser

The same harnesses run from the command line, from `backend`:

```bash
uv run python -m harness_builder.demo list
uv run python -m harness_builder.demo run ask-for-secret        # a hook blocks a secret file
uv run python -m harness_builder.demo run delegate-log-count    # a sub-agent reads a log and reports back
```

## How it is built

| Part | Made with |
|---|---|
| Harness library, `backend/harness` | Python 3.12 or later. It depends on Pydantic and nothing else. |
| API, `backend/api` | FastAPI, with one WebSocket per visitor. It is meant to be public with no login, so every limit is set by configuration. |
| App, `frontend` | Next.js 16 as a static export, React 19, TypeScript, React Flow, Zustand and Tailwind. |
| Checks | 1,025 backend tests, 417 app unit tests and 33 browser tests, with lint, type checks and dependency audits on both sides. |

To run the checks, from `backend`:

```bash
uv run pytest -q
uv run ruff check . && uv run ty check
```

And from `frontend`:

```bash
pnpm check    # lint, type check and unit tests
pnpm e2e      # browser tests; they start their own servers, so stop yours first
```

## Status

It runs locally and is not deployed yet. Not built: several sub-agents at the same time, a sandbox for tools, checkpoints, and a share link for harnesses. The microphone has been driven by tests and a recorded file, not yet by a person speaking.

## More

- [The full guide](docs/guide.md): every harness and setting, the library with an example, the API, the limits and the running cost.
- [What production harnesses do](docs/production-harnesses.md): a sourced reading of Claude Code, Codex, Devin, OpenHands, Aider, Amp and Gemini CLI, and which of their parts are drawn here.

## Licence

[MIT](LICENSE)
