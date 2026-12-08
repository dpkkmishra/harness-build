import type {
  Catalog,
  HarnessDefinition,
  HookOutput,
} from "@/generated/harness-builder";
import { num, percentage } from "@/lib/describe";
import { hookSlot, type NodeId } from "@/lib/graph";
import { Code } from "./ui/controls";
export function hookSettings(h: HookOutput) {
  if (h.type === "log") return h.message;
  if (h.type === "block")
    return `${h.field ?? "Input"} matches ${h.pattern}. ${h.message}`;
  return `Replace ${[...h.terms, ...h.detect].join(", ")} with ${h.replacement}`;
}
export function Settings({
  id,
  d,
  catalog,
}: {
  id: NodeId;
  d: HarnessDefinition;
  catalog: Catalog;
}) {
  const ctx = d.context;
  switch (id) {
    case "build_context":
      return (
        <>
          <h4>System prompt</h4>
          <Code value={ctx.system_prompt} />
        </>
      );
    case "compaction":
      return (
        <p>
          Compaction{" "}
          {ctx.compaction.enabled
            ? `over ${num(ctx.compaction.trigger_tokens)} tokens. Keep the last ${ctx.compaction.keep_last_messages} messages${ctx.compaction.keep_question ? " and the question" : ""}.`
            : "is off."}
        </p>
      );
    case "truncate_result":
      return (
        <p>
          Result truncation{" "}
          {ctx.truncation.enabled
            ? `over ${num(ctx.truncation.max_result_chars)} characters.`
            : "is off."}
        </p>
      );
    case "call_model":
      return (
        <dl>
          <dt>Adapter</dt>
          <dd>{d.model.adapter}</dd>
          <dt>Output limit</dt>
          <dd>{num(d.model.max_output_tokens)} tokens</dd>
        </dl>
      );
    case "retrieve": {
      const search = d.retrieval;
      return (
        <>
          <p>Search the handbook using {search.mode} search.</p>
          <p>
            {search.rewrite
              ? "Also search for keywords from the question."
              : "Search only for the original question."}
          </p>
          <p>Consider up to {search.top_k} passages per search.</p>
          <p>
            {search.rerank
              ? "Rank the matches again before choosing sources."
              : "Keep the original ranking."}
          </p>
          <p>
            Keep up to {search.keep} sources with a score of at least{" "}
            {percentage(search.min_score)}.
          </p>
        </>
      );
    }
    case "cache":
      return (
        <p>
          {d.cache.match === "exact"
            ? "Match the same question only."
            : `Match by meaning at ${percentage(d.cache.min_similarity)} similarity or higher.`}{" "}
          Keep answers for {d.cache.ttl_seconds} seconds.
        </p>
      );
    case "check_answer":
      return (
        <>
          <p>
            {d.retrieval.require_citations
              ? "The answer must cite its sources."
              : "Citations are optional."}
          </p>
          {d.finish.require_plan_done && <p>The plan must be finished.</p>}
          {d.finish.require_tools.length > 0 && (
            <p>Must have passed: {d.finish.require_tools.join(", ")}.</p>
          )}
          {d.retrieval.enabled && d.retrieval.require_citations && (
            <p>
              {d.retrieval.on_ungrounded === "retry"
                ? "Send an answer with a missing or unknown citation back once."
                : "Flag an answer with a missing or unknown citation."}
            </p>
          )}
        </>
      );
    case "listen":
      return (
        <p>
          Ask the caller to repeat speech below{" "}
          {percentage(d.voice.min_confidence)} confidence.
        </p>
      );
    case "speak":
      return (
        <>
          <p>
            {d.voice.filler
              ? `While checking, say “${d.voice.filler}”`
              : "Stay quiet while checking."}
          </p>
          <p>
            Speak up to {d.voice.max_spoken_chars} characters of the answer.
          </p>
        </>
      );
    case "sub_agent":
      return d.sub_agents.offered.map((agent) => (
        <section key={agent.name}>
          <h4>{agent.name}</h4>
          <p>{agent.description}</p>
          <dl>
            <dt>Tools</dt>
            <dd>{agent.tools.join(", ") || "None"}</dd>
            <dt>Turn limit</dt>
            <dd>{agent.max_turns}</dd>
          </dl>
        </section>
      ));
    case "run_tool": {
      const groups = new Map<string, Catalog["tools"]>();
      for (const name of d.tools.enabled) {
        const tool = catalog.tools.find((item) => item.name === name);
        if (!tool) continue;
        const heading = {
          function: "Functions",
          api: `API actions (${tool.source})`,
          mcp: `MCP tools (${tool.source})`,
          skill: "Skill tools",
          plan: "Plan tools",
          agent: "Sub-agent tools",
        }[tool.kind];
        const group = groups.get(heading) ?? [];
        group.push(tool);
        groups.set(heading, group);
      }
      return Array.from(groups, ([heading, tools]) => (
        <section key={heading}>
          <h4>{heading}</h4>
          <ul className="tool-list">
            {tools.map((tool) => (
              <li key={tool.name}>
                <strong>{tool.name}</strong>
                <small>{tool.description}</small>
              </li>
            ))}
          </ul>
        </section>
      ));
    }
    case "route_tool":
      return (
        <p>
          Unknown tool calls{" "}
          {d.tools.on_unknown_tool === "stop"
            ? "stop the run"
            : "return an error result"}
          .
        </p>
      );
    case "permission_gate":
      return (
        <>
          <p>
            Default decision <strong>{d.permissions.default}</strong>
          </p>
          {d.permissions.rules.length ? (
            <table>
              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Match</th>
                  <th>Decision</th>
                </tr>
              </thead>
              <tbody>
                {Array.from(d.permissions.rules.entries()).map(([i, r]) => (
                  <tr key={`${i}-${r.tool}`}>
                    <td>{i}</td>
                    <td>
                      {r.tool}
                      {r.field && (
                        <small>
                          {r.field}: {r.pattern}
                        </small>
                      )}
                    </td>
                    <td>{r.decision}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>No permission rules.</p>
          )}
        </>
      );
    case "loop_control":
      return (
        <dl>
          <dt>Turn limit</dt>
          <dd>{d.loop.max_turns}</dd>
          <dt>Token budget</dt>
          <dd>
            {d.loop.token_budget === null
              ? "Unlimited"
              : num(d.loop.token_budget)}
          </dd>
        </dl>
      );
    case "hook_before":
    case "hook_after":
      return (
        <HookTable hooks={d.tools.hooks.filter((h) => hookSlot(h) === id)} />
      );
    case "question":
      return <p>The selected scripted question starts the run.</p>;
    case "answer":
      return <p>The harness returns its final answer and usage here.</p>;
  }
}
function HookTable({ hooks }: { hooks: HookOutput[] }) {
  return hooks.length ? (
    <table>
      <thead>
        <tr>
          <th>Hook</th>
          <th>Tool and settings</th>
        </tr>
      </thead>
      <tbody>
        {Array.from(hooks.entries()).map(([i, h]) => (
          <tr key={`${i}-${h.type}`}>
            <td>
              {h.type}
              <small>
                {hookSlot(h) === "hook_before" ? "Before tool" : "After tool"}
              </small>
            </td>
            <td>
              {h.tool}
              <small>{hookSettings(h)}</small>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  ) : (
    <p>No hooks configured.</p>
  );
}
