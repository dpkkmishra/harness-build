import { ShieldQuestion } from "lucide-react";
import { useEffect, useState } from "react";
import type { PermissionRequested } from "@/generated/harness-builder";
import { permissionQuestion } from "@/lib/describe";
import { respond } from "@/lib/store";
import { Button, Code } from "./ui/controls";
export function PermissionCard({
  request,
  deadline,
  agent,
}: {
  request: PermissionRequested;
  deadline: number;
  agent?: string;
}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, []);
  const heading = `${agent ?? "The harness"} is asking`;
  return (
    <section className="permission-card" aria-label={heading}>
      <h3>
        <ShieldQuestion size={17} />
        {heading}
      </h3>
      <p>{permissionQuestion(request.tool_name)}</p>
      <Code value={request.input} />
      <div className="actions">
        <Button className="primary" onClick={() => respond(true)}>
          Allow
        </Button>
        <Button onClick={() => respond(false)}>Refuse</Button>
      </div>
      <small>
        Counts as no in {Math.max(0, Math.ceil((deadline - now) / 1000))}{" "}
        seconds
      </small>
    </section>
  );
}
