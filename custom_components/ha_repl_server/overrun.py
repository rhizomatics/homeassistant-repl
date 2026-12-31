"""Stopping code that never waits, once its time is up.

A timeout, like a cancel, is something the event loop does, so neither can
reach code that never gives the loop a turn: `time.sleep(60)`, or a loop
that doesn't end. Such code holds up the whole of Home Assistant. What does
reach it is a signal, which Python handles in the main thread between two
steps of whatever is running there, cutting a sleep short to do so. That's
where Home Assistant's event loop runs.

The timer for it is only set while the code itself is running, never while
it's waiting and the rest of Home Assistant has its turn, so nothing else
can be what's stopped.

Deliberately free of Home Assistant imports so it can be tested standalone.
"""

from __future__ import annotations

import contextlib
import signal
import threading
import time
from collections.abc import Coroutine, Generator
from typing import Any

# Seconds between one try and the next, for code that catches the first.
_AGAIN = 1.0
# The least any step has, so that code asyncio.timeout() has just cancelled
# can tidy up, which it does with its own time already gone.
_LEAST = 1.0


class _Overrun(BaseException):
    """Raised in the code to stop it. Not an Exception, as Home Assistant
    catches and logs those from the callbacks that code may have called."""


class Limited:
    """Awaits `run`, raising TimeoutError in it if it's still going without
    a wait `timeout` seconds from now. Waits are left to asyncio.timeout()."""

    def __init__(self, run: Coroutine[Any, Any, Any], timeout: float) -> None:
        self._run = run
        self._timeout = timeout
        self._deadline = time.monotonic() + timeout

    def __await__(self) -> Generator[Any, Any, Any]:
        # What `yield from self._run.__await__()` does, but with each step
        # taken inside _alarm() and the waits between them outside it.
        steps = self._run.__await__()
        value: Any = None
        thrown: BaseException | None = None
        while True:
            try:
                with _alarm(self._deadline):
                    waiting_for = steps.send(value) if thrown is None else steps.throw(thrown)
            except StopIteration as done:
                return done.value
            except _Overrun as err:
                message = f"stopped after {self._timeout:g}s, having held up Home Assistant without a wait"
                raise TimeoutError(message).with_traceback(err.__traceback__) from None
            value = thrown = None
            try:
                value = yield waiting_for
            except GeneratorExit:
                self._run.close()
                raise
            except BaseException as err:  # ruff: ignore[catch-exception-or-base-exception] - the code's to handle
                thrown = err


@contextlib.contextmanager
def _alarm(deadline: float) -> Generator[None]:
    """Raise _Overrun in what's run inside, if it's still going at `deadline`,
    or after _LEAST seconds if that's later."""
    # Not on Windows, and only the main thread may set a signal's handler.
    if not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread():
        yield
        return
    inside = True

    def stop(*_: Any) -> None:
        if inside:
            raise _Overrun

    start = time.monotonic()
    before = signal.signal(signal.SIGALRM, stop)
    # Whatever timer there was is put back after, less the time gone by.
    left, interval = signal.setitimer(signal.ITIMER_REAL, max(deadline - start, _LEAST), _AGAIN)
    try:
        yield
    finally:
        inside = False
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)
        if left:
            signal.setitimer(signal.ITIMER_REAL, max(left - (time.monotonic() - start), 0.001), interval)
