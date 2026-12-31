"""Tests for stopping code that never gives the event loop a turn."""

from __future__ import annotations

import asyncio
import signal
import time

import pytest

from custom_components.ha_repl_server.overrun import Limited, _alarm
from custom_components.ha_repl_server.session import SessionManager


async def _run(code: str, timeout: float | None = 0.3):
    session = SessionManager({}).get("test")
    start = time.monotonic()
    result = await session.run(code, timeout)
    return result, time.monotonic() - start


@pytest.mark.parametrize(
    "code",
    [
        "import time\ntime.sleep(20)",
        "while True: pass",
        "import asyncio, time\nawait asyncio.sleep(0.01)\ntime.sleep(20)",
        "async def f():\n    while True: pass\nawait f()",
        "import re\nre.match(r'(a+)+$', 'a' * 40 + 'b')",
        # Caught and carried on from, the first time
        "import time\nn = 0\nwhile n < 2:\n    try: time.sleep(20)\n    except BaseException: n += 1\ntime.sleep(20)",
    ],
)
async def test_code_that_never_waits_is_stopped(code: str):
    result, took = await _run(code)

    assert result.error is not None
    assert result.error["type"] == "TimeoutError"
    assert "stopped after 0.3s" in result.error["message"]
    assert took < 5


async def test_it_says_which_line_it_was_stopped_at():
    result, _ = await _run("import time\nx = 1\ntime.sleep(20)")

    assert result.error is not None
    assert "time.sleep(20)" in result.error["traceback"]


async def test_the_code_can_tidy_up_but_an_except_does_not_take_it_for_an_error():
    session = SessionManager({}).get("test")
    result = await session.run(
        "import time\nseen = []\ntry:\n    try: time.sleep(20)\n    except Exception: seen.append('caught')\n"
        "finally: seen.append('tidied')",
        0.3,
    )
    assert result.error is not None
    assert session.globals_["seen"] == ["tidied"]


async def test_code_that_waits_is_timed_out_as_before_and_others_have_their_turn():
    turns = 0

    async def other() -> None:
        nonlocal turns
        while True:
            time.sleep(0.05)  # ruff: ignore[blocking-sleep-in-async-function] - holds up the loop itself, but isn't the code
            turns += 1
            await asyncio.sleep(0)

    task = asyncio.ensure_future(other())
    result, _ = await _run("import asyncio\nawait asyncio.sleep(20)")
    assert not task.done()  # not what was stopped
    task.cancel()

    assert result.error is not None
    assert result.error["type"] == "TimeoutError"
    assert turns > 2


async def test_code_told_to_stop_has_time_to_tidy_up_after_a_wait():
    """Past the deadline by then, it's still given a moment, not cut off at once."""
    session = SessionManager({}).get("test")
    result = await session.run(
        "import asyncio, time\ndone = False\ntry: await asyncio.sleep(20)\nfinally:\n    time.sleep(0.2)\n    done = True",
        0.1,
    )
    assert result.error is not None
    assert result.error["type"] == "TimeoutError"
    assert "stopped after" not in result.error["message"]
    assert session.globals_["done"] is True


async def test_code_in_time_is_left_alone_and_the_timer_put_away():
    before = signal.getsignal(signal.SIGALRM)
    mine, _ = signal.getitimer(signal.ITIMER_REAL)

    result, _ = await _run("import asyncio\nawait asyncio.sleep(0.01)\n6 * 7", 5)

    assert result.value == "42"
    assert signal.getsignal(signal.SIGALRM) is before
    # pytest-timeout's own, if it's set, is still running and no later
    left, _ = signal.getitimer(signal.ITIMER_REAL)
    assert bool(left) == bool(mine)
    assert left <= mine


async def test_errors_and_cancelling_pass_through():
    result, _ = await _run(
        "import asyncio\ntry:\n    async with asyncio.timeout(0.01): await asyncio.sleep(9)\nexcept TimeoutError: x = 'own'\nx",
        5,
    )
    assert result.value == "'own'"

    session = SessionManager({}).get("test")
    run = asyncio.ensure_future(session.run("import asyncio\nawait asyncio.sleep(20)", 10))
    while not session.busy:
        await asyncio.sleep(0)
    await asyncio.sleep(0.01)
    assert session.cancel("Stopped by a test")
    error = (await run).error
    assert error is not None
    assert (error["type"], error["message"]) == ("CancelledError", "Stopped by a test")


async def test_off_the_main_thread_it_runs_as_it_would_without():
    """Only the main thread can be sent a signal, so there it's asyncio's
    timeout alone, rather than an error."""

    def elsewhere() -> str | None:
        return asyncio.run(SessionManager({}).get("test").run("import asyncio\nawait asyncio.sleep(0)\n6 * 7", 5)).value

    assert await asyncio.to_thread(elsewhere) == "42"


async def test_giving_up_on_it_closes_the_code():
    closed = []

    async def code() -> None:
        try:
            await asyncio.sleep(20)
        finally:
            closed.append(True)

    steps = Limited(code(), 5).__await__()
    next(steps)
    steps.close()

    assert closed == [True]


@pytest.mark.parametrize("already", [0, 15])
def test_a_timer_that_was_already_set_carries_on(already: int):
    held = signal.setitimer(signal.ITIMER_REAL, already)
    try:
        with _alarm(time.monotonic() + 5):
            time.sleep(0.02)
        left, _ = signal.getitimer(signal.ITIMER_REAL)
        assert left == 0 if not already else 14 < left < 15
    finally:
        signal.setitimer(signal.ITIMER_REAL, *held)


def test_one_that_goes_off_too_late_is_ignored():
    with _alarm(time.monotonic() + 5):
        stop = signal.getsignal(signal.SIGALRM)
    assert callable(stop)
    stop(signal.SIGALRM, None)
