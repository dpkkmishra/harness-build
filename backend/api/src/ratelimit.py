"""Bound connection and run admission across sessions."""

from collections import OrderedDict, deque
from collections.abc import Callable
from datetime import UTC, date, datetime
from threading import Lock


class SlidingWindowLimiter:
    """Count accepted hits in a moving window, bounded by hits and keys."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float],
        *,
        max_keys: int = 10_000,
    ) -> None:
        if limit < 1 or window_seconds <= 0 or max_keys < 1:
            raise ValueError("Window size, hit limit and key limit must be positive.")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> deque[float] | None:
        hits = self._hits.get(key)
        if hits is not None:
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if not hits:
                del self._hits[key]
                return None
        return hits

    def allow(self, key: str) -> bool:
        """Record a hit if the key has room in its window."""
        with self._lock:
            now = self._clock()
            hits = self._prune(key, now)
            if hits is None:
                if len(self._hits) == self._max_keys:
                    # Newest hits are ordered, so expired keys form a prefix.
                    while self._hits and next(iter(self._hits.values()))[-1] <= now - self._window:
                        self._hits.popitem(last=False)
                    if len(self._hits) == self._max_keys:
                        self._hits.popitem(last=False)
                hits = self._hits[key] = deque()
            if len(hits) == self._limit:
                return False
            hits.append(now)
            self._hits.move_to_end(key)
            return True

    def remaining(self, key: str) -> int:
        """Return the number of additional hits available to this key."""
        with self._lock:
            hits = self._prune(key, self._clock())
            return self._limit - len(hits) if hits else self._limit


class ConnectionCounter:
    """Reserve connection slots up to both the per-visitor and global limits."""

    def __init__(self, per_key: int, total: int) -> None:
        self._per_key = per_key
        self._limit = total
        self._total = 0
        self._counts: dict[str, int] = {}
        self._lock = Lock()

    @property
    def total(self) -> int:
        """Return the number of occupied slots."""
        with self._lock:
            return self._total

    def acquire(self, key: str) -> bool:
        """Reserve one slot if both limits permit it."""
        with self._lock:
            count = self._counts.get(key, 0)
            if self._total >= self._limit or count >= self._per_key:
                return False
            self._counts[key] = count + 1
            self._total += 1
            return True

    def release(self, key: str) -> None:
        """Return a slot, forgetting the visitor after the last connection."""
        with self._lock:
            count = self._counts.get(key, 0)
            if count:
                self._total -= 1
                if count == 1:
                    del self._counts[key]
                else:
                    self._counts[key] = count - 1


def utc_today() -> date:
    """Return today's date in UTC."""
    return datetime.now(UTC).date()


class DailyCounter:
    """Count admissions in memory for this process, resetting at each UTC day boundary."""

    def __init__(self, limit: int, today: Callable[[], date] = utc_today) -> None:
        if limit < 1:
            raise ValueError("The daily limit must be positive.")
        self._limit = limit
        self._today = today
        self._day: date | None = None
        self._used = 0
        self._lock = Lock()

    def _roll_over(self) -> None:
        day = self._today()
        if self._day != day:
            self._day = day
            self._used = 0

    def allow(self) -> bool:
        """Charge one run if there is room today."""
        with self._lock:
            self._roll_over()
            if self._used == self._limit:
                return False
            self._used += 1
            return True

    @property
    def remaining(self) -> int:
        """Return the unused allowance for today."""
        with self._lock:
            self._roll_over()
            return self._limit - self._used
