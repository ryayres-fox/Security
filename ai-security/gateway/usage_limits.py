"""How much one identity may use. Counted before the work, not after it.

Every limit is a whole number above zero. There is no value that means "no
limit", so a missing or mistyped setting stops the gateway from starting.
"""
from __future__ import annotations

import threading
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, fields

MINUTE = 60.0
DAY = 86_400.0


@dataclass(frozen=True)
class Limits:
    requests_per_minute: int = 20
    tool_calls_per_minute: int = 10
    tokens_per_day: int = 50_000
    max_tokens_per_answer: int = 1_024
    max_body_bytes: int = 65_536
    max_messages: int = 100

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{f.name} must be a whole number above zero, not {value!r}")


def estimate_tokens(data: bytes) -> int:
    """About four bytes to a token in English. Other text can use more."""
    return -(-len(data) // 4)


class Meter:
    """Sliding windows for each identity. One lock, so parallel calls cannot
    each see room for one more."""

    def __init__(self, limits: Limits, clock: Callable[[], float]) -> None:
        self._limits = limits
        self._clock = clock
        self._lock = threading.Lock()
        # (identity, what) -> [time, amount] entries, oldest first
        self._used: dict[tuple[str, str], deque[list[float]]] = defaultdict(deque)

    def _take(
        self, who: str, what: str, window: float, cap: int, amount: int
    ) -> list[float] | None:
        """Record `amount` and return its entry, or None if it would pass the cap."""
        now = self._clock()
        with self._lock:
            entries = self._used[who, what]
            while entries and entries[0][0] <= now - window:
                entries.popleft()
            if sum(e[1] for e in entries) + amount > cap:
                return None
            entry = [now, amount]
            entries.append(entry)
            return entry

    def request(self, who: str) -> bool:
        cap = self._limits.requests_per_minute
        return self._take(who, "requests", MINUTE, cap, 1) is not None

    def tool_call(self, who: str) -> bool:
        cap = self._limits.tool_calls_per_minute
        return self._take(who, "tool-calls", MINUTE, cap, 1) is not None

    def reserve_tokens(self, who: str, amount: int) -> list[float] | None:
        """Hold the most this request could use, before it is sent."""
        return self._take(who, "tokens", DAY, self._limits.tokens_per_day, amount)

    def settle_tokens(self, entry: list[float], used: int) -> None:
        """Replace the reservation with what was used."""
        with self._lock:
            entry[1] = used
