"""Keeps a scratch Home Assistant running, and removes it when it's finished with.

`ha-repl scratch start` runs this as a file, with the scratch instance's own Python, and leaves it
behind: so only the standard library, and nothing of this package. See scratch.py for the files it shares.

SIGTERM stops Home Assistant and deletes the directory, as reaching the time in `expires` does. SIGHUP
restarts it. If Home Assistant stops by itself, the directory is left, for its log to be read.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess  # nosec B404 - to run Home Assistant
import sys
import time
from pathlib import Path

# Home Assistant's exit status when it has been asked to restart
RESTART_EXIT_CODE = 100
POLL = 0.5
# Seconds Home Assistant has to stop in, before it's killed
STOP_WAIT = 30.0


def expired(directory: Path) -> bool:
    """Whether its time is up. The time can be put back while it runs."""
    try:
        return time.time() >= float((directory / "expires").read_text(encoding="utf-8"))
    except OSError, ValueError:
        # Someone has deleted it already
        return True


def end(child: subprocess.Popen[bytes]) -> None:
    child.terminate()
    try:
        child.wait(STOP_WAIT)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def run(directory: Path, lock: int) -> int:
    """Run Home Assistant until it's told to stop, its time is up, or it stops by itself."""
    asked: set[int] = set()
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda received, _frame: asked.add(received))

    launches = 0
    while True:
        asked.discard(signal.SIGHUP)
        with (directory / "home-assistant.log").open("ab") as log:
            child = subprocess.Popen(  # nosec B603
                [sys.executable, "-m", "homeassistant", "--config", str(directory / "config")],
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                # So the lock is held for as long as either of them is running
                pass_fds=(lock,),
            )
        launches += 1
        (directory / "launches").write_text(str(launches), encoding="utf-8")
        while child.poll() is None:
            finished = bool(asked - {signal.SIGHUP}) or expired(directory)
            if finished or asked:
                end(child)
                if finished:
                    shutil.rmtree(directory, ignore_errors=True)
                    return 0
                break
            time.sleep(POLL)
        else:
            if child.returncode != RESTART_EXIT_CODE:
                return child.returncode


if __name__ == "__main__":
    held = int(sys.argv[2])
    os.set_inheritable(held, False)
    sys.exit(run(Path(sys.argv[1]), held))
