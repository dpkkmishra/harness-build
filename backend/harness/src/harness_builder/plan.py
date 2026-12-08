"""A plan the model keeps up to date, and the harness keeps in front of it.

The plan is never slipped into a request behind the conversation's back: that
would change earlier messages from the provider's point of view, which breaks
the prompt cache and invalidates the model's reasoning. Instead every update's
result restates the whole plan (so the latest state is always recent, and the
history stays append-only), and a compaction carries the plan in its note.
"""

from typing import Literal

from pydantic import Field, ValidationError, field_validator

from ._model import Model
from .tools import ToolCall, ToolError, ToolSpec

_MARKS = {"completed": "[x]", "in_progress": "[>]", "pending": "[ ]"}


class PlanConfig(Model):
    enabled: bool = False
    max_steps: int = Field(default=12, ge=1, le=30)


class PlanStep(Model):
    step: str = Field(min_length=1, max_length=200)
    status: Literal["pending", "in_progress", "completed"]

    @field_validator("step")
    @classmethod
    def _nonblank(cls, step: str) -> str:
        if not step.strip():
            raise ValueError("A plan step must contain text.")
        return step


class _Update(Model):
    steps: list[PlanStep] = Field(max_length=30)


class PlanTool:
    def __init__(self, config: PlanConfig) -> None:
        self.config = config
        self.steps: list[PlanStep] = []
        schema = _Update.model_json_schema()
        schema["properties"]["steps"]["maxItems"] = config.max_steps
        self.spec = ToolSpec(
            name="update_plan",
            kind="plan",
            description=(
                "Keep a short plan for any task that takes more than one step. Call this "
                "before you start and again each time a step is finished. Send the whole "
                "plan every time, with at most one step in_progress."
            ),
            input_schema=schema,
        )

    async def run(self, call: ToolCall) -> str:
        raw = call.input.get("steps")
        if isinstance(raw, list) and len(raw) > self.config.max_steps:
            raise ToolError(f"The plan allows at most {self.config.max_steps} steps.")
        try:
            steps = _Update.model_validate(call.input).steps
        except ValidationError as exc:
            error = exc.errors(include_input=False)[0]
            location = ".".join(map(str, error["loc"]))
            raise ToolError(f"Invalid plan at {location}: {error['msg']}") from exc
        if sum(s.status == "in_progress" for s in steps) > 1:
            raise ToolError("Only one step may be in_progress.")
        self.steps = steps
        done = sum(s.status == "completed" for s in steps)
        # Restating the plan here keeps its latest state near the end of the conversation.
        return "\n".join([f"Plan updated: {done} of {len(steps)} steps completed.", *self.lines()])

    def lines(self) -> list[str]:
        """One line per step, marked done, in progress or to do."""
        # One line each, whatever the step holds: a compaction note is read line by line.
        return [f"{_MARKS[s.status]} {' '.join(s.step.split())}" for s in self.steps]

    def unfinished(self) -> bool:
        """Whether any step is still to be done."""
        return any(s.status != "completed" for s in self.steps)
