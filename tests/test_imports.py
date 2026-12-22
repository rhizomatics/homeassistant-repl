"""Tests for the Live Server completing imports from the modules it has."""

from __future__ import annotations

import sys

import pytest

from custom_components.ha_repl_server import imports
from custom_components.ha_repl_server.imports import complete_import


def labels(text: str, limit: int = 500) -> list[str] | None:
    found = complete_import(text, limit)
    return None if found is None else [item.label for item in found.items]


@pytest.fixture
def package(tmp_path, monkeypatch):
    """`custom_components.ha_repl_unloaded`, importing any of which fails."""
    unloaded = tmp_path / "ha_repl_unloaded"
    (unloaded / "inner").mkdir(parents=True)
    (unloaded / "__init__.py").write_text(
        "import os.path\nfrom json import dumps as to_json\nLIMIT = 1\nnamed: int = 2\ntype Alias = int\n"
        "class Thing: ...\ndef make(): ...\nasync def amake(): ...\n_private = 1\nraise RuntimeError('imported')\n"
    )
    (unloaded / "inner" / "__init__.py").write_text("raise RuntimeError('imported')\n")
    (unloaded / "inner" / "leaf.py").write_text("DEEP = 1\n")
    (unloaded / "broken.py").write_text("def (\n")
    (unloaded / "not-a-name.py").write_text("")
    import custom_components

    monkeypatch.setattr(custom_components, "__path__", [*custom_components.__path__, str(tmp_path)])


def test_submodules_and_names_of_a_loaded_module():
    assert labels("import homeassistant.helpers.entity_reg") == ["entity_registry"]
    assert labels("from homeassistant.helpers import entity_reg") == ["entity_registry"]
    found = labels("from homeassistant.core import State")
    assert found is not None and "State" in found
    # Only a `from ... import` takes the names in a module.
    assert labels("import homeassistant.core.State") == []


def test_a_module_not_loaded_is_read_not_imported(package):
    before = set(sys.modules)
    assert labels("from custom_components.ha_repl_unl") == ["ha_repl_unloaded"]
    assert set(labels("from custom_components.ha_repl_unloaded import ") or ()) == {
        "Alias", "LIMIT", "Thing", "amake", "broken", "inner", "make", "named", "os", "to_json",
    }  # fmt: skip
    assert labels("from custom_components.ha_repl_unloaded.inner.leaf import D") == ["DEEP"]
    assert labels("from custom_components.ha_repl_unloaded.broken import ") == []
    assert set(sys.modules) == before


def test_nothing_else_is_answered():
    assert labels("import js") is None
    assert labels("from json import du") is None
    assert labels("from homeassistant.nothere import x") is None
    assert labels("hass.states.") is None


def test_more_than_the_limit_is_incomplete():
    found = complete_import("import homeassistant.components.", 10)
    assert found is not None
    assert len(found.items) == 10 and found.incomplete


def test_find_gives_up_on_a_namespace_it_cannot_follow(monkeypatch):
    def fails(name, path):
        raise KeyError(name)

    monkeypatch.setattr(imports.PathFinder, "find_spec", fails)
    assert labels("import homeassistant.not_loaded.x") is None
