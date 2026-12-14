"""Sensors on how the Live Server is used, to watch or automate on: how many
clients are connected and since when, when the last one left, the last
command that ran something, the sessions held, and the commands and bytes in
and out since Home Assistant started. See activity.py for what a client is,
and what's counted.

Who - user names, addresses, each client's detail - is not in any entity's
attributes, which every user can read, admin or not: it is served to admins
only, by the ha_repl_server/clients websocket command.

The last command and the last to leave are restored at a restart, which
would otherwise forget them just when they might be wanted: with who, kept
in the restore state's extra data rather than an attribute. The totals start
again from nothing, which `total_increasing` tells the statistics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntityDescription,
    SensorExtraStoredData,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .activity import Activity, Command
from .entity import ActivityEntity
from .session import HaReplConfigEntry, SessionManager

# Nothing is polled or fetched: each sensor is written when activity.py says
# something changed.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class HaReplSensorDescription(SensorEntityDescription):
    value: Callable[[Activity, SessionManager], StateType | datetime]
    attributes: Callable[[Activity, SessionManager], dict[str, Any]] = lambda _a, _m: {}


def _last_command(act: Activity, _manager: SessionManager) -> dict[str, Any]:
    if (command := act.last_command) is None:
        return {}
    return {"command_type": command.command_type, "session": command.session}


@dataclass
class _StoredWithUser(SensorExtraStoredData):
    """What RestoreSensor keeps, and who: the user who sent the last
    command, or was last to leave."""

    user: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {**super().as_dict(), "user": self.user}


SENSORS = (
    HaReplSensorDescription(
        key="clients",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda act, _m: len(act.clients),
    ),
    HaReplSensorDescription(
        key="connected_since",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda act, _m: act.connected_since,
    ),
    HaReplSensorDescription(
        key="last_disconnected",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda act, _m: act.last_disconnected,
    ),
    HaReplSensorDescription(
        key="last_command",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda act, _m: act.last_command.at if act.last_command else None,
        attributes=_last_command,
    ),
    HaReplSensorDescription(
        key="commands",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda act, _m: act.commands,
    ),
    HaReplSensorDescription(
        key="data_received",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.KIBIBYTES,
        suggested_display_precision=1,
        value=lambda act, _m: act.bytes_in,
    ),
    HaReplSensorDescription(
        key="data_sent",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.KIBIBYTES,
        suggested_display_precision=1,
        value=lambda act, _m: act.bytes_out,
    ),
    HaReplSensorDescription(
        key="sessions",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda _a, manager: len(manager.names),
        attributes=lambda _a, manager: {"names": manager.names},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaReplConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(HaReplSensor(entry, description) for description in SENSORS)


class HaReplSensor(ActivityEntity, RestoreSensor):
    entity_description: HaReplSensorDescription  # ty: ignore[incompatible-mutable-override]

    def __init__(self, entry: HaReplConfigEntry, description: HaReplSensorDescription) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        # Restored first, so the first state written has it
        await self._restore()
        await super().async_added_to_hass()

    async def _restore(self) -> None:
        """Pick up, after a restart, when the last client left and the last
        command came - unless something has happened since."""
        key = self.entity_description.key
        if key not in ("last_disconnected", "last_command"):
            return
        act = self._activity
        if (act.last_disconnected if key == "last_disconnected" else act.last_command) is not None:
            return
        data = await self.async_get_last_sensor_data()
        state = await self.async_get_last_state()
        extra = await self.async_get_last_extra_data()
        if data is None or not isinstance(data.native_value, datetime) or state is None:
            return
        attrs = state.attributes
        # Up to 1.3, who was an attribute
        user = (extra.as_dict().get("user") if extra else None) or attrs.get("user")
        if key == "last_disconnected":
            act.last_disconnected = data.native_value
            act.last_disconnected_user = user
        else:
            # 1.2.0 called `command_type` `command`
            command_type = attrs.get("command_type", attrs.get("command", ""))
            act.last_command = Command(data.native_value, user or "", command_type, attrs.get("session"))

    @property
    def extra_restore_state_data(self) -> SensorExtraStoredData:
        stored = super().extra_restore_state_data
        key, act = self.entity_description.key, self._activity
        if key == "last_disconnected":
            user = act.last_disconnected_user
        elif key == "last_command":
            user = act.last_command.user if act.last_command else None
        else:
            return stored
        return _StoredWithUser(stored.native_value, stored.native_unit_of_measurement, user)

    def _refresh(self) -> None:
        description = self.entity_description
        self._attr_native_value = description.value(self._activity, self._manager)
        self._attr_extra_state_attributes = description.attributes(self._activity, self._manager)
