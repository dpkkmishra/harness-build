import { Check, Circle, CircleDot } from "lucide-react";
import type { PlanStep } from "@/generated/harness-builder";

const statuses = {
  completed: { icon: Check, label: "Done" },
  in_progress: { icon: CircleDot, label: "In progress" },
  pending: { icon: Circle, label: "To do" },
};

export function PlanChecklist({ steps }: { steps: PlanStep[] }) {
  if (!steps.length) return null;
  return (
    <section className="plan-checklist" aria-label="Plan">
      <h4>Plan</h4>
      <ul>
        {Array.from(steps.entries(), ([index, { step, status }]) => {
          const { icon: Icon, label } = statuses[status];
          return (
            <li key={`${index}-${step}`}>
              <Icon size={14} aria-hidden="true" />
              <span>{step}</span>
              <small>{label}</small>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
