---
icon: material/compass-outline
description: "Finding out what Home Assistant really does by asking one that's running - what an action changes, and which methods are called in what order - where the source doesn't make it clear."
---

# Exploring from the Inside

Some of what Home Assistant does isn't clear from its source: it depends on what is loaded, on which class overrides what, and on the order things happen in. It's often quicker to ask one that's running.

Use a [scratch Home Assistant](scratch.md) for this. Nothing is at stake there, so you can go further than looking, and it has the demo devices these examples use:

```bash
ha-repl scratch start
```

## What an Action Really Does

What does a light make of a colour it's given?

```bash
ha-repl exec - <<'PY'
await hass.services.async_call("light", "turn_on", {"entity_id": "light.bed_light", "rgb_color": [255, 128, 0]}, blocking=True)
{str(k): v for k, v in hass.states.get("light.bed_light").attributes.items() if "color" in k}
PY
```

The answer has the colour converted to `hs_color` and `xy_color`, and `color_mode` changed to `hs`.

## What Is Called, and in What Order

Which of an entity's own methods does Home Assistant call for that, and in what order? Wrap them, and see:

```bash
ha-repl exec - <<'PY'
async def order(hass, entity_id):
    entity = hass.data["entity_components"]["light"].get_entity(entity_id)
    called = []
    for name in dir(type(entity)):
        method = getattr(entity, name) if name.startswith("async_") else None
        if callable(method):
            def watched(*args, _name=name, _method=method, **kwargs):
                called.append(_name)
                return _method(*args, **kwargs)
            setattr(entity, name, watched)
    await hass.services.async_call("light", "turn_on", {"entity_id": entity_id}, blocking=True)
    return called

await order(hass, "light.kitchen_lights")
PY
```

```
['async_request_call', 'async_set_context', 'async_turn_on', 'async_write_ha_state']
```

## Going Further

- `ha-repl scratch restart` puts everything you've changed in memory back as it was
- For the object tree, `show()`, and `thing??` for a link to the source, use [the live shell](modes/live_mode.md).
- To do the same with your own integration, [start one with it in](scratch.md#with-your-integration)
