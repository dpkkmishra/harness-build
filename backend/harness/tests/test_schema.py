"""Public schemas describe the serialized definitions, recordings and event union."""

from harness_builder import export_schemas


def test_exported_schema_and_event_discriminators() -> None:
    """Every event tag resolves to a concrete schema through the discriminator."""
    schemas = export_schemas()
    assert set(schemas) == {"harness_definition", "event", "recording"}
    assert schemas["harness_definition"]["title"] == "HarnessDefinition"
    assert schemas["recording"]["title"] == "Recording"
    schema = schemas["event"]
    discriminator, defs, variants = schema["discriminator"], schema["$defs"], schema["oneOf"]
    assert isinstance(discriminator, dict) and isinstance(defs, dict) and isinstance(variants, list)
    assert discriminator["propertyName"] == "type"
    mapping = discriminator["mapping"]
    assert set(mapping) == {
        "run_started",
        "instructions_loaded",
        "plan_updated",
        "finish_checked",
        "agent_started",
        "agent_event",
        "agent_finished",
        "context_retrieved",
        "answer_checked",
        "cache_checked",
        "cache_stored",
        "speech_heard",
        "speech_spoken",
        "node_started",
        "context_built",
        "context_compacted",
        "hook_ran",
        "tool_result_truncated",
        "model_called",
        "model_failed",
        "tool_routed",
        "permission_requested",
        "permission_decided",
        "tool_finished",
        "loop_checked",
        "run_finished",
    }
    assert {v["$ref"] for v in variants} == set(mapping.values())
    for name, ref in mapping.items():
        assert defs[ref.split("/")[-1]]["properties"]["type"]["const"] == name
