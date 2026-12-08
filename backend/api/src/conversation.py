"""Live conversation state owned by one WebSocket connection."""

from dataclasses import dataclass, field

from harness_builder import (
    AnswerCache,
    Harness,
    HarnessDefinition,
    Heard,
    Message,
    ModelAdapter,
    PermissionResolver,
    Retriever,
    Run,
    TextBlock,
    ToolUseBlock,
)
from harness_builder.demo import DemoWorkspace, demo_skills, demo_tools
from src.settings import Settings


def _capped(definition: HarnessDefinition, settings: Settings) -> HarnessDefinition:
    model = definition.model.model_copy(
        update={
            "max_output_tokens": min(
                definition.model.max_output_tokens, settings.live_max_output_tokens
            )
        }
    )
    budget = settings.live_token_budget
    loop = definition.loop.model_copy(
        update={
            "max_turns": min(definition.loop.max_turns, settings.live_max_turns),
            "token_budget": min(definition.loop.token_budget or budget, budget),
        }
    )
    offered = [
        agent.model_copy(update={"max_turns": min(agent.max_turns, settings.live_max_turns)})
        for agent in definition.sub_agents.offered
    ]
    agents = definition.sub_agents.model_copy(update={"offered": offered})
    return definition.model_copy(update={"model": model, "loop": loop, "sub_agents": agents})


@dataclass
class Conversation:
    """Keep a definition, its sandbox and the last resumable exchange together."""

    definition: HarnessDefinition | None = None
    workspace: DemoWorkspace = field(default_factory=DemoWorkspace)
    history: list[Message] = field(default_factory=list)
    tokens: int = 0

    def begin(
        self,
        definition: HarnessDefinition,
        question: str,
        settings: Settings,
        model: ModelAdapter,
        resolver: PermissionResolver,
        *,
        retriever: Retriever,
        answer_cache: AnswerCache | None = None,
        heard: Heard | None = None,
    ) -> Run:
        """Start an admitted question with the current history and server caps."""
        return Harness(
            _capped(definition, settings),
            model=model,
            tools=demo_tools(self.workspace),
            instructions=self.workspace,
            skills=demo_skills(),
            retriever=retriever,
            answer_cache=answer_cache,
            permission_resolver=resolver,
        ).begin(question, history=self.history, heard=heard)

    def finish(self, run: Run) -> None:
        """Remember a finished exchange when it ended with a reply the visitor could read."""
        if run.status not in ("completed", "max_output_tokens"):
            # A refused request must not be sent again, and every other ending
            # leaves a tool call without its result or no reply at all.
            return
        messages = run.messages
        last = messages[-1]
        if last.role != "assistant" or any(isinstance(b, ToolUseBlock) for b in last.content):
            return
        # Hidden reasoning alone is not a reply, and may not be accepted as one.
        if any(isinstance(b, TextBlock) and b.text.strip() for b in last.content):
            # Project files are loaded afresh on the next question. A provider
            # signature from this exchange can be tied to an obsolete system prompt.
            self.history = (
                [m.without_provider_blocks() for m in messages] if run.instructions else messages
            )
