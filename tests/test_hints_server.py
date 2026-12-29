"""Every test in test_hints.py, run again against the Live Server's copy of
hints.py, for the coverage of it - as test_complete_server.py does, which
says why."""

from __future__ import annotations

from pathlib import Path

_SOURCE = Path(__file__).with_name("test_hints.py")
_code = _SOURCE.read_text(encoding="utf-8").replace(
    "from homeassistant_repl.hints", "from custom_components.ha_repl_server.hints"
)
assert "custom_components.ha_repl_server.hints" in _code, "test_hints.py's imports changed"
exec(compile(_code, str(_SOURCE), "exec"), globals())
