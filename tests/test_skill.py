"""Runs the agent skill's recipe for watching state changes, as it is in
SKILL.md, against a real `hass`: each of its commands as a new local session,
as `ha-repl exec` is, sharing the one inside Home Assistant."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.ha_repl_server.session import SessionManager
from homeassistant_repl.local_session import LocalSession
from homeassistant_repl.repl import Captured, LiveSession

SKILL = Path(__file__).parent.parent / "plugin" / "skills" / "ha-repl" / "SKILL.md"


def _recipe() -> list[str]:
    """The snippets of the section, in order."""
    section = SKILL.read_text(encoding="utf-8").split("### Watching something for a while\n")[1].split("\n## ")[0]
    commands = re.findall(r"```bash\n(.*?)```", section, re.DOTALL)
    snippets = []
    for command in commands:
        found = re.search(r"<<'PY'\n(.*)\nPY\n", command, re.DOTALL) or re.search(r"exec -t 30 '(.*?)'", command)
        assert found is not None, command
        snippets.append(found.group(1))
    return snippets


class Bridge:
    def __init__(self, manager: SessionManager) -> None:
        self.manager = manager

    async def call(self, type_: str, **payload: Any) -> Any:
        if type_ == "ha_repl_server/sessions":
            return {"sessions": self.manager.describe()}
        assert type_ == "ha_repl_server/exec"
        result = await self.manager.get(payload.pop("session")).run(payload.pop("code"), **payload)
        return json.loads(json.dumps(result.as_dict()))


async def test_the_recipe_for_watching(hass: HomeAssistant):
    manager = SessionManager({"hass": hass})

    async def run(code: str) -> Any:
        capture = Captured()
        live = LiveSession(Bridge(manager), "watch", LocalSession({}), capture=capture)
        await live.refresh_remote_names()
        assert await live.run(code), capture.error
        return capture.value

    start, read, stop = _recipe()
    entity_id = "sensor.outside_temperature"
    await run(start)
    assert await run(read) == []
    hass.states.async_set(entity_id, "20")
    hass.states.async_set("sensor.something_else", "1")
    hass.states.async_set(entity_id, "21")
    hass.states.async_remove(entity_id)
    await hass.async_block_till_done()
    seen = await run(read)
    assert [row[1:] for row in seen] == [[entity_id, "20"], [entity_id, "21"], [entity_id, None]]
    assert await run(read) == seen  # reading doesn't use it up

    await run(stop)
    hass.states.async_set(entity_id, "22")
    await hass.async_block_till_done()
    assert await run(read) == seen
