import pytest

from src.clientip import client_address


@pytest.mark.parametrize(
    ("peer", "header", "hops", "expected"),
    [
        (None, "spoof", 0, "unknown"),
        ("peer", "spoof", 0, "peer"),
        ("peer", None, 1, "peer"),
        (None, " , , ", 1, "unknown"),
        ("peer", " only , ,", 2, "peer"),
        ("peer", "spoof, , visitor, ,proxy ,", 2, "visitor"),
        ("peer", "spoof, visitor", 1, "visitor"),
        ("p" * 65, None, 0, "p" * 64),
        ("peer", "a" * 65, 1, "a" * 64),
    ],
)
def test_client_address(peer, header, hops, expected):
    """Only the configured hop can identify a visitor behind a proxy."""
    assert client_address(peer, header, hops) == expected
