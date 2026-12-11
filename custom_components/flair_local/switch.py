"""Switch platform for Flair Local (Vent Pairing / Setup Mode and Vent LED Identify)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_PUCK, SIGNAL_NEW_VENT
from .coordinator import FlairLocalConfigEntry, FlairLocalHub, PuckState, VentState
from .entity import FlairLocalEntity, puck_device_info, vent_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FlairLocalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Flair Local switches."""
    hub = entry.runtime_data
    added_pucks: set[str] = set()
    added_vents: set[str] = set()

    @callback
    def _async_add_puck(puck_id: str) -> None:
        if puck_id in added_pucks:
            return
        added_pucks.add(puck_id)
        async_add_entities([FlairLocalSetupModeSwitch(hub, puck_id)])

    @callback
    def _async_add_vent(vent_id: str) -> None:
        if vent_id in added_vents:
            return
        added_vents.add(vent_id)
        async_add_entities([FlairLocalVentIdentifySwitch(hub, vent_id)])

    for pid in list(hub.pucks):
        _async_add_puck(pid)
    for vid in list(hub.vents):
        _async_add_vent(vid)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_NEW_PUCK}_{entry.entry_id}", _async_add_puck
        )
    )
    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_NEW_VENT}_{entry.entry_id}", _async_add_vent
        )
    )


class FlairLocalSetupModeSwitch(FlairLocalEntity, SwitchEntity):
    """Controls 915 MHz RF Setup Mode (smo) on a Gateway Puck to pair new vents locally."""

    _attr_name = "Vent Pairing Mode"
    _attr_icon = "mdi:radio-tower"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hub: FlairLocalHub, puck_id: str) -> None:
        super().__init__(hub)
        self._puck_id = puck_id
        self._attr_unique_id = f"flair_local_{puck_id}_setup_mode"

    @property
    def _puck(self) -> PuckState | None:
        return self._hub.pucks.get(self._puck_id)

    @property
    def device_info(self):
        puck = self._puck
        return puck_device_info(puck) if puck else None

    @property
    def available(self) -> bool:
        puck = self._puck
        return bool(puck and puck.is_available)

    @property
    def is_on(self) -> bool | None:
        puck = self._puck
        return puck.smo if puck else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._hub.async_set_puck_setup_mode(self._puck_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._hub.async_set_puck_setup_mode(self._puck_id, False)


class FlairLocalVentIdentifySwitch(FlairLocalEntity, SwitchEntity):
    """Lights up a Smart Vent's LED bar pattern (lst) for physical identification."""

    _attr_name = "Identify LED"
    _attr_icon = "mdi:led-on"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hub: FlairLocalHub, vent_id: str) -> None:
        super().__init__(hub)
        self._vent_id = vent_id
        self._attr_unique_id = f"flair_local_{vent_id}_identify_led"

    @property
    def _vent(self) -> VentState | None:
        return self._hub.vents.get(self._vent_id)

    @property
    def device_info(self):
        vent = self._vent
        return vent_device_info(self._hub, vent) if vent else None

    @property
    def available(self) -> bool:
        vent = self._vent
        return bool(vent and vent.is_available)

    @property
    def is_on(self) -> bool | None:
        vent = self._vent
        return vent.identify_led if vent else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._hub.async_set_vent_identify(self._vent_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._hub.async_set_vent_identify(self._vent_id, False)
