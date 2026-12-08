import type { HookOutput, PermissionRule } from "@/generated/harness-builder";
import { fieldAt } from "@/lib/checks";
import { type ListPath, newHook } from "@/lib/draft";
import { editField, editList } from "@/lib/store";
import { Button } from "../ui/controls";
import { Choice, Field, useDefinition } from "./Fields";

const decisions = { allow: "Allow", ask: "Ask", deny: "Refuse" };
const hookNames = { log: "Log", block: "Block", redact: "Redact" };
function HookFields({ hook, path }: { hook: HookOutput; path: string }) {
  return (
    <>
      <label className="editor-field">
        Type
        <select
          value={hook.type}
          onChange={(event) =>
            editField(path, newHook(event.target.value as HookOutput["type"]))
          }
        >
          {Object.entries(hookNames).map(([type, name]) => (
            <option value={type} key={type}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <Field path={`${path}.tool`} label="Tool" list="hook-tools" />
      {hook.type === "log" && (
        <Choice
          path={`${path}.when`}
          label="When"
          options={{ before_tool: "Before tool", after_tool: "After tool" }}
        />
      )}
      {hook.type === "block" && (
        <>
          <Field
            path={`${path}.field`}
            label="Input field (optional)"
            nullable
          />
          <Field path={`${path}.pattern`} label="Pattern" />
        </>
      )}
      {hook.type !== "redact" ? (
        <Field path={`${path}.message`} label="Message" />
      ) : (
        <>
          <Field
            path={`${path}.terms`}
            label="Terms (one per line)"
            kind="terms"
          />
          <fieldset>
            <legend>Detectors</legend>
            {(["email", "secret_key"] as const).map((key) => (
              <label key={key} className="editor-check">
                <input
                  type="checkbox"
                  checked={hook.detect.includes(key)}
                  onChange={(event) =>
                    editField(
                      `${path}.detect`,
                      event.target.checked
                        ? [...hook.detect, key]
                        : hook.detect.filter((item) => item !== key),
                    )
                  }
                />
                {key === "email" ? "Email" : "Secret key"}
              </label>
            ))}
          </fieldset>
          <Field path={`${path}.replacement`} label="Replacement" />
        </>
      )}
    </>
  );
}
function RuleFields({ path }: { path: string }) {
  return (
    <>
      <Field path={`${path}.tool`} label="Tool" list="rule-tools" />
      <Choice path={`${path}.decision`} label="Decision" options={decisions} />
      <fieldset>
        <legend>Only when (optional)</legend>
        <Field label="Input field" path={`${path}.field`} nullable />
        <Field label="Pattern" path={`${path}.pattern`} nullable />
      </fieldset>
    </>
  );
}
export function RulesAndHooks({
  path,
}: {
  path: Extract<ListPath, "permissions.rules" | "tools.hooks">;
}) {
  const definition = useDefinition();
  const rules = path === "permissions.rules";
  const noun = rules ? "rule" : "hook";
  const items: readonly (HookOutput | PermissionRule)[] = rules
    ? definition.permissions.rules
    : definition.tools.hooks;
  return (
    <>
      {rules && (
        <>
          <Choice
            path="permissions.default"
            label="Default decision"
            options={decisions}
            segmented
          />
          <p>The strictest matching rule wins.</p>
        </>
      )}
      <datalist id={`${noun}-tools`}>
        {["*", ...definition.tools.enabled].map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      {Array.from(items.entries(), ([index, item]) => {
        const prefix = `${path}.${index}`;
        const title = (rules ? "Rule " : "Hook ") + (index + 1);
        return (
          <fieldset className="list-item" key={prefix}>
            <legend>{title}</legend>
            {"type" in item ? (
              <HookFields hook={item} path={prefix} />
            ) : (
              <RuleFields path={prefix} />
            )}
            <div className="editor-actions">
              <Button
                disabled={index === 0}
                onClick={() => editList(path, "up", index)}
              >
                Move up
              </Button>
              <Button
                disabled={index === items.length - 1}
                onClick={() => editList(path, "down", index)}
              >
                Move down
              </Button>
              <Button onClick={() => editList(path, "remove", index)}>
                Remove
              </Button>
            </div>
          </fieldset>
        );
      })}
      <Button
        disabled={
          items.length >= (fieldAt(definition, path).shape.maxItems ?? Infinity)
        }
        onClick={() => editList(path, "add")}
      >
        Add {noun}
      </Button>
    </>
  );
}
