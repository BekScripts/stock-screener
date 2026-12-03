"""Keeping one paper account's requests under its rate limit.

Alpaca allows each account a fixed number of requests a minute, counting every
call: an order submission, an order read, the account, the positions. A request
over the limit is answered 429, and a 429 is not harmless. On a read it fails
the read. On an order submission it is ambiguous, because the venue may or may
not have acted, so the order becomes an unresolved submission that nothing may
resend and that blocks every later run until it is resolved.

So the certified transport sends every request through a `RequestPacer`, which
waits until sending keeps the account under its budget. It waits; it never
drops, reorders or resends a request, and it is consulted once per request, so
a submission is still sent exactly once.

Two sources decide the wait:

- **The budget.** No more than `requests_per_minute` requests in any rolling
  `PACING_WINDOW_SECONDS`. The default leaves headroom under the account's limit
  for anything else on the account.
- **The venue's own count.** Alpaca reports `X-Ratelimit-Remaining` and
  `X-Ratelimit-Reset` on every response. When the remaining count falls to
  `VENUE_REMAINING_FLOOR`, nothing is sent until the reset. This is what
  accounts for requests this pacer never saw: another process, or another run
  of this one.

The headers are read here and nowhere else. They are not added to the
transport's recorded response headers, because the remaining count changes on
every response and would change every evidence fingerprint with it.

Reads also back off before a retry (`back_off`): until the venue's reset when it
gave one, and for an increasing delay when it did not. Submissions are never
retried, here or anywhere.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..errors import Code, ExecutionError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

__all__ = [
    "DEFAULT_REQUESTS_PER_MINUTE",
    "MAX_VENUE_WAIT_SECONDS",
    "PACING_WINDOW_SECONDS",
    "RATE_LIMIT_REMAINING_HEADER",
    "RATE_LIMIT_RESET_HEADER",
    "READ_BACKOFF_SECONDS",
    "VENUE_REMAINING_FLOOR",
    "RequestPacer",
]

#: Requests a minute the pacer allows by default: under the account's limit of
#: 200, leaving room for anything else on the account.
DEFAULT_REQUESTS_PER_MINUTE = 180

#: The rolling window the budget is counted over.
PACING_WINDOW_SECONDS = 60.0

#: When the venue reports this many requests remaining or fewer, nothing more
#: is sent until its reset.
VENUE_REMAINING_FLOOR = 5

#: The first wait before a read is retried without a venue reset to wait for.
#: It doubles with each further attempt.
READ_BACKOFF_SECONDS = 1.0

#: The longest the venue's reset can make a request wait. A reset further out
#: than the rate window is not believed: it would stall a run on one header.
MAX_VENUE_WAIT_SECONDS = 60.0

#: The venue's count of requests left in its current window.
RATE_LIMIT_REMAINING_HEADER = "x-ratelimit-remaining"

#: When the venue's window resets, as Unix seconds.
RATE_LIMIT_RESET_HEADER = "x-ratelimit-reset"


@dataclass
class RequestPacer:
    """Waits before each request until sending it keeps the account in budget.

    One pacer serves one transport, and so one account. Its count is of the
    requests it has paced; the venue's own count, read from each response,
    covers the rest.

    Attributes:
        requests_per_minute: The most requests sent in any rolling
            `PACING_WINDOW_SECONDS`.
        clock: Monotonic seconds. Injected, so a test's clock can stand still.
        wall_clock: Unix seconds, to turn the venue's reset into a wait.
        sleep: How to wait. Injected, so a test never does.
        waited_seconds: Every wait this pacer has made, in total.
    """

    requests_per_minute: int = DEFAULT_REQUESTS_PER_MINUTE
    clock: Callable[[], float] = time.monotonic
    wall_clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    waited_seconds: float = field(default=0.0, init=False)
    _sent: deque[float] = field(default_factory=deque, init=False, repr=False)
    _resume_at: float | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        """Refuse a budget that could never send a request.

        Raises:
            ExecutionError: `BROKER_CAPABILITY_UNSUPPORTED` for a budget below
                one request a minute.
        """
        if self.requests_per_minute < 1:
            raise ExecutionError(
                Code.BROKER_CAPABILITY_UNSUPPORTED,
                f"a request budget must allow at least one request a minute, got "
                f"{self.requests_per_minute}",
            )

    def before_request(self) -> float:
        """Wait until one more request keeps the account in budget, then count it.

        Called once for every request, a submission included, immediately
        before it is sent. The wait is the longer of the two the budget and the
        venue's count each require. One wait satisfies both, so this never
        loops.

        Returns:
            How long it waited, in seconds. Zero when it did not.
        """
        now = self.clock()
        self._forget_before(now - PACING_WINDOW_SECONDS)
        wait = 0.0
        if len(self._sent) >= self.requests_per_minute:
            # The send that has to leave the window for this one to fit.
            leaving = self._sent[len(self._sent) - self.requests_per_minute]
            wait = leaving + PACING_WINDOW_SECONDS - now
        if self._resume_at is not None:
            wait = max(wait, self._resume_at - now)
            self._resume_at = None
        waited = self._wait(wait)
        sent_at = self.clock() if waited else now
        self._forget_before(sent_at - PACING_WINDOW_SECONDS)
        self._sent.append(sent_at)
        return waited

    def observe(self, headers: Mapping[str, str]) -> None:
        """Read the venue's own count from a response.

        A remaining count at or below `VENUE_REMAINING_FLOOR` holds the next
        request until the venue's reset, no further than
        `MAX_VENUE_WAIT_SECONDS` away. A response without the headers, or with
        a value that is not a number, leaves the budget to pace alone.

        Args:
            headers: The response's headers. Only the two rate-limit headers
                are read.
        """
        lowered = {str(name).lower(): str(value) for name, value in headers.items()}
        remaining = _number(lowered.get(RATE_LIMIT_REMAINING_HEADER))
        reset = _number(lowered.get(RATE_LIMIT_RESET_HEADER))
        if remaining is None or reset is None or remaining > VENUE_REMAINING_FLOOR:
            return
        until_reset = min(reset - self.wall_clock(), MAX_VENUE_WAIT_SECONDS)
        if until_reset > 0:
            self._resume_at = self.clock() + until_reset

    def back_off(self, attempt: int) -> float:
        """Wait before a read is tried again.

        For reads only: nothing calls this for a submission, which is never
        retried. Until the venue's reset when its last response gave one, and
        otherwise `READ_BACKOFF_SECONDS`, doubled for each attempt after the
        first.

        Args:
            attempt: The attempt that just failed, from 1.

        Returns:
            How long it waited, in seconds.
        """
        if self._resume_at is not None:
            wait = self._resume_at - self.clock()
            self._resume_at = None
        else:
            wait = READ_BACKOFF_SECONDS * 2 ** max(attempt - 1, 0)
        return self._wait(wait)

    def _wait(self, seconds: float) -> float:
        """Sleep for `seconds` when it is positive, and count it."""
        if seconds <= 0:
            return 0.0
        self.sleep(seconds)
        self.waited_seconds += seconds
        return seconds

    def _forget_before(self, horizon: float) -> None:
        """Drop the sends at or before `horizon`: they are out of the window."""
        while self._sent and self._sent[0] <= horizon:
            self._sent.popleft()


def _number(value: str | None) -> float | None:
    """A header's value as a number, or None when it is absent or not one."""
    if value is None:
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None
