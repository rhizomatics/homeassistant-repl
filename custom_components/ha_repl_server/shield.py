"""Entities kept from the shells that connect: hidden altogether, or there to
read but not to change, as the integration's options list them.

What a session is given goes through here. `hass` is a ShieldedHass, whose
`states` leaves hidden entities out and refuses to write a shielded one, and
whose `services` refuses an action that would reach one - by entity id, area,
device, floor, label, group or `all`. `obj` is built on that same `hass`, so
its actions are covered too, and gives a read-only entity as the ApiEntity
API mode would, with nothing on it to call. sql.py leaves the hidden ones'
rows out of the recorder's tables.

This guards against mistakes, by a person or an agent. It is no security
boundary: a session runs any Python inside Home Assistant, so code that sets
out to can find the real `hass`, and with it everything. Nor does it cover
what a client asks of Home Assistant's own API, as API mode does, which never
comes this way. Both are said in docs/configuration/server_install.md.

With nothing shielded, sessions have the real `hass`, and none of this runs.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Self, cast

from homeassistant.const import ATTR_ENTITY_ID, ENTITY_MATCH_ALL
from homeassistant.core import (
    Context,
    HomeAssistant,
    ServiceRegistry,
    ServiceResponse,
    State,
    StateMachine,
    callback,
    valid_entity_id,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import DATA_DOMAIN_ENTITIES
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids

from .const import HIDDEN_ENTITIES, READ_ONLY_ENTITIES


class ShieldedError(HomeAssistantError):
    """Refused, since it would change an entity shielded from shells."""


class Shield:
    """Which entities are shielded, and what that rules out."""

    def __init__(self, hidden: Iterable[str] = (), read_only: Iterable[str] = ()) -> None:
        self.hidden = {e for e in hidden if valid_entity_id(e)}
        # Hidden is the stronger of the two, for an entity listed as both.
        self.read_only = {e for e in read_only if valid_entity_id(e)} - self.hidden

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> Shield:
        return cls(options.get(HIDDEN_ENTITIES, ()), options.get(READ_ONLY_ENTITIES, ()))

    def __bool__(self) -> bool:
        return bool(self.hidden or self.read_only)

    def hides(self, entity_id: str) -> bool:
        return entity_id.lower() in self.hidden

    def covers(self, entity_id: str) -> bool:
        """Hidden or read-only: not to be changed, either way."""
        return entity_id.lower() in self.hidden or entity_id.lower() in self.read_only

    def rename(self, old: str, new: str) -> bool:
        """Follow an entity to its new id. False if it isn't shielded."""
        for ids in (self.hidden, self.read_only):
            if old in ids:
                ids.remove(old)
                ids.add(new)
                return True
        return False

    def check_write(self, entity_id: str) -> None:
        if self.covers(entity_id):
            raise ShieldedError(f"{entity_id} is shielded from shells, in this integration's options")

    @callback
    def check_action(self, hass: HomeAssistant, domain: str, service: str, data: Mapping[str, Any]) -> None:
        """Raise ShieldedError if the action would reach a shielded entity.

        `hass` is the real one. Refused as a whole, not run on the rest: an
        action that quietly did less than it was asked would be worse.
        """
        named = {e for text in _strings(data) for e in _entity_ids(text)}
        reached = named | self._targeted(hass, domain.lower(), data)
        found = {e for e in _with_members(hass, reached) if self.covers(e)}
        if not found:
            return
        # A hidden entity isn't given away, unless the caller named it.
        shown = sorted(e for e in found if e in self.read_only or e in named)
        if len(shown) < len(found):
            shown.append("an entity it can't see")
        raise ShieldedError(
            f"{domain}.{service} not run: it would reach {', '.join(shown)}, "
            "shielded from shells in this integration's options"
        )

    def _targeted(self, hass: HomeAssistant, domain: str, data: Mapping[str, Any]) -> set[str]:
        """The entities an action reaches without naming them, by `all` or
        by area, device, floor or label. An entity domain's own action, such
        as light.turn_on, passes over entities of other domains there."""
        target = dict(data)
        excluded: set[str] = set()
        if exclude := target.pop("exclude", None):
            excluded = _extract(hass, exclude)
        if data.get(ATTR_ENTITY_ID) in (ENTITY_MATCH_ALL, [ENTITY_MATCH_ALL]):
            found = self.hidden | self.read_only
        else:
            found = _extract(hass, target)
        if domain in hass.data.get(DATA_DOMAIN_ENTITIES, {}):
            found = {e for e in found if e.startswith(f"{domain}.")}
        return found - excluded


def _extract(hass: HomeAssistant, target: Any) -> set[str]:
    # Config and diagnostic entities too: whether an action reaches those by
    # area or device is up to the action.
    selected = async_extract_referenced_entity_ids(hass, TargetSelection(target), primary_entities_only=False)
    return selected.referenced | selected.indirectly_referenced


def _strings(value: Any) -> Iterator[str]:
    """Every string in an action's data, however deep, keys included: a
    scene's `entities` are keys. What a target is told to leave out isn't
    something it reaches."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key, item in value.items():
            if key == "exclude":
                continue
            yield from _strings(key)
            yield from _strings(item)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            yield from _strings(item)


def _entity_ids(text: str) -> Iterator[str]:
    """The entity ids a string is, on its own or as a comma-separated list,
    in any case, as Home Assistant takes them."""
    return (e for part in text.split(",") if valid_entity_id(e := part.strip().lower()))


def _with_members(hass: HomeAssistant, entity_ids: set[str]) -> set[str]:
    """These, with what each group or scene among them is made of, which
    they give as an `entity_id` attribute."""
    found: set[str] = set()
    waiting = list(entity_ids)
    while waiting:
        if (entity_id := waiting.pop()) in found:
            continue
        found.add(entity_id)
        if (state := hass.states.get(entity_id)) is not None:
            members = state.attributes.get(ATTR_ENTITY_ID)
            if isinstance(members, str):
                members = [members]
            if isinstance(members, (list, tuple, set, frozenset)):
                waiting.extend(m for m in members if isinstance(m, str))
    return found


def _share_slots(source: Any, copy: Any, cls: type) -> None:
    """Give `copy` the very objects `source` holds, so both are views of one
    thing. None of them is replaced after Home Assistant starts."""
    for slot in cast(Any, cls).__slots__:
        setattr(copy, slot, getattr(source, slot))


class ShieldedStates(StateMachine):
    """Home Assistant's own state machine, less the hidden entities, and
    refusing to write a shielded one."""

    __slots__ = ("_shield",)

    def __init__(self, states: StateMachine, shield: Shield) -> None:
        _share_slots(states, self, StateMachine)
        self._shield = shield

    @callback
    def async_entity_ids(self, domain_filter: str | Iterable[str] | None = None) -> list[str]:
        return [e for e in super().async_entity_ids(domain_filter) if not self._shield.hides(e)]

    @callback
    def async_entity_ids_count(self, domain_filter: str | Iterable[str] | None = None) -> int:
        return len(self.async_entity_ids(domain_filter))

    @callback
    def async_all(self, domain_filter: str | Iterable[str] | None = None) -> list[State]:
        return [s for s in super().async_all(domain_filter) if not self._shield.hides(s.entity_id)]

    def get(self, entity_id: str) -> State | None:
        return None if self._shield.hides(entity_id) else super().get(entity_id)

    @callback
    def async_remove(self, entity_id: str, context: Context | None = None) -> bool:
        self._shield.check_write(entity_id)
        return super().async_remove(entity_id, context)

    @callback
    def async_set_internal(self, entity_id: str, *args: Any, **kwargs: Any) -> None:
        # What set() and async_set() both come to.
        self._shield.check_write(entity_id)
        super().async_set_internal(entity_id, *args, **kwargs)


class ShieldedServices(ServiceRegistry):
    """Home Assistant's own actions, refusing one that would reach a
    shielded entity."""

    __slots__ = ("_shield",)

    def __init__(self, services: ServiceRegistry, shield: Shield) -> None:
        # `_hass` among them is the real one, which the action then runs with.
        _share_slots(services, self, ServiceRegistry)
        self._shield = shield

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, Any] | None = None,
        blocking: bool = False,
        context: Context | None = None,
        target: dict[str, Any] | None = None,
        return_response: bool = False,
    ) -> ServiceResponse:
        # call() comes to this too. Merged as Home Assistant's own does it.
        self._shield.check_action(self._hass, domain, service, {**(service_data or {}), **(target or {})})
        return await super().async_call(domain, service, service_data, blocking, context, target, return_response)


class ShieldedHass(HomeAssistant):
    """The same Home Assistant - it shares the real one's every attribute,
    so what is set on either is on both - but for `states` and `services`."""

    __slots__ = ("_services_view", "_states_view", "shield")

    def __new__(cls, hass: HomeAssistant, shield: Shield) -> Self:
        # Past HomeAssistant's own __new__, which would make this the one
        # async_get_hass() gives everything else.
        return object.__new__(cls)

    def __init__(self, hass: HomeAssistant, shield: Shield) -> None:
        self.__dict__ = hass.__dict__
        self.shield = shield
        self._states_view = ShieldedStates(hass.states, shield)
        self._services_view = ShieldedServices(hass.services, shield)

    # Properties, so they come before what the shared __dict__ has.

    @property
    def states(self) -> ShieldedStates:  # type: ignore[override]
        return self._states_view

    @property
    def services(self) -> ShieldedServices:  # type: ignore[override]
        return self._services_view


def shield_of(hass: HomeAssistant) -> Shield:
    """The shield `hass` was given with, or one that shields nothing."""
    return hass.shield if isinstance(hass, ShieldedHass) else _NOTHING


_NOTHING = Shield()
