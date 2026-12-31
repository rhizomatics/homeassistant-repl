---
title: Design Principles
icon: material/compass-outline
description: Guiding principles for the design and implementation of Home Assistant REPL, including what it intentionally not do.
---

1. Safe-ish by default, full power for those who can handle it
2. No pickling unless unavoidable
   - SQL results are sent back to client as `feather` Apache Arrow dataframes
   - Home Assistant API calls as REST API and interpreted on client
   - `hass` needs client side objects serialized when arguments, and server-side responses
3. Maximum freedom for the developer on the client, maximum restrictions on the server side
   - No limits on memory, CPU, package loading, (within reason) Python versions on the client side REPL. 
   - Server side code is all regrettable, every dependency brings some extra risk to the running instance
4. Agents are first-class users. They can benefit from real world feedback of code and ideas, so live mode is likely to be the most useful, and also the most dangerous unless restricted to devcontainer type environments.
   - In commercial environments, cloning - ideally CoW or zero-copy style - of
   production environments to development ones is a common way to get realistic
   or even repro environments accessible safely.
5. What it isn't and won't attempt to converge on:
- A general MCP server, or any other way for an agent to run a home. There are others for that. `ha-repl`'s tools are for developing and debugging: turning on a light is in scope as part of testing an integration that controls lights, not for its own sake. A new tool or option has to earn its place by that use
- Python debugger, though it may complement one
- pyscript - it focuses on actual python even at expense of general usability or home assistance access, no script execution support outside of the repl