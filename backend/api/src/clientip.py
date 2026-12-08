"""Identify a visitor using only the configured proxy chain."""


def client_address(peer: str | None, forwarded_for: str | None, trusted_proxy_hops: int) -> str:
    """Read the address supplied by the trusted hop, or use the socket peer."""
    address = "unknown" if peer is None else peer
    if trusted_proxy_hops and forwarded_for:
        entries = [entry.strip() for entry in forwarded_for.split(",") if entry.strip()]
        if len(entries) >= trusted_proxy_hops:
            address = entries[-trusted_proxy_hops]
    return address[:64]
