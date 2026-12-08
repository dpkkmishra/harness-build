"""Contracts shared across the public package."""

import pytest
from pydantic import BaseModel, ValidationError

import harness_builder


def test_version_is_set() -> None:
    """The installed package exposes its distribution version."""
    assert harness_builder.__version__


def test_public_models_are_frozen_and_reject_extra_fields() -> None:
    """Check every exported Pydantic model, including each concrete event."""
    for name in harness_builder.__all__:
        cls = getattr(harness_builder, name)
        if not isinstance(cls, type) or not issubclass(cls, BaseModel):
            continue
        assert cls.model_config.get("frozen") is True, name
        with pytest.raises(ValidationError) as caught:
            cls.model_validate({"unexpected": True})
        assert any(
            error["loc"] == ("unexpected",) and error["type"] == "extra_forbidden"
            for error in caught.value.errors()
        ), name


def test_exports_are_sorted_and_unique() -> None:
    """The package surface is explicit and stable."""
    assert harness_builder.__all__ == sorted(
        set(harness_builder.__all__), key=lambda name: (not name.isupper(), name)
    )
