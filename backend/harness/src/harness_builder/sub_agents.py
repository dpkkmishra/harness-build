"""The delegation tool's contract, child definition and report."""

from collections.abc import Mapping, Sequence

from .definition import HarnessDefinition, LoopConfig, SubAgent
from .events import RunFinished
from .messages import ModelResponse, ToolResultBlock
from .models import ModelRequest, ScriptedModel
from .tools import ToolCall, ToolError, ToolSpec


def delegate_spec(agents: Sequence[SubAgent]) -> ToolSpec:
    return ToolSpec(
        name="delegate",
        kind="agent",
        description=(
            "Hand a self-contained task to a sub-agent. It starts with an empty context: "
            "it sees none of this conversation, only the task you write. It returns one final "
            "message. Put everything it needs into the task.\nSub-agents:\n"
            + "\n".join(f"- {agent.name}: {agent.description}" for agent in agents)
        ),
        input_schema={
            "type": "object",
            "properties": {
                "agent": {"type": "string", "enum": [agent.name for agent in agents]},
                "task": {"type": "string", "minLength": 1, "maxLength": 4000},
            },
            "required": ["agent", "task"],
            "additionalProperties": False,
        },
    )


def sub_agent_notice(name: str) -> str:
    """The sentence every sub-agent's system prompt ends with."""
    return (
        f"You are the sub-agent {name}. Another agent gave you one task. "
        "Your final message is the only thing it receives: make it a complete, short report."
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def prepare_child(
    caller: HarnessDefinition, call: ToolCall, runs: int, tokens_used: int
) -> tuple[HarnessDefinition, str]:
    config = caller.sub_agents
    agent = config.find(call.input.get("agent"))
    if agent is None:
        names = ", ".join(a.name for a in config.offered)
        raise ToolError(f"Unknown sub-agent. Offered sub-agents: {names}.")
    task = call.input.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ToolError("Give the sub-agent a task in words.")
    if len(task) > 4000:
        raise ToolError("The task is too long: at most 4,000 characters.")
    if call.input.keys() - {"agent", "task"}:
        raise ToolError("Only agent and task may be given to delegate.")
    if runs >= config.max_runs:
        allowed = _count(config.max_runs, "sub-agent run")
        raise ToolError(f"Not run: this harness allows {allowed} per question.")
    budget = caller.loop.token_budget
    if budget is not None:
        budget -= tokens_used
        if budget <= 0:
            raise ToolError("Not run: the token budget for this question is used up.")
    prompt = sub_agent_notice(agent.name)
    child = HarnessDefinition(
        id=caller.id,
        name=agent.name,
        context=caller.context.model_copy(
            update={
                "system_prompt": f"{agent.system_prompt}\n\n{prompt}"
                if agent.system_prompt
                else prompt,
                "instruction_files": [],
            }
        ),
        model=caller.model,
        permissions=caller.permissions,
        tools=caller.tools.model_copy(update={"enabled": agent.tools}),
        loop=LoopConfig(max_turns=agent.max_turns, token_budget=budget),
    )
    return child, task


def report(call: ToolCall, child: HarnessDefinition, end: RunFinished) -> ToolResultBlock:
    prefix = f"The sub-agent {child.name}"
    if end.status == "completed":
        if end.answer.strip():
            return ToolResultBlock(tool_use_id=call.id, content=end.answer)
        text = f"{prefix} finished without a report."
    else:
        reason = {
            "max_turns": f"it reached its limit of {_count(child.loop.max_turns, 'turn')}",
            "token_budget": "the token budget for this question ran out",
            "model_error": "the model call failed",
            "refused": "the model refused the task",
            "max_output_tokens": "its reply was cut off",
            "unknown_tool": "it asked for a tool it does not have",
        }[end.status]
        text = f"{prefix} stopped before it finished: {reason}."
        if end.answer.strip():
            text += f" Its last message: {end.answer}"
    return ToolResultBlock(tool_use_id=call.id, content=text, is_error=True)


class ScriptedCast:
    """A script for the main loop and one for each sub-agent.

    One shared script breaks as soon as a limit changes: a sub-agent that stops a
    turn early leaves its next line to be spoken by its caller. Each request goes
    to the script of the sub-agent whose notice ends its system prompt.
    """

    name = ScriptedModel.name

    def __init__(self, lead: ScriptedModel, sub_agents: Mapping[str, ScriptedModel]) -> None:
        self.lead = lead
        self.sub_agents = dict(sub_agents)

    async def complete(self, request: ModelRequest) -> ModelResponse:
        """Answer from the script of whoever is asking."""
        for name, model in self.sub_agents.items():
            if request.system.endswith(sub_agent_notice(name)):
                return await model.complete(request)
        return await self.lead.complete(request)
