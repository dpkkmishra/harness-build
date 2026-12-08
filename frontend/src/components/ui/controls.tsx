import { Tabs } from "radix-ui";
import { type ButtonHTMLAttributes, type ReactNode, useState } from "react";
export function Button({
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className={`btn ${className}`} {...props} />;
}
export function IconButton({
  label,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  label: string;
  children: ReactNode;
}) {
  return (
    <Button
      aria-label={label}
      title={label}
      {...props}
      className={`icon-btn ${props.className ?? ""}`}
    >
      {children}
    </Button>
  );
}
export function Chip({
  tone = "neutral",
  children,
}: {
  tone?: string;
  children: ReactNode;
}) {
  return <span className={`chip ${tone}`}>{children}</span>;
}
export function Code({ value, limit }: { value: unknown; limit?: number }) {
  const [expanded, setExpanded] = useState(false);
  const body =
    typeof value === "string" ? value : (JSON.stringify(value, null, 2) ?? "");
  return (
    <>
      <pre className="code">
        <code>{limit && !expanded ? body.slice(0, limit) : body}</code>
      </pre>
      {limit && body.length > limit && !expanded ? (
        <Button onClick={() => setExpanded(true)}>Show all</Button>
      ) : null}
    </>
  );
}
export function TabList({
  label,
  items,
}: {
  label: string;
  items: readonly (readonly [string, string])[];
}) {
  return (
    <Tabs.List aria-label={label} className="tab-list">
      {items.map(([value, name]) => (
        <Tabs.Trigger key={value} value={value}>
          {name}
        </Tabs.Trigger>
      ))}
    </Tabs.List>
  );
}
