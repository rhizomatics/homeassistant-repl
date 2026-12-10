# AGENTS.md

Guidance for coding agents working in this repository. `CLAUDE.md` imports this file.

## Project Context

Home Assistant REPL is a developer shell for Home Assistant, in two parts released together:

- `src/homeassistant_repl/` - the `ha-repl` command-line client, published to PyPI as `homeassistant-repl`.
- `custom_components/ha_repl_server/` - the Live Server custom integration, from the Home Assistant Marketplace, that
  live and exec modes need on the Home Assistant they connect to. Strictly typed, and assessed against the
  [Home Assistant Integration Quality Scale](https://contributors.home-assistant.io/core/quality-scale/) in its
  `quality_scale.yaml`.

`plugin/skills/ha-repl/` is the agent skill published through the rhizomatics/agent-plugins marketplace: change it
when the commands it describes change.

It supports Home Assistant 2026.8 and later only, an exception to the usual six months, as it's for expert
developers. Ruff formats and lints, uv and mise manage dependencies and tools, mypy and ty check types, pytest tests and
codespell checks spelling. Documentation uses properdocs with the MaterialX theme, published to GitHub Pages at
homeassistant-repl.rhizomatics.org.uk. Design principles are in `docs/developer/design_principles.md`, proposals in
`docs/developer/rfcs/`.

## Testing

Tests need no running Home Assistant: the Live Server's tests use Home Assistant's own `pytest-homeassistant`, through
`tests/ha_testing.py`, which falls back to `pytest-homeassistant-custom-component` for the releases before 2026.11 that
CI still tests.

## Checking against a running Home Assistant

Check how the client and the Live Server really behave against a running instance rather than guessing from source,
with `ha-repl` itself. Use the development Home Assistant from `.devcontainer/` (`dev/setup.sh`, then `dev/run-ha.sh`
for Home Assistant on port 8123 with this checkout's `ha_repl_server`). Use any other instance only when the user asks,
and read-only unless told otherwise: live and exec modes run whatever they're given inside Home Assistant.

## Project Commands

- `uv sync` - install
- `uv run pytest` - run tests
- `uv run ruff check --fix` - lint and auto-fix
- `uv run ruff format` - format code
- `uv run mypy --explicit-package-bases --follow-untyped-imports src custom_components` - type check, as CI does
- `uv run ty check` - type check with ty
- `uv run codespell` - spell check
- `prek run` - check all staged files
- `uv run --group docs properdocs build` - build the documentation without starting a server
