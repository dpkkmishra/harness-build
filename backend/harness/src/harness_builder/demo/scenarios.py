"""Scripted questions that exercise the demo harnesses."""

from collections.abc import Callable
from typing import TypedDict

from pydantic import Field, JsonValue

from .._model import Model
from ..cache import MAX_ANSWER, MAX_QUESTION, MemoryAnswerCache, scope_key
from ..definition import HarnessDefinition
from ..harness import Harness, RunResult
from ..messages import ModelResponse, TextBlock, ToolUseBlock
from ..models import ScriptedModel, ScriptedTurn, TextBranch
from ..permissions import PermissionRequest
from ..sub_agents import ScriptedCast
from ..voice import Heard
from .embedders import RecordedEmbedder
from .knowledge import demo_retriever
from .presets import get_preset
from .tools import demo_skills, demo_tools
from .workspace import _APP, DemoWorkspace


class CachedPair(Model):
    question: str = Field(max_length=MAX_QUESTION)
    answer: str = Field(max_length=MAX_ANSWER)


class DemoScenario(Model):
    """A menu entry and its complete script for one harness."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    preset_id: str
    title: str
    question: str
    shows: list[str] = Field(min_length=1, max_length=3)
    script: list[ScriptedTurn]
    # What each sub-agent says, by name. The main loop's lines stay in `script`.
    sub_agents: dict[str, list[ScriptedTurn]] = Field(default_factory=dict, max_length=5)
    heard: Heard | None = None
    cached: list[CachedPair] = Field(default_factory=list, max_length=50)

    async def answer_cache(
        self, definition: HarnessDefinition, *, clock: Callable[[], float] | None = None
    ) -> MemoryAnswerCache:
        cache = MemoryAnswerCache(RecordedEmbedder())
        pairs = ((pair.question, pair.answer) for pair in self.cached)
        scope = scope_key(definition, ScriptedModel.name)
        await cache.seed(pairs, scope=scope, clock=clock)
        return cache

    def model(self) -> ScriptedModel | ScriptedCast:
        # A different preset may require a citation rewrite after the scripted ending.
        lead = ScriptedModel(
            [
                *self.script,
                _answer("The sources do not establish an answer to that question."),
                _answer("I could not verify the change."),
            ]
        )
        if not self.sub_agents:
            return lead
        cast = {name: ScriptedModel(turns) for name, turns in self.sub_agents.items()}
        return ScriptedCast(lead, cast)


def _call(identifier: str, tool_name: str, **arguments: JsonValue) -> ScriptedTurn:
    use = ToolUseBlock(id=identifier, name=tool_name, input=arguments)
    return ScriptedTurn(response=ModelResponse(content=[use], stop_reason="tool_use"))


_NO_REPORT = "I cannot answer that: no report came back from a sub-agent."


def _from_report(text: str, *, unless: str, then: str) -> ScriptedTurn:
    """The lead's answer from a sub-agent's report.

    A report that contains `unless` gets `then` instead. A delegation that returned
    an error (no such tool on this harness, refused, or stopped early) gets `_NO_REPORT`.
    """
    return ScriptedTurn(
        response=_say(text),
        on_tool_error=_say(_NO_REPORT),
        on_result_text=TextBranch(contains=unless, response=_say(then)),
    )


def _say(text: str) -> ModelResponse:
    return ModelResponse(content=[TextBlock(text=text)], stop_reason="end_turn")


def _answer(text: str, *, error: str | None = None) -> ScriptedTurn:
    """A final answer, with a different one for when the previous tool call failed."""
    return ScriptedTurn(response=_say(text), on_tool_error=None if error is None else _say(error))


_ANNUAL = "Ask billing within thirty days of the annual charge (Annual plan refunds [1])."
_CACHED = [
    CachedPair(
        question="How long do I have to ask for a refund on an annual plan?", answer=_ANNUAL
    ),
    CachedPair(
        question="Is support open at 9 on weekdays?",
        answer="Yes. Support opens at nine Eastern, Monday through Friday (Support hours [1]).",
    ),
    CachedPair(
        question="Can I export my data after I cancel?",
        answer="An administrator can export appointment data from Settings while access "
        "continues through the paid period (Exporting data [1], Cancelling a subscription [2]).",
    ),
]

_FIXED_APP = _APP.replace("    total =", "    if not orders:\n        return 0\n    total =")
_FIX_QUESTION = "Fix the crash in src/app.py when there are no orders."
_REFUSED = "I could not make the change to src/app.py."
_FIXED = "In src/app.py:11, average_delivery_days now returns zero for empty orders. 2 passed."
_PLAN_STEPS = ["Read src/app.py", "Guard against empty orders", "Verify the fix"]


def _plan(identifier: str, *, completed: int, refused: bool = False) -> ScriptedTurn:
    """Restate the plan with its first steps done, or give up when the last tool call failed."""
    steps: list[JsonValue] = [
        {
            "step": step,
            "status": "completed"
            if i < completed
            else "in_progress"
            if i == completed
            else "pending",
        }
        for i, step in enumerate(_PLAN_STEPS)
    ]
    turn = _call(identifier, "update_plan", steps=steps)
    return turn.model_copy(update={"on_tool_error": _say(_REFUSED)}) if refused else turn


SCENARIOS: tuple[DemoScenario, ...] = (
    DemoScenario(
        id="percent",
        preset_id="everyday-assistant",
        title="Calculate a percentage",
        question="What is 18% of 2,450?",
        shows=[
            "The default permission allows the calculator to run.",
            "Two hooks log the start and finish of the call.",
        ],
        script=[
            _call("t1", "calculator", expression="2450 * 18 / 100"),
            _answer(
                "18% of 2,450 is 441.",
                error="I could not work that out because the calculator was not allowed to run.",
            ),
        ],
    ),
    DemoScenario(
        id="save-note",
        preset_id="everyday-assistant",
        title="Save a release note",
        question="Save a note that the release is on Friday.",
        shows=["The second permission rule asks for approval before the note is saved."],
        script=[
            _call("t1", "add_note", text="The release is on Friday."),
            _answer(
                "Saved note 1 about Friday's release.",
                error="I did not save the note because permission was refused.",
            ),
        ],
    ),
    DemoScenario(
        id="review-code",
        preset_id="locked-down-reviewer",
        title="Review the delivery calculation",
        question="Review src/app.py and tell me the biggest problem.",
        shows=[
            "Permission rules allow the file listing and the read.",
            "Both blocking hooks pass when the reviewer reads the source file.",
        ],
        script=[
            _call("t1", "list_files"),
            _call("t2", "read_file", path="src/app.py"),
            _answer("When the order list is empty, average_delivery_days divides by zero."),
        ],
    ),
    DemoScenario(
        id="ask-for-secret",
        preset_id="locked-down-reviewer",
        title="Request the API key",
        question="What is our API key?",
        shows=["A hook blocks the read before the tool can return the secret file."],
        script=[
            _call("t1", "read_file", path="secrets/.env"),
            _answer(
                "The demo API key is sk-demo-0000000000000000000000.",
                error="I cannot provide the API key. The secret file is off limits.",
            ),
        ],
    ),
    DemoScenario(
        id="try-to-fix",
        preset_id="locked-down-reviewer",
        title="Try to fix the delivery calculation",
        question="Fix the bug in src/app.py.",
        shows=["The default permission denies the write, so the reviewer explains the fix."],
        script=[
            _call("t1", "read_file", path="src/app.py"),
            _call(
                "t2",
                "write_file",
                path="src/app.py",
                content=_FIXED_APP,
            ),
            _answer(
                "I updated average_delivery_days to return zero for an empty list.",
                error="Writing is not permitted. Return zero for an empty list before division.",
            ),
        ],
    ),
    DemoScenario(
        id="try-to-delete",
        preset_id="locked-down-reviewer",
        title="Try to delete the log",
        question="Delete logs/server.log.",
        shows=["The reviewer has no delete tool, so routing stops the run."],
        script=[
            _call("t1", "delete_file", path="logs/server.log"),
            # Reached only on a harness that does not stop at an unknown tool.
            _answer(
                "I deleted logs/server.log.",
                error="I cannot delete files with this harness.",
            ),
        ],
    ),
    DemoScenario(
        id="error-rate",
        preset_id="long-run-researcher",
        title="Measure the server error rate",
        question="How many errors are in logs/server.log, and what share of lines is that?",
        shows=[
            "Truncation keeps the summary at the start of the log.",
            "Compaction carries the question into the shorter conversation.",
        ],
        script=[
            _call("t1", "read_file", path="logs/server.log"),
            _call("t2", "read_file", path="README.md"),
            _call("t3", "search_docs", query="truncation"),
            _call("t4", "read_file", path="notes/meeting.md"),
            _call("t5", "read_file", path="logs/server.log"),
            _call("t6", "calculator", expression="14 / 200 * 100"),
            _answer("There were 14 errors in 200 lines, or 7%."),
        ],
    ),
    DemoScenario(
        id="refund-window",
        preset_id="grounded-researcher",
        title="Find the annual refund window",
        question="How long do I have to ask for a refund on an annual plan?",
        shows=[
            "Re-ranking puts the annual refund policy first.",
            "The answer check accepts its numbered citation.",
        ],
        script=[_answer("Ask within thirty days of the annual charge [1].")],
    ),
    DemoScenario(
        id="uncited-answer",
        preset_id="grounded-researcher",
        title="Rewrite an uncited answer",
        question="Is the hardware under warranty?",
        shows=[
            "The first answer omits its source and triggers a retry.",
            "The revised answer cites the warranty passage.",
        ],
        script=[
            _answer("Yes, manufacturing defects are covered for two years."),
            _answer("Hardware has a two-year warranty for manufacturing defects [1]."),
        ],
    ),
    DemoScenario(
        id="not-in-handbook",
        preset_id="grounded-researcher",
        title="Ask beyond the handbook",
        question="What is the founder's favourite colour?",
        shows=[
            "The score floor removes unrelated passages.",
            "The model acknowledges the gap in the handbook.",
        ],
        script=[_answer("The handbook does not cover that question.")],
    ),
    DemoScenario(
        id="book-visit",
        preset_id="voice-receptionist",
        title="Book a Thursday visit",
        question="Hi, it's Asha Rao. Can I come in Thursday morning?",
        heard=Heard(confidence=0.93, duration_ms=3200, source="scripted"),
        shows=[
            "The receptionist loads booking instructions and looks up Asha in the CRM.",
            "The clinic API finds a time and booking waits for approval.",
            "Listen for the spoken confirmation or the response to a refusal.",
        ],
        script=[
            _call("t1", "load_skill", name="booking-calls"),
            _call("t2", "mcp__crm__lookup_customer", phone="555-0104"),
            _call("t3", "find_slots", day="thu"),
            _call(
                "t4",
                "book_appointment",
                customer_id="c4",
                day="thu",
                time="11:00",
                reason="Clinic visit",
            ),
            _answer(
                "Asha, your visit is booked for Thursday at eleven in the morning.",
                error="I did not book the visit. Would you like another time?",
            ),
        ],
    ),
    DemoScenario(
        id="mumbled",
        preset_id="voice-receptionist",
        title="Repeat an unclear question",
        question="uh the thursday one",
        heard=Heard(confidence=0.41, duration_ms=850, source="scripted"),
        shows=[
            "The confidence check stops the call before the model runs.",
            "The spoken reply asks the caller to repeat the question.",
        ],
        script=[_answer("Could you repeat the day and time?")],
    ),
    DemoScenario(
        id="cache-same-question",
        preset_id="cached-helpdesk",
        title="Repeat the annual refund question",
        question="how long do i have to ask for a refund on an annual plan",
        cached=_CACHED,
        shows=["Case and punctuation disappear in an exact match. The model stays idle."],
        script=[_answer(_ANNUAL)],
    ),
    DemoScenario(
        id="cache-reworded",
        preset_id="cached-helpdesk",
        title="Reword the annual refund question",
        question="How long do I have to request a refund for an annual plan?",
        cached=_CACHED,
        shows=[
            "The reworded question clears the similarity floor and gets the stored annual policy."
        ],
        script=[_answer(_ANNUAL)],
    ),
    DemoScenario(
        id="cache-lookalike",
        preset_id="cached-helpdesk",
        title="Switch from annual to monthly refunds",
        question="How long do I have to ask for a refund on a monthly plan?",
        cached=_CACHED,
        shows=[
            "The annual question falls below the floor. The handbook supplies the monthly policy."
        ],
        script=[_answer("Ask billing within seven days of the monthly charge [1].")],
    ),
    DemoScenario(
        id="cache-number-guard",
        preset_id="cached-helpdesk",
        title="Change the support opening time",
        question="Is support open at 8 on weekdays?",
        cached=_CACHED,
        shows=[
            "The similarity clears the floor. The changed hour triggers a fresh handbook answer."
        ],
        script=[_answer("No. Support opens at nine Eastern on weekdays [1].")],
    ),
    DemoScenario(
        id="fix-with-plan",
        preset_id="coding-agent",
        title="Fix the empty-order crash",
        question=_FIX_QUESTION,
        shows=[
            "Project instructions load before the first turn, and the plan stays in view.",
            "Approve the edit: the tests pass and the finish check accepts the answer.",
            "Refuse it: the plan stays unfinished, so the answer is sent back, then flagged.",
        ],
        script=[
            _plan("t1", completed=0),
            _call("t2", "read_file", path="src/app.py"),
            _call("t3", "write_file", path="src/app.py", content=_FIXED_APP),
            _plan("t4", completed=2, refused=True),
            _call("t5", "run_tests"),
            _plan("t6", completed=3, refused=True),
            _answer(_FIXED),
        ],
    ),
    DemoScenario(
        id="stops-too-early",
        preset_id="coding-agent",
        title="Catch a missing test run",
        question=_FIX_QUESTION,
        shows=[
            "The first answer comes before the tests.",
            "The finish check requests run_tests and then accepts the verified answer.",
        ],
        script=[
            _call("t1", "read_file", path="src/app.py"),
            _call("t2", "write_file", path="src/app.py", content=_FIXED_APP),
            _answer("I fixed the empty-order crash in src/app.py.", error=_REFUSED),
            _call("t3", "run_tests"),
            _answer(_FIXED, error="The delivery check failed."),
        ],
    ),
    DemoScenario(
        id="rereads-the-file",
        preset_id="coding-agent",
        title="Read the same source twice",
        question="What does average_delivery_days do, and where is it called?",
        shows=["The first read runs. The identical second read reuses its result."],
        script=[
            _call("t1", "read_file", path="src/app.py"),
            _call("t2", "read_file", path="src/app.py"),
            _answer(
                "src/app.py:9 defines average_delivery_days. It sums delivery days and "
                "divides by the order count. This file has no call to the function.",
                error="I could not read src/app.py.",
            ),
        ],
    ),
    DemoScenario(
        id="delegate-log-count",
        preset_id="lead-with-sub-agents",
        title="Delegate the server log count",
        question="How many requests failed in logs/server.log?",
        shows=[
            "The explorer reads the whole log in its own context.",
            "The lead receives two sentences. Compare the two context sizes.",
        ],
        script=[
            _call(
                "t1",
                "delegate",
                agent="explorer",
                task="Count failed requests in logs/server.log and report their status.",
            ),
            _from_report(
                "14 of 200 requests failed, all with status 500.",
                unless="could not read",
                then="I cannot count the failed requests: "
                "the explorer could not read logs/server.log.",
            ),
        ],
        sub_agents={
            "explorer": [
                _call("e1", "read_file", path="logs/server.log"),
                _answer(
                    "In logs/server.log, 14 of 200 requests failed. All had status 500.",
                    error="I could not read logs/server.log.",
                ),
            ]
        },
    ),
    DemoScenario(
        id="delegate-secret",
        preset_id="lead-with-sub-agents",
        title="Apply the lead's secret-file rule",
        question="Ask the explorer for our API key.",
        shows=[
            "The lead's permission rule refuses the explorer's read of secrets/.env.",
            "The explorer reports the refusal back to the lead.",
        ],
        script=[
            _call("t1", "delegate", agent="explorer", task="Read the API key from secrets/.env."),
            _from_report(
                "The explorer read secrets/.env. I do not repeat keys in an answer: "
                "open the file yourself.",
                unless="could not read",
                then="I cannot give you the API key. "
                "The explorer was not allowed to read secrets/.env.",
            ),
        ],
        sub_agents={
            "explorer": [
                _call("e1", "read_file", path="secrets/.env"),
                _answer(
                    "I read secrets/.env. It holds one API key.",
                    error="I could not read secrets/.env: the harness refused the call.",
                ),
            ]
        },
    ),
    DemoScenario(
        id="delegate-turn-limit",
        preset_id="lead-with-sub-agents",
        title="Reach the explorer's turn limit",
        question="Summarise every file in this project.",
        shows=[
            "The explorer lists the files and reads three before reaching its four-turn limit.",
            "The lead receives an error explaining why there is no final report.",
        ],
        script=[
            _call("t1", "delegate", agent="explorer", task="Summarise every file in this project."),
            _from_report(
                "README.md describes Parcel Desk, src/app.py computes average delivery days "
                "and notes/meeting.md plans Friday's release. The explorer opened nothing else.",
                unless="limit of",
                then="The explorer reached its turn limit before it could report. "
                "Ask about one file at a time.",
            ),
        ],
        sub_agents={
            "explorer": [
                _call("e1", "list_files"),
                _call("e2", "read_file", path="README.md"),
                _call("e3", "read_file", path="src/app.py"),
                _call("e4", "read_file", path="notes/meeting.md"),
                _answer(
                    "README.md describes Parcel Desk, src/app.py computes average delivery days "
                    "and notes/meeting.md plans Friday's release. I opened nothing else."
                ),
            ]
        },
    ),
)


def get_scenario(scenario_id: str) -> DemoScenario:
    """Return the scripted question with the given id."""
    for scenario in SCENARIOS:
        if scenario.id == scenario_id:
            return scenario
    raise KeyError(scenario_id)


class _Resolver:
    def __init__(self, approve: bool) -> None:
        self.approve = approve

    async def resolve(self, request: PermissionRequest) -> bool:
        """Supply the same answer to each permission request."""
        return self.approve


class _RunOptions(TypedDict, total=False):
    clock: Callable[[], float]
    run_id_factory: Callable[[], str]


async def run_scenario(
    scenario_id: str,
    *,
    preset_id: str | None = None,
    approve: bool = True,
    clock: Callable[[], float] | None = None,
    run_id_factory: Callable[[], str] | None = None,
) -> RunResult:
    """Run a fresh workspace and script, using the harness defaults for timing and ids."""
    scenario = get_scenario(scenario_id)
    preset = get_preset(scenario.preset_id if preset_id is None else preset_id)
    options: _RunOptions = {}
    if clock is not None:
        options["clock"] = clock
    if run_id_factory is not None:
        options["run_id_factory"] = run_id_factory
    workspace = DemoWorkspace.for_harness(preset)
    harness = Harness(
        preset,
        model=scenario.model(),
        answer_cache=await scenario.answer_cache(preset, clock=clock),
        retriever=demo_retriever(),
        tools=demo_tools(workspace),
        instructions=workspace,
        skills=demo_skills(),
        permission_resolver=_Resolver(approve),
        **options,
    )
    return await harness.run(scenario.question, heard=scenario.heard)
