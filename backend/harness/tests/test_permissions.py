"""Permission requests retain the full call and registered spec."""

import pytest
from pydantic import ValidationError

from harness_builder import (
    PermissionRequest,
    PermissionRule,
    PermissionVerdict,
    ToolCall,
    evaluate_rules,
    rule_matches,
    rule_target,
)

from .conftest import ADD_SPEC, Resolver


async def test_permission_resolver_receives_call_and_spec() -> None:
    """A resolver can inspect the arguments, turn and schema before answering."""
    call = ToolCall(id="a", name="add", input={"a": 1, "b": 2}, turn=4)
    request = PermissionRequest(call=call, spec=ADD_SPEC)
    resolver = Resolver(True)
    assert await resolver.resolve(request)
    assert resolver.requests == [PermissionRequest.model_validate_json(request.model_dump_json())]
    assert request.call == call and request.spec == ADD_SPEC


def test_rule_targets_and_matching() -> None:
    """Strings stay literal and other JSON values use sorted compact encoding."""
    call = ToolCall(
        id="a", name="add", turn=1, input={"z": {"y": 2, "a": True}, "s": "a+b", "n": None}
    )
    assert rule_target(call, None) == '{"n":null,"s":"a+b","z":{"a":true,"y":2}}'
    assert rule_target(call, "z") == '{"a":true,"y":2}'
    assert rule_target(call, "n") == "null"
    assert rule_target(call, "s") == "a+b"
    assert rule_target(call, "missing") is None
    assert rule_matches(PermissionRule(field="s", pattern="?+?", decision="ask"), call)
    assert rule_matches(PermissionRule(tool="add", pattern='{"n":null,*}', decision="allow"), call)
    assert not rule_matches(PermissionRule(field="none", pattern="*", decision="deny"), call)
    assert rule_matches(PermissionRule(tool="a*", decision="deny"), call)


def test_most_restrictive_matching_rule() -> None:
    """The first matching winner overrides even a more restrictive default."""
    call = ToolCall(id="a", name="add", input={}, turn=1)
    rules = [PermissionRule(tool="missing", decision="deny")]
    assert evaluate_rules(rules, "deny", call) == PermissionVerdict(
        decision="deny", rule_index=None
    )
    allow = PermissionRule(decision="allow")
    ask = PermissionRule(decision="ask")
    deny = PermissionRule(decision="deny")
    for matching, decision, index in [
        ([allow], "allow", 1),
        ([allow, ask, ask, allow], "ask", 2),
        ([allow, ask, deny, deny, ask], "deny", 3),
        ([deny, ask, allow], "deny", 1),
    ]:
        verdict = evaluate_rules([*rules, *matching], "deny", call)
        assert (verdict.decision, verdict.rule_index) == (decision, index)


@pytest.mark.parametrize(
    "fields",
    [
        {"tool": ""},
        {"tool": "t" * 65},
        {"field": "a"},
        {"field": "", "pattern": "*"},
        {"field": "f" * 65, "pattern": "*"},
        {"pattern": ""},
        {"pattern": "p" * 201},
        {"decision": "log"},
    ],
)
def test_invalid_rule(fields: dict[str, object]) -> None:
    """A field requires a glob and each selector has bounded length."""
    with pytest.raises(ValidationError):
        PermissionRule.model_validate({"decision": "ask", **fields})
