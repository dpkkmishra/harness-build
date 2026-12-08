import { createContext, useContext } from "react";
import type { HarnessDefinition } from "@/generated/harness-builder";
import { fieldAt } from "@/lib/checks";
import { editField, useWorkbench } from "@/lib/store";

export const DefinitionContext = createContext<HarnessDefinition | null>(null);
export function useDefinition() {
  const definition = useContext(DefinitionContext);
  if (!definition) throw Error("Editor field outside the harness editor");
  return definition;
}
type FieldProps = { path: string; label: string };
export function Field({
  path,
  label,
  kind = "text",
  list,
  count = false,
  nullable = false,
  rows,
}: FieldProps & {
  kind?: "text" | "textarea" | "number" | "terms" | "score" | "percent";
  list?: string;
  rows?: number;
  count?: boolean;
  nullable?: boolean;
}) {
  const { value, shape } = fieldAt(useDefinition(), path);
  const rejected = useWorkbench((state) => state.rejected[path]);
  const problem = useWorkbench((state) =>
    state.problems.find((item) => item.path === path),
  );
  const text =
    rejected?.text ??
    (Array.isArray(value) ? value.join("\n") : String(value ?? ""));
  const id = `field-${path}`;
  const slider = kind === "score" || kind === "percent";
  function change(text: string) {
    let next: unknown = text;
    if (kind === "number" || slider)
      next = text.trim() ? Number(text) : Number.NaN;
    if (kind === "terms") next = text.length ? text.split("\n") : [];
    if (nullable && !text) next = null;
    editField(path, next, text);
  }
  // Native maxlength truncates pasted text before change fires. Keep the attempted
  // value visible so the visitor can shorten it without losing the current setting.
  function interceptLength(
    input: HTMLInputElement | HTMLTextAreaElement,
    insert: string,
  ) {
    if (
      shape.maxLength === undefined ||
      input.selectionStart === null ||
      input.selectionEnd === null
    )
      return false;
    const next =
      text.slice(0, input.selectionStart) +
      insert +
      text.slice(input.selectionEnd);
    if (next.length <= shape.maxLength) return false;
    change(next);
    return true;
  }
  const props = {
    id,
    value: text,
    "aria-invalid": Boolean(rejected || problem),
    "aria-describedby": rejected
      ? `${id}-error`
      : problem
        ? `problem-${path}`
        : undefined,
    maxLength: shape.maxLength,
    onPaste: (
      event: React.ClipboardEvent<HTMLInputElement | HTMLTextAreaElement>,
    ) => {
      if (
        interceptLength(
          event.currentTarget,
          event.clipboardData.getData("text"),
        )
      )
        event.preventDefault();
    },
    onBeforeInput: (
      event: React.InputEvent<HTMLInputElement | HTMLTextAreaElement>,
    ) => {
      if (event.data && interceptLength(event.currentTarget, event.data))
        event.preventDefault();
    },
    onChange: (
      event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
    ) => change(event.target.value),
  };
  return (
    <div className="editor-field">
      <label htmlFor={id}>
        {label}
        {slider && (
          <span>
            {kind === "percent"
              ? `${Math.round(Number(value) * 100)}%`
              : Number(value).toFixed(2)}
          </span>
        )}
      </label>
      {kind === "textarea" || kind === "terms" ? (
        <textarea {...props} rows={rows ?? (kind === "terms" ? 3 : 4)} />
      ) : (
        <input
          {...props}
          list={list}
          type={slider ? "range" : kind === "number" ? "number" : "text"}
          min={shape.minimum}
          max={shape.maximum}
          step={slider ? 0.01 : undefined}
        />
      )}
      {count && (
        <small>
          {Array.from(text).length} / {shape.maxLength} characters
        </small>
      )}
      {rejected && (
        <small className="field-error" id={`${id}-error`}>
          {rejected.message}
        </small>
      )}
    </div>
  );
}
export function Toggle({ path, label }: FieldProps) {
  const { value } = fieldAt(useDefinition(), path);
  return (
    <label className="editor-check">
      <input
        type="checkbox"
        role="switch"
        aria-checked={value === true}
        checked={value === true}
        onChange={(event) => editField(path, event.target.checked)}
      />
      {label}
    </label>
  );
}
export function Choice({
  path,
  label,
  options,
  segmented = false,
}: FieldProps & { options: Record<string, string>; segmented?: boolean }) {
  const { value } = fieldAt(useDefinition(), path);
  if (segmented)
    return (
      <fieldset className="editor-field">
        <legend>{label}</legend>
        <div className="segments">
          {Object.entries(options).map(([key, title]) => (
            <label key={key}>
              <input
                type="radio"
                name={path}
                checked={value === key}
                onChange={() => editField(path, key)}
              />
              {title}
            </label>
          ))}
        </div>
      </fieldset>
    );
  return (
    <div className="editor-field">
      <label htmlFor={`field-${path}`}>{label}</label>
      <select
        id={`field-${path}`}
        value={String(value)}
        onChange={(event) => editField(path, event.target.value)}
      >
        {Object.entries(options).map(([key, title]) => (
          <option key={key} value={key}>
            {title}
          </option>
        ))}
      </select>
    </div>
  );
}
