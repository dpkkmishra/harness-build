from datetime import date

from src.ratelimit import ConnectionCounter, DailyCounter, SlidingWindowLimiter


def test_window_edges_and_refusals():
    """Only admitted hits affect the remaining allowance, including at the window edge."""
    now = 0
    limiter = SlidingWindowLimiter(2, 10, lambda: now)
    assert limiter.remaining("a") == 2
    assert limiter.allow("a")
    now = 2
    assert limiter.allow("a")
    assert limiter.remaining("a") == 0
    now = 9
    assert not limiter.allow("a")
    assert limiter.allow("b")
    now = 10
    assert limiter.remaining("a") == 1
    assert limiter.allow("a")
    now = 12
    assert limiter.remaining("a") == 1
    assert limiter.remaining("b") == 1


def test_evict_by_newest_accepted_hit():
    """Queries and refusals keep the eviction order set by the newest accepted hits."""
    now = 0
    limiter = SlidingWindowLimiter(2, 10, lambda: now, max_keys=2)
    assert limiter.allow("a")
    now = 1
    assert limiter.allow("b")
    assert limiter.allow("b")
    now = 2
    assert limiter.allow("a")
    now = 3
    assert not limiter.allow("b")
    assert limiter.remaining("b") == 0
    assert limiter.allow("c")
    assert limiter.remaining("b") == 2
    assert limiter.remaining("a") == 0
    now = 12
    assert limiter.allow("d")
    assert limiter.remaining("a") == 2
    assert limiter.remaining("c") == 1
    for i in range(200):
        assert limiter.allow(str(i))
    assert limiter.remaining("197") == 2
    assert limiter.remaining("198") == limiter.remaining("199") == 1


def test_connection_slots():
    """Both limits apply, and release affects only a slot owned by that key."""
    counter = ConnectionCounter(1, 2)
    assert counter.acquire("a")
    assert not counter.acquire("a")
    assert counter.acquire("b")
    assert not counter.acquire("c")
    counter.release("unknown")
    assert counter.total == 2
    counter.release("a")
    counter.release("a")
    assert counter.total == 1
    assert counter.acquire("a")
    counter.release("a")
    counter.release("b")
    counter.release("b")
    assert counter.total == 0


def test_daily_counter():
    """Both inspection and admission roll the shared allowance over at midnight."""
    today = date(2026, 1, 1)
    counter = DailyCounter(2, lambda: today)
    assert counter.remaining == 2
    assert counter.allow() and counter.remaining == 1
    assert counter.allow() and counter.remaining == 0
    assert not counter.allow() and counter.remaining == 0
    today = date(2026, 1, 2)
    assert counter.remaining == 2
    assert counter.allow() and counter.remaining == 1
    today = date(2026, 1, 3)
    assert counter.allow() and counter.remaining == 1
