"""Event discriminators, field order and strict envelopes."""

import pytest
from pydantic import ValidationError

from harness_builder import EVENT_ADAPTER

from .conftest import QUESTION, Resolver, make_harness, script


async def test_every_event_round_trips_through_union() -> None:
    """Both successful and failed runs serialize with the common envelope first."""
    success = await make_harness(script(), policy="ask", resolver=Resolver(True)).run(QUESTION)
    failed = await make_harness().run(QUESTION)
    kinds = set()
    for event in [*success.events, *failed.events]:
        kinds.add(event.type)
        assert list(type(event).model_fields)[:4] == ["type", "run_id", "seq", "elapsed_ms"]
        assert EVENT_ADAPTER.validate_json(EVENT_ADAPTER.dump_json(event)) == event
    assert len(kinds) == 11


def test_event_requires_a_known_discriminator() -> None:
    """Missing and unknown event tags fail union validation."""
    for payload in [{}, {"type": "surprise"}]:
        with pytest.raises(ValidationError):
            EVENT_ADAPTER.validate_python(payload)
