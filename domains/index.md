# Domain Catalogue

Every domain that Home Assistant core uses, one for each integration that ships with it, and what else each is the domain of. A companion to the [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/index.md).

Work in progress

New, and being built up. Corrections are welcome in [Ideas](https://github.com/rhizomatics/homeassistant-repl/discussions/categories/ideas).

## What a Domain Is

A domain is the short name of an [integration](https://www.home-assistant.io/integrations/), such as `hue`, and Home Assistant's key for it: for its config entries, its entities and devices in their registries, and its code. Some are the first part of other names too:

- **Entities**: `light` in `light.kitchen`. Most integrations provide entities for these domains, not for their own: Philips Hue's lights are `light.*`, not `hue.*`
- **Actions**: `light` in `light.turn_on`, or `hue` in `hue.activate_scene`

*Config entry version* is the version of the settings an integration saves. When the first number goes up, Home Assistant migrates the saved settings, and an older version of the integration can no longer read them.

## How and Why

Home Assistant's documentation lists its integrations, but not what their domains are used for, nor what the next release adds or drops. This is built from core's source with the Event Catalogue, each week, without running any of it: from each integration's manifest, its action descriptions and the entity platforms it has. The few things that can't be found that way are in [`overrides.toml`](https://github.com/rhizomatics/homeassistant-repl/blob/main/dev/domains/overrides.toml).

Choosing a domain for an integration of your own? Check that it isn't here, including among the *upcoming* ones. A custom integration with the same domain as one of core's replaces it.

Home Assistant core only

Marketplace integrations, and any other custom component, have domains too, and aren't in the catalogue yet.

As of Home Assistant **2026.12.3**, the latest release that changed it: 1600 domains, 67 of them with entities of their own, and 353 with actions. On the dev branch, for an upcoming release: 4 upcoming, and 0 going.

Download: [CSV, for a spreadsheet](https://homeassistant-repl.rhizomatics.org.uk/domains/domains.csv) · [JSON](https://homeassistant-repl.rhizomatics.org.uk/domains/domains.json) · Follow: [RSS feed](https://homeassistant-repl.rhizomatics.org.uk/domains/rss.xml) of domains new, removed, upcoming, going and changed, each time the catalogue is updated

## Types

- **Device**: A single device for each config entry.
- **Hub**: A gateway to several devices or services.
- **Service**: A single service for each config entry.
- **Helper**: An entity that helps with automations, such as a group or a timer.
- **Entity**: A kind of entity, such as `light`, that other integrations provide.
- **System**: Part of Home Assistant itself.
- **Hardware**: The hardware Home Assistant runs on, or is plugged into it.
- **Virtual**: No code of its own, only a pointer to the integration that supports the product.
- **Not set**: Its manifest doesn't say. Home Assistant treats it as a hub.

## Catalogue

Click a column's heading to sort by it. Each domain links to its source, and each integration to its documentation.

The table is left out here: every domain, with its source, is in domains.json beside this page.
