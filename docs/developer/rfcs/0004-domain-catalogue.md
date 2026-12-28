# RFC0004 - Domain Catalogue

| Raised | Status | Closed | Implementation |
| --- | --- | --- | --- |
| 2026-12-28 | Partially Implemented | | Phase 0 done, Phase 1 in 1.5.1 |

A catalogue of Home Assistant's domains, core and Marketplace: what each one is, who claims it, and which are disputed. A companion to the Event Catalogue of [RFC0003](0003-event-assistance.md).

## Problem

Home Assistant uses an integration's domain as its identity, inside a running instance and in what it saves to disk. The manifest documentation calls it a "short, unique name" that "can never change". For core that's enforced, since a domain is a directory in one repository. For custom integrations it isn't: nothing allocates domains, and nothing records who has one.

So a domain is a key that isn't guaranteed to be unique. Wherever Home Assistant looks something up by domain, it assumes that the integration answering is the one that wrote the data.

## Where the Domain Is a Key

From the source of Home Assistant 2026.12.3. What happens to config entries, entities and devices has been reproduced on a running instance (see [Phase 0](#phase-0-reproduce-it)). The rest is from reading the code.

### Saved to Disk

These matter most, since they outlive the integration that wrote them.

| What | Key | If the domain changes hands |
| --- | --- | --- |
| Config entries, `config_entries.py` | `domain`, with no record of which repository or author created the entry | The new integration is given the old one's entries, see [below](#config-entries) |
| Entity registry, `helpers/entity_registry.py` | `(entity domain, integration domain, unique_id)` | The same `unique_id` takes over the existing entity, with its entity id, name and area. A different one leaves the old entity behind and creates a new one |
| Deleted entities, same file | The same three | A new entity that matches a deleted one has its settings restored, whoever made it |
| Device registry, `helpers/device_registry.py` | `(domain, identifier)`, by convention | As for entities: matching identifiers take over the device, others leave it behind |
| Integration's own storage, `helpers/storage.py` | Any string, often the domain | The new integration reads a file in the old one's format |

### In Memory

| What | Key | Effect of a clash |
| --- | --- | --- |
| Integration loader, `loader.py` | `domain` | One integration per domain. Custom is looked up first, so it hides core's |
| Config flow handlers, `HANDLERS` | `domain` | One flow per domain |
| `hass.data` | Any string, the domain by convention: a rough search finds it in 207 core integrations | Any integration can read or replace another's data |
| Actions, `ServiceRegistry` | `domain`, then action name | Registering an action that exists replaces it, with no warning, and an integration can register under any domain |
| Repairs issues | `(domain, issue_id)` | One replaces the other |
| Translations | `component.<domain>.…` | One set per domain |

### Outside Home Assistant

- **Install folder**: `custom_components/<domain>`, so there can only be one
- **Brand images**: one set per domain
- **Analytics**: custom integrations are counted by domain, so installs of a disputed domain can't be split between its claimants
- **Users' own configuration**: automations, scripts and dashboards refer to `<domain>.<action>`

### Config Entries

What happens to an existing entry depends on two numbers that the integrations' authors chose independently, in `ConfigEntry.async_migrate`:

| Saved entry's version | What Home Assistant does |
| --- | --- |
| Same as the new integration's | Hands over the data as it is, though it may have entirely different fields. Any passwords and tokens in it go to the other author's code |
| Lower | Runs the new integration's migration, written for its own older data. A migration that succeeds is saved, so going back may not work |
| Higher, by major version | Refuses to set up the entry, with a log message about versions that doesn't mention the real cause |

Only the last is caught, and only by accident. It's also the only one that's harmless: nothing is changed, so putting the first integration back restores everything.

## When It Happens

The Marketplace already refuses to install an integration if another installed repository has the same domain (`async_pre_install` in its `repositories/integration.py`). So two claimants from the Marketplace don't run side by side. What remains is one replacing another:

1. **Swapping** one Marketplace integration for another with the same domain, without first deleting its config entries
2. **Overriding core** with a custom integration of the same domain, or going back to core by removing it
3. **Core adopting a domain** that a custom integration already uses. The custom one carries on hiding core's
4. **Safe mode**, which loads no custom integrations. If core has the same domain, its integration is given the custom one's entries. If core's version is the higher, it migrates them and saves the result, and the custom integration no longer works after returning to normal mode
5. **Manual installs**, which the Marketplace's check doesn't see

Home Assistant has one mechanism for a deliberate handover: `MIGRATED_CUSTOM_INTEGRATIONS`, which rewrites config entries from one domain to another. Its only entry is `hacs` to `marketplace`.

## Disputed Domains

Measured on 2026-12-28, from the Marketplace's published index, Home Assistant's analytics and core 2026.12.3.

| | Count |
| --- | --- |
| Core integration domains | 1,600 |
| Marketplace repositories | 6,687 |
| Different domains among them | 6,630 |
| Domains claimed by more than one Marketplace repository | 56 |
| Marketplace domains that are also core domains | 50 |
| Custom domains in analytics | 7,982 |
| Of those, not in the Marketplace | 2,062 |
| Of those, also core domains | 798, of which 750 aren't in the Marketplace |

The 750 are probably mostly patched copies of core integrations, installed by hand.

Analytics is opt-in, so its counts are a minimum. It has about 78,000 installs of the 56 domains disputed within the Marketplace, and 38,000 custom installs of the 50 shared with core.

Disputes aren't all alike, and the catalogue should say which kind each one is:

| Kind | Example | Notes |
| --- | --- | --- |
| Unrelated | `scheduler`: `nielsfaber/scheduler-component` and `Smiley73/ha-scheduler` | A generic word, used for two different things |
| Same brand, different product | `aquarea`: Panasonic's cloud, and HeishaMon's local control | Entries can't be compatible |
| Rivals | `fordpass`, `petkit`, `dreo` | The same product, separate code. The likeliest to be swapped |
| Fork | `openplantbook`, `meross_cloud` | May well be compatible, until the two diverge |
| Core override | `goodwe`, described as an experimental version of core's | Often deliberate |
| Core virtual | `ariston`, `aeg`, `frigidaire` | Core's is only a pointer to another integration |

GitHub's fork flag only identifies some of these, since a copied repository isn't marked as a fork. The rest need a person's judgement, kept in an overrides file.

A dispute isn't an accusation. Between custom integrations, the page lists claimants neutrally, with no verdict on who is the rightful owner.

The exception is core, which always wins: a domain that core has is core's, and any custom integration using it is shown as overriding it. That's about ownership, not what runs, since Home Assistant loads the custom one if both are there. It applies to a domain on core's dev branch too, shown as core's from the release it's due in.

## What "Domain" Means

The word has several meanings, and the catalogue should show which apply:

- **Integration domain**: `hue`, `mqtt`. The identity this RFC is about
- **Entity domain**: `light`, `sensor`, the first part of an entity id. Core generates a list, `EntityPlatforms`, but it omits domains such as `automation` and `person`, whose entities aren't provided by other integrations
- **Action domain**: `light` in `light.turn_on`. Usually an integration domain, but nothing requires it
- **Event prefix**: `timer` in `timer.finished`, a convention only, covered by the Event Catalogue

## Proposal

### Phase 0: Reproduce It

On a disposable instance, swap one integration for another with the same domain, for each of the three version cases, and a core override in safe mode. Correct the tables above from what happens.

#### Phase 0, Findings

Run on 2026-12-28 with Home Assistant 2026.12.3, in a throwaway environment. Two made-up integrations, A and B, shared a domain and the `unique_id` of one of their entities. The entity's name, id and area were customised under A first.

| Case | Config entry | Going back to A |
| --- | --- | --- |
| Same version, B copes with missing fields | Loads. B is given A's host and token | Works |
| Same version, B needs a field of its own | `setup_error`, from a `KeyError` in B | Not tried. The saved data was unchanged |
| A at 1, B at 2 | Loads. B's migration replaced A's data, and its host and token are gone | `migration_error`: the data is lost |
| A at 3, B at 1 | `migration_error`, data untouched | Works |
| A's entry deleted first, then B set up afresh | Loads, with B's own data | Not tried |
| A overriding core's B, same version, started once in safe mode | B loads, and is given A's host and token | Works |
| A at 1 overriding core's B at 2, started once in safe mode | B's migration replaced A's data | `migration_error`: the data is lost |

In every case where B loaded:

- The entity with the shared `unique_id` became B's, keeping the id, name and area the user gave it, so automations and dashboards carry on with whatever B now reports. That's so even after A's entry was deleted first, since a deleted entity's settings are restored
- A's other entities stayed, as `unavailable`, unless its entry had been deleted
- The device became B's, with its name and manufacturer

`migration_error` is logged as `Config entry … has version 2 which is higher than the current version 1`. Nothing says that a different integration is now answering.

**Bambu Lab**, the real case: the `bambu_lab` on core's dev branch, copied into 2026.12.3, and the Marketplace's `greghesp/ha-bambulab` 3.0.2. There was no printer, so neither got as far as a connection.

| Change | Result |
| --- | --- |
| Custom (version 3) removed, leaving core's (version 1) | `migration_error`. Data untouched, and works again with the custom one back |
| Custom, started in safe mode | The same |
| Core's entry, then the custom one installed | `migration_error`: a `KeyError` for `device_type`, as the custom one takes it for its own version 1. Data untouched |

So its users are safe from data loss, by luck of the version numbers, and moving to core's means deleting the entry and adding it again. From the source, four of the printer's sensors have the same `unique_id` in both, `print_status`, `print_progress`, `current_layer` and `total_layers`, and on dual nozzle printers `active_nozzle` too. Those should keep their ids and names. The rest would be new entities.

### Phase 1: Core Domains

- `dev/domains/scan.py`, standard library only, reading each `manifest.json` rather than inferring from code. It writes `dev/domains/domains.json`
- For each domain: name, integration type, the meanings above that apply, the entity platforms it provides, whether it has actions, its config entry version, and its events, from the Event Catalogue
- Built in the Event Catalogue's weekly job, from the same download of core's source, release and dev branch. That download is already the whole `homeassistant` package, so it has the manifests, `services.yaml` files and generated lists this needs. Both catalogues then describe the same release and dev commit, and their links to each other can't disagree
- One pull request for both catalogues, opened if either changes. Each file is still left alone if nothing in it has changed but the release or line numbers
- The same approach to overrides as the Event Catalogue
- Upcoming and going domains, as the Event Catalogue has for events: those on core's dev branch but not in the release, and those in the release but gone from dev. Each is marked in the table, with a filter for them, and reported in the feed
- A page at `/domains/`, with the same table, filters, downloads and feed as `/events/`

#### Phase 1, As Built

- `dev/catalogues.py` scans each source tree once and builds both catalogues from it. `dev/domains/scan.py` uses the event scan's parsed modules, and adds about 5 seconds to the 76 that takes
- On Home Assistant 2026.12.3: 1,600 domains, 67 with entities of their own and 353 with actions, and 4 upcoming on the dev branch
- Entity domains are core's `EntityPlatforms` list, and those made with an `EntityComponent`. Two that do neither, `configurator` and `homematic`, are in `overrides.toml`
- Actions are those described in `services.yaml`. An integration that registers an action under another's domain, as `flux` does with `switch`, isn't shown as doing so
- `domains.json` has a line for each domain, so a change is easy to review
- The feed reports a change of name, type, major config entry version, or having entities or actions at all. Changes to an integration's platforms, actions and events are in the catalogue, but too frequent to be news
- One of the four upcoming domains, `bambu_lab`, is already used by a Marketplace integration with about 27,000 installs in analytics, and another, `dvla`, by one with about 600: the case Phase 2's early warning is for

### Phase 2: Marketplace Domains and Disputes

- Domain, repositories and install count, from the Marketplace index and analytics. No source is downloaded
- A disputed domains page: each claimant, the kind of dispute, and whether core is one of them
- A "is this domain taken?" lookup, for anyone naming an integration. It checks core's dev branch too, so a domain about to be used by core shows up
- Upcoming core domains that a Marketplace integration already uses, listed first: the authors and users affected have until the release to act
- Going core domains that a Marketplace integration also uses, since the dispute ends when core drops it
- The feed reports new disputes

### Phase 3: How Compatible Are They?

Only for disputed domains, about 160 repositories: read the config entry version from each claimant's source, and say which case in [Config Entries](#config-entries) a swap would hit. Whether `unique_id`s match is harder to find from source, and may have to be left unknown.

## Out of Scope

- Allocating or reserving domains, or settling disputes between custom integrations
- Changing how Home Assistant uses domains. The findings could support a proposal there, such as recording in a config entry which integration created it

## Alternatives Considered

- **Use the existing lists as they are.** Core's manifests, the Marketplace index, analytics and the brands repository each have part of it, but none was found that joins them or shows disputes
- **Marketplace disputes only, no core catalogue.** Smaller, and the most novel part, but 50 of the disputes are with core, so core's domains are needed anyway

## Risks

- The Marketplace index and analytics are other projects' files, with no known promise of a stable format or of permission to republish. Check both before Phase 2
- 6,687 repositories change constantly. A weekly pull request for every change would be noise, so Marketplace data may be better generated when the docs are built than checked in
- Authors may object to being listed as in dispute, hence the neutral wording between custom integrations, and a way to correct an entry

## Open Questions

1. Is Marketplace data checked in, or generated at build time?
2. Should `ha-repl` report on the instance it's connected to: custom integrations hiding core's, and config entries, entities or devices left behind by an integration that's gone?
3. Is a proposal to Home Assistant worthwhile, and if so, for a warning at install, or for recording an entry's origin? [Phase 0](#phase-0-findings) makes the case for safe mode in particular: a mode for finding faults shouldn't let core migrate a custom integration's entries

## Decisions

- 2026-12-28: The primary issue is where Home Assistant uses the domain as a key internally. Disputed domains are of interest in their own right
- 2026-12-28: The core catalogue is published first, then the Marketplace and disputed domains, rather than leading with the disputes
- 2026-12-28: The domain catalogue is computed in the same job as the Event Catalogue, from the same download of core, to save workflow time
- 2026-12-28: Claimants are listed neutrally, except that core always wins: a domain core has is core's
- 2026-12-28: Upcoming and going domains are shown from core's dev branch, as the Event Catalogue does for events
- 2026-12-28: The consequences of a swap are reproduced on a disposable instance before they're published as fact
- 2026-12-28: One weekly pull request covers both catalogues
- 2026-12-28: Reserving domains, settling disputes between custom integrations and changing Home Assistant are out of scope
- 2026-12-28: Events and domains each have a page, linked to each other
