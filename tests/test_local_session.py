"""Tests for how the shell's own engine reports an error."""

from __future__ import annotations

import pytest

from homeassistant_repl.hints import hinted
from homeassistant_repl.local_session import LocalSession, format_error


class Thing:
    states = 1

    def __getitem__(self, key: str) -> None:
        raise hinted(KeyError(key), lambda: "Try another")


async def test_a_printed_traceback_has_its_hints(capsys: pytest.CaptureFixture[str]):
    session = LocalSession({"thing": Thing()})
    assert not await session.run("thing.sttes")
    assert "Did you mean: 'states'?" in capsys.readouterr().err
    assert not await session.run("try:\n    thing['x']\nexcept KeyError as err:\n    raise ValueError('y') from err")
    assert "Try another" in capsys.readouterr().err


async def test_an_error_as_data_has_its_notes():
    session = LocalSession({"thing": Thing()})
    with pytest.raises(KeyError) as raised:
        await session.evaluate("thing['x']")
    error = format_error(raised.value)
    assert (error["message"], error["notes"]) == ("'x'", ["Try another"])
    assert error["traceback"].endswith("KeyError: 'x'\nTry another\n")
