# How production harnesses work, and what Harness Builder takes from them

This is a reading of the public documentation and engineering writing for the agent harnesses people use in production, done on 2026-12-08. It answers one question: which parts do these systems share, and which of them does Harness Builder draw?

Every statement about another product has a numbered source at the end. Only vendor documentation, vendor engineering posts and the projects' own repositories were used. Product behaviour changes quickly, so treat this as a dated snapshot and follow the links. Two claims that turned up during the research failed a second check and were left out.

## The parts they share

A part is listed when at least three systems document it.

| Part | Who documents it | In Harness Builder |
|---|---|---|
| A project instruction file loaded into context | Claude Code (`CLAUDE.md`) [3], Codex (`AGENTS.md`) [36], Devin [50], Amp [58], Gemini CLI (`GEMINI.md`) [62], deep agents [69] | Yes: instruction files, shown in the context step |
| A plan or to-do tool the model keeps up to date | Codex (`update_plan`) [42], Claude Code (task tools) [22], Gemini CLI (`write_todos`) [66], deep agents [69], Manus (`todo.md`) [72] | Yes: a plan tool. Every update repeats the whole plan back and a compaction note carries it, so nothing is ever inserted into earlier messages |
| An approval policy: allow, ask, refuse | Claude Code [11][12], Codex [37], Devin [51], Gemini CLI [64], OpenHands [56], deep agents [69] | Yes: rules with the same precedence Claude Code documents (refuse, then ask, then allow) |
| Hooks around tool calls and at the end of a turn | Claude Code (`PreToolUse`, `PostToolUse`, `Stop`, `PreCompact`) [15], Codex [46] | Partly: log, block and redact hooks around tools; a finish check at the end |
| Compaction when the context fills | Claude Code [4][6], Codex [33], OpenHands [54], Gemini CLI [68], deep agents [70]; Amp removed it in favour of a hand-off to a fresh thread [60] | Yes, with a record of removed tool calls rather than a model-written summary |
| Limits on tool result size | Claude Code [7][8], Codex [39][44], deep agents [70] | Yes: truncation, keeping the head or the head and tail |
| A stable prompt prefix, for the provider's cache | Claude Code [6][35], Codex [33], Manus [72], Aider [48] | Yes: reported for every model call, with what broke it |
| A check before finishing | Claude Code (`Stop` hooks, a check the agent can run) [15][18], Codex [40], Aider (lint and test after edits) [47] | Yes: finish checks. The plan must be complete, and a named tool must have passed since the last change, with its latest run not a failure |
| Skills loaded on demand | Claude Code [9][25], Codex [45], Gemini CLI [66], deep agents [69] | Yes |
| MCP tools | Claude Code [8], Codex [33], Devin [51], Gemini CLI [66], OpenAI Agents SDK [49] | Yes, behind one small contract, with an adapter for the official SDK |
| A sandbox around commands | Claude Code [16], Codex [37][38], Gemini CLI [63], OpenHands [57] | No. The demo's tools work on an in-memory folder and run no commands |
| Sub-agents with their own context | Claude Code [10], Codex [43], Devin [52], Amp [59], Gemini CLI [67], deep agents [69] | Yes: a `delegate` tool starts a second loop with an empty context that returns only its final message, under the caller's rules, hooks and limits. One at a time, and a sub-agent cannot start another |
| Checkpoints and undo | Claude Code [17], Gemini CLI [65], Aider (a commit per edit) [47] | No |

## Claude Code

- **The loop.** The model gets the system prompt, the tool definitions and the history; the harness runs the tools it asks for and feeds the results back, until a reply asks for no tool. Read-only tools may run at the same time; tools that change things run one after another. A run can also end on a turn limit or a spending limit [2].
- **What goes in the context, in order.** The system prompt and tool definitions, then project context (`CLAUDE.md` files and memory), then the conversation [6]. Instruction files load from a managed policy, the user's folder, and every folder from the working directory upward; files in sub-folders load when the agent goes there [3].
- **Compaction.** It runs automatically near the end of a configured window. The summary comes from a separate request that repeats the same prefix and adds a summarising instruction, so the request can still hit the cache [5][6]. Afterwards the harness puts back the root instruction file, memory, skill descriptions and the plan, and re-reads a handful of recent files [4].
- **Result limits.** Large command output is written to a file and replaced by a path and a preview; file reads and MCP results have their own caps [7][8].
- **Keeping track of work.** Task tools exist so that notes survive outside the context window; on the newest models they are off by default because the models track multi-step work unaided [22][27].
- **Retrieval.** Instruction files are loaded up front; everything else is found just in time with search tools, and semantic search is added only if that is not enough [27][34].
- **Tools.** A small set of consolidated tools; edits are exact, unique string replacements and require the file to have been read first [7]. MCP tools are deferred by default and found through a search tool, so their descriptions do not fill the context [8]. A skill costs about a hundred tokens until it is used [25].
- **Permissions.** Six modes, from prompting for everything to planning without edits to a classifier that reviews actions [12]. Rules are evaluated refuse first, then ask, then allow, whatever their order or specificity, and a refusal holds in every mode [11][13].
- **Hooks.** Events include the start of a session, a submitted prompt, before and after a tool call, a sub-agent stopping, the agent stopping, and before compaction. A hook can block, change a tool's input or add context; a stop hook can keep the agent working, a limited number of times in a row [15].
- **The prompt cache.** Static content goes first and changing content last; a fact that changes is sent as a new message, never by editing the system prompt. Switching model, changing the tool set and compaction all break the cache; changing permission mode does not, because plan mode is a tool rather than a different tool set [6][35].
- **Long tasks.** A progress file, a feature list with a pass mark per item, commits, and checks in a real browser; a separate evaluator, because an agent grades its own work leniently [29][30].
- **Stated advice.** Keep the design simple [26]. Enforce a rule that must hold with a hook, a refusal rule or the sandbox, not with a sentence in the prompt, and give the agent a check it can run [18]. Do not change tools or model in the middle of a session [35]. Re-test each part of the harness as models improve, because some stop being needed [30].

## OpenAI Codex

- **The loop.** A turn calls the model, runs any tool it asks for, appends the output and calls again, ending when the model replies with a message. Requests are stateless: the whole history is sent each time [33].
- **How the prompt is assembled.** Instructions, tools, then the input: permission instructions, the `AGENTS.md` files and skill descriptions as user-role messages, and a description of the environment, before the user's message [33]. `AGENTS.md` is read from the user's folder and from each folder between the project root and the working directory, nearer files last so they win, up to a size limit [36].
- **Two separate controls.** The sandbox is the technical boundary (`read-only`, `workspace-write`, `danger-full-access`); the approval policy decides when to stop and ask (`on-request`, `never`, or a granular table) [37][38]. An optional reviewer agent can answer approval prompts and fails closed [37].
- **Tools.** A shell, a plan tool, web search and MCP tools; every file edit goes through one patch format [33][41]. The plan is a list of steps, each pending, in progress or completed, with one in progress at a time [42].
- **Context.** Compaction runs automatically past a token limit [33][39]. To keep the cache, tools are listed in a stable order, and a change of sandbox, approval policy or folder is appended as a new message instead of editing an old one [33]. Stored tool output is capped; their guide suggests keeping the head and the tail [39][44].
- **Their own practice.** A short `AGENTS.md` that points into versioned documentation, plans checked into the repository, and linters whose error messages say how to fix the problem [34b].
- **The Agents SDK** names the same ideas for people building their own: guardrails on input, output and tools; hand-offs between agents; sessions that store and compact history; and tracing of every model call, tool call and guardrail [49].

## Others, briefly

- **Cognition (Devin).** In 2025 they argued against parallel sub-agents, because each makes decisions the others cannot see, and for one linear agent with a model that compresses history [53a]. In 2026 they described the arrangements that do work: writing stays single-threaded, with a reviewer that has a clean context and a manager over child agents [53b].
- **OpenHands.** Everything is an immutable event in an append-only log. A condenser keeps the head and the tail and summarises the middle; confirmation can be always, never, or only for actions a risk analyser flags [54][55][56].
- **Aider.** A ranked map of the repository's symbols fits the codebase into a token budget; several edit formats; an architect model proposes and an editor model writes; lint and tests run after edits, and every edit is a commit that can be undone [47][48].
- **Amp.** Instruction files from the working directory upward; a sub-agent returns only its summary; compaction was removed in favour of handing off to a fresh thread [58][59][60].
- **Gemini CLI.** A hierarchy of instruction files, a policy engine that answers allow, deny or ask, an optional sandbox, checkpoints in a shadow repository, and compaction at a set share of the window [62][63][64][65][68].
- **LangChain deep agents.** A detailed prompt, a to-do tool, sub-agents and a file system; large results are moved to files, and history is summarised when the window is mostly full [69][70][71].
- **Manus.** Their published lessons: treat the cache hit rate as the first metric (stable prefix, append-only context, deterministic serialisation); hide tools from the model rather than removing them; use the file system as memory; keep rewriting a to-do file so the goal stays recent; and leave errors in the context so the model learns from them [72].
- **Cursor.** Long tool output becomes a file the agent can read back, and MCP tool descriptions are loaded on demand, which they report cut tokens by almost half; instructions and tools are tuned per model [73][74].

## Sub-agents

Read on 2026-12-08 from the vendors' own sub-agent pages.

- **Its own context, one result back.** A sub-agent works in a separate context window [10][67] and the caller receives its result, not its working conversation [10][59].
- **How one is defined.** A name, a description that tells the caller when to use it, its own instructions, a tool list and a turn limit [10][67].
- **Permissions.** In Claude Code a sub-agent's permission prompts still go to the user [10]. In Codex a sub-agent inherits the sandbox policy [43].
- **Limits.** Gemini CLI gives each sub-agent a turn limit and a time limit, and a sub-agent cannot call another sub-agent [67].
- **Cost.** Codex's documentation says a run with sub-agents uses more tokens than a comparable run with one agent [43].

Harness Builder copies the common core and takes the strict choice where the products differ. The sub-agent sees only the task text. Only its final message returns. The caller's permission rules, hooks and truncation apply inside it and a sub-agent cannot loosen them. It cannot start another sub-agent. Its tokens count against the same budget as the caller's, and a harness limits how many sub-agent runs one question may start. One more rule comes from the finish check: a sub-agent's work never passes the caller's check, and a change made by a sub-agent means the check is owed again.

## Caching

Production systems cache at three levels. Harness Builder draws all three.

### 1. The prompt prefix

Both large providers cache the start of a request and charge about a tenth of the price for reading it back. The match is on an exact prefix, in the order tools, system prompt, messages; anything that changes early in the request discards everything after it [75][76]. That is why the harnesses above keep the history append-only, list tools in a fixed order, keep timestamps out of the system prompt, and treat compaction as the expensive event it is [33][35][72].

In Harness Builder every model call reports how many tokens were unchanged from the previous call and, when the prefix broke, whether the tools, the system prompt or the history broke it. A compaction shows up as exactly that.

Checked against the real service on 2026-12-08: on a coding task of five model calls with the prompt marked for caching, no call changed an earlier message, and the provider reported 9,202 prompt tokens read from its cache against 1,612 written. A second run of the same task took four calls and read 5,032 against 2,196 written.

### 2. Tool results

Documented practice is narrow on purpose: only tools that are read-only, a key made from the tool and its arguments, short lifetimes, errors never cached, and permission checks still run on a hit [77][78]. Harness Builder does the same within one run, and forgets everything as soon as a tool that changes something runs. That last rule is this project's own choice; no source was found for it.

### 3. Answers, by exact match or by meaning

An exact-match cache keys on the whole request and is safe for the same reason it rarely hits [79][80]. A semantic cache embeds the question and returns a stored answer when a stored question is close enough. Published defaults range from 0.8 to 0.95 cosine similarity [81][82][83][84].

The documented risks are serious: look-alike questions that differ in one detail, replaying an earlier answer in a multi-turn conversation because consecutive turns embed almost identically, serving one user's answer to another when the cache is not partitioned, stale answers, and poisoning [80][84][85][86]. Redis reports that the similarity distributions of true duplicates and near-duplicates overlap, so no threshold separates them cleanly [86].

That matches what was measured here, with `text-embedding-3-small` on handbook questions:

| Pair | Similarity |
|---|---|
| The same question with small rewording | 0.95 to 0.97 |
| A looser rewording of the same question | 0.88 to 0.91 |
| A paraphrase with different words | 0.60 to 0.76 |
| **A different question:** "monthly" instead of "annual" | 0.88 to 0.91 |
| **A different question:** one number changed | 0.80 to 0.96 |
| **A different question:** a negation added | 0.86 to 0.97 |
| An unrelated question | 0.01 |

A threshold low enough to catch real paraphrases serves wrong answers, and some wrong pairs score above any sensible threshold. So Harness Builder's answer cache:

- defaults to exact matching, and for semantic matching to a floor of 0.94;
- adds guards a threshold cannot give: the numbers in the two questions must be the same, and a negation in one must be in the other;
- only looks up the first question of a conversation, and never stores a follow-up;
- stores an answer only when the run completed, the citation check did not fail, and (unless switched on) no tool was used. Loading a skill or updating the plan does not count: neither fetches anything that could go stale;
- keys every entry by the harness's settings and model, so changing the prompt, tools or a rule can never serve an old answer;
- on the public server, keeps a separate cache per visitor.

The last three are this project's choices, informed by the risks above rather than taken from a source.

Checked end to end with the real model and real embeddings on 2026-12-08: the same question in different letter case was answered from the cache with no model call; a rewording scored 96% and was answered from the cache; the same question about the monthly plan instead of the annual one scored 91%, fell below the floor, and got a fresh, correct answer.

## What running against a real model changed

The scripted runs passed long before a real model was connected. Five things only showed up with one, and each changed the harness:

1. **Compaction made the model repeat itself.** With the oldest messages gone, the model no longer knew which tools it had already called, and looped until the turn limit. The note left behind now lists each removed tool call in one line.
2. **A plan reminder added to every request broke two things at once.** It changed an earlier message from the provider's point of view, so the prompt cache missed on every turn and hidden reasoning from earlier turns was rejected. The plan is now kept in view by the plan tool's own result and by the compaction note. The history only ever grows.
3. **"Ask for approval before writing" made the model stop and ask in its reply.** The permission gate is the approval. The instruction file now says to make the change and let the harness ask, and the plan tool's description says when to use it. With those two sentences changed, the real model's run matched the scripted one step for step. On a later run it skipped the plan and went straight to the fix, which is the point of practice 1 below: the plan is a prompt, so it can be skipped; the permission and the finish check are enforced, so they held.
4. **Failing tests passed the finish check.** The check asked for the tests only after a change. The model ran them first, saw them fail, proposed a fix without making it, and was accepted. A required tool whose latest run failed now counts as not passed.
5. **Loading a skill stopped answers being cached.** The model reads the citing skill before it answers, and the cache refused any answer that had used a tool. Skills and plan updates are now exempt.

The check that found these is `backend/scripts/live_check.py`. It costs well under a cent to run.

## Practices worth copying

1. Enforce what must hold with the harness (a rule, a hook, a sandbox), not with a sentence in the prompt [18].
2. Keep the prefix stable and watch the cache hit rate like uptime [35][72].
3. Give the agent a check it can run, and do not let it stop until the check passes [15][18][47].
4. Load little up front and find the rest when needed: instruction files first, search and skills on demand [27][25].
5. Keep tool output small in the context and recoverable outside it [7][70][73].
6. Keep errors in the context [72].
7. Prefer one agent with a good record of its work before adding sub-agents; they multiply tokens and hide decisions from each other [31][53a].
8. Re-test each harness part when the model changes [30].

## What Harness Builder does not do

- Run commands, so it has no sandbox to draw.
- Running sub-agents at the same time, sub-agents that start sub-agents, and a separate evaluator.
- Checkpoints and rewinding files.
- A model-written summary at compaction. Its note is a record of the tool calls that were removed.
- Running read-only tools in parallel.
- Hooks on events other than tool calls and finishing.

## Sources

Read on 2026-12-08. Dates are the pages' own where they give one.

Claude Code and Anthropic
- [2] https://code.claude.com/docs/en/agent-sdk/agent-loop
- [3] https://code.claude.com/docs/en/memory
- [4] https://code.claude.com/docs/en/context-window
- [5] https://code.claude.com/docs/en/model-config
- [6] https://code.claude.com/docs/en/prompt-caching
- [7] https://code.claude.com/docs/en/tools-reference
- [8] https://code.claude.com/docs/en/mcp
- [9] https://code.claude.com/docs/en/skills
- [10] https://code.claude.com/docs/en/sub-agents
- [11] https://code.claude.com/docs/en/permissions
- [12] https://code.claude.com/docs/en/permission-modes
- [13] https://code.claude.com/docs/en/agent-sdk/permissions
- [15] https://code.claude.com/docs/en/hooks
- [16] https://code.claude.com/docs/en/sandboxing
- [17] https://code.claude.com/docs/en/checkpointing
- [18] https://code.claude.com/docs/en/best-practices
- [22] https://code.claude.com/docs/en/agent-sdk/todo-tracking
- [25] https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview
- [26] https://www.anthropic.com/engineering/building-effective-agents (December 2024)
- [27] https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents (September 2025)
- [29] https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents (November 2025)
- [30] https://www.anthropic.com/engineering/harness-design-long-running-apps (March 2026)
- [31] https://www.anthropic.com/engineering/multi-agent-research-system (June 2025)
- [34] https://claude.com/blog/building-agents-with-the-claude-agent-sdk (September 2025)
- [35] https://claude.com/blog/lessons-from-building-claude-code-prompt-caching-is-everything (April 2026)

OpenAI
- [33] https://openai.com/index/unrolling-the-codex-agent-loop/ (January 2026)
- [34b] https://openai.com/index/harness-engineering/ (February 2026)
- [36] https://learn.chatgpt.com/docs/agent-configuration/agents-md
- [37] https://learn.chatgpt.com/docs/agent-approvals-security
- [38] https://learn.chatgpt.com/docs/sandboxing
- [39] https://learn.chatgpt.com/docs/config-file/config-reference
- [40] https://raw.githubusercontent.com/openai/codex/main/codex-rs/protocol/src/prompts/base_instructions/default.md
- [41] https://developers.openai.com/api/docs/guides/tools-apply-patch
- [42] https://raw.githubusercontent.com/openai/codex/main/codex-rs/protocol/src/plan_tool.rs
- [43] https://learn.chatgpt.com/docs/agent-configuration/subagents
- [44] https://developers.openai.com/cookbook/examples/gpt-5/codex_prompting_guide
- [45] https://learn.chatgpt.com/docs/build-skills
- [46] https://learn.chatgpt.com/docs/hooks
- [49] https://openai.github.io/openai-agents-python/

Others
- [47] https://aider.chat/docs/usage/lint-test.html and https://aider.chat/docs/git.html
- [48] https://aider.chat/docs/repomap.html and https://aider.chat/docs/usage/caching.html
- [50] https://docs.devin.ai/cli/extensibility/rules.md
- [51] https://docs.devin.ai/cli/reference/permissions.md
- [52] https://docs.devin.ai/cli/subagents.md
- [53a] https://cognition.com/blog/dont-build-multi-agents (June 2025)
- [53b] https://cognition.com/blog/multi-agents-working (April 2026)
- [54] https://docs.openhands.dev/sdk/arch/condenser
- [55] https://docs.openhands.dev/sdk/arch/events
- [56] https://docs.openhands.dev/sdk/guides/security.md
- [57] https://docs.openhands.dev/sdk/arch/workspace.md
- [58] https://ampcode.com/docs/customize/agents-md
- [59] https://ampcode.com/docs/models-and-subagents
- [60] https://ampcode.com/news/handoff (October 2025)
- [62] https://geminicli.com/docs/cli/gemini-md
- [63] https://geminicli.com/docs/cli/sandbox
- [64] https://geminicli.com/docs/reference/policy-engine
- [65] https://geminicli.com/docs/cli/checkpointing
- [66] https://geminicli.com/docs/reference/tools
- [67] https://geminicli.com/docs/core/subagents
- [68] https://geminicli.com/docs/reference/configuration
- [69] https://docs.langchain.com/oss/python/deepagents/harness
- [70] https://docs.langchain.com/oss/python/deepagents/context-engineering
- [71] https://www.langchain.com/blog/deep-agents (July 2025)
- [72] https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus (July 2025)
- [73] https://cursor.com/blog/dynamic-context-discovery (January 2026)
- [74] https://cursor.com/blog/codex-model-harness (December 2025)

Caching
- [75] https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- [76] https://developers.openai.com/api/docs/guides/prompt-caching
- [77] https://docs.digitalocean.com/products/managed-agents/action-gateway/concepts/tool-result-caching/ (December 2026)
- [78] https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentcost04-bp03.html
- [79] https://developers.cloudflare.com/ai-gateway/features/caching/
- [80] https://docs.litellm.ai/docs/proxy/caching_semantic
- [81] https://portkey.ai/docs/product/ai-gateway/cache-simple-and-semantic
- [82] https://redis.io/docs/latest/operate/rc/langcache/create-service/
- [83] https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/semantic-caching-best-practices.html
- [84] https://learn.microsoft.com/en-us/azure/api-management/llm-semantic-cache-lookup-policy
- [85] https://www.infoq.com/articles/reducing-false-positives-retrieval-augmented-generation (November 2025)
- [86] https://redis.io/blog/whats-the-best-embedding-model-for-semantic-caching/
