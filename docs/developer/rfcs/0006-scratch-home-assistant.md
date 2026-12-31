---
icon: material/flask-outline
description: "ha-repl scratch - a throwaway Home Assistant in one command, for developers and coding agents with no development instance."
---

# RFC0006 - A Scratch Home Assistant

| Raised | Status | Closed | Implementation |
| --- | --- | --- | --- |
| 2026-12-31 | Implemented | 2026-12-31 | 1.7.0 |

`ha-repl scratch`: start a throwaway Home Assistant on the developer's own machine, with demo devices, the Live Server and a token, use it, and delete it. How to use it is in [Scratch Home Assistant](../../usage/scratch.md).

## Problem

`ha-repl` needs a Home Assistant, and everything it says about safety is to use one that isn't running a home. Getting one is the hard part:

- A new Home Assistant needs a user, a token, the Live Server and some devices before `ha-repl exec` works
- A coding agent with the skill, and no server set, can only stop and ask. In a trial on 2026-12-31 that's what happened: the agent found the skill, ran `doctor`, and had nowhere to go
- Every integration's repo ends up with its own scripts to do this

## Proposal

Home Assistant is a Python package, so an ordinary virtual environment is enough. `ha-repl scratch start` makes one with `uv`, configures it, creates its owner and a token through Home Assistant's own onboarding API, and waits until its devices are there.

- **It stops itself.** A small runner process is left behind, which starts Home Assistant again when asked to, and stops and deletes it when its time is up
- **One for each project**, by git repository or worktree, in `~/.local/state/ha-repl/scratch/`
- **`--server scratch`** works without configuring it. It's the default only when there's no server and no token set, so it can't take the place of one
- **The Live Server** is the one released with the client, downloaded from its GitHub release, or a checkout's own with `--component`

### What Was Found in Building It

- Home Assistant installs an integration's requirements as it loads it. On a machine with nothing cached, the demo devices then failed to load, since `demo/camera.py` needs what `camera` requires, and `demo`'s manifest doesn't say so. So requirements are installed first, going by an integration's platforms as well as its manifest
- Answering all of the onboarding steps makes Home Assistant set up a weather forecast, radio and speech, which use services outside. Only the owner is made, and the other steps are stored as done
- A process id can come to be another process's. A file lock, held by the runner and by Home Assistant, says whether one is running

## What It Doesn't Do

- Isolate anything. The integration runs as the user, as it does under `pytest`
- Run on Windows, as Home Assistant doesn't. WSL works
- Run add-ons or an MQTT broker, or let other machines connect

## Alternatives Considered

- **A container.** Closer to how many people run Home Assistant, but it needs Docker or similar, which agents' machines often don't have, and still needs a user, a token and the Live Server
- **`dev/setup.sh`**, which this repo has already. Right for working on `ha-repl` itself, but it's a checkout's scripts, with a known password and no end to it
- **Tests' `hass` fixture.** Better for tests. It has no web server, recorder or devices, so isn't something to explore
- **The Live Server inside the client's own package.** No download, but everyone who uses only API mode would have it too

## Decisions

- 2026-12-31: Called `scratch`. `sandbox` would promise isolation that isn't there
- 2026-12-31: It lasts 4 hours unless told otherwise
- 2026-12-31: An agent may start one without asking, as it's local, temporary and holds nothing real
