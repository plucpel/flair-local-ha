"""Cover platform for Flair Local Smart Vents."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_VENT
from .coordinator import FlairLocalConfigEntry, FlairLocalHub, VentState
from .entity import FlairLocalEntity, vent_device_info

# Flair vents frequently report 99% when commanded to 100%.
_POSITION_TOLERANCE = 2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FlairLocalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Flair Local vent covers from a config entry."""
    hub = entry.runtime_data
    added: set[str] = set()

    @callback
    def _async_add_vent(vent_id: str) -> None:
        if vent_id in added:
            return
        added.add(vent_id)
        async_add_entities([FlairLocalVentCover(hub, vent_id)])

    for vid in list(hub.vents):
        _async_add_vent(vid)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            f"{SIGNAL_NEW_VENT}_{entry.entry_id}",
            _async_add_vent,
        )
    )


class FlairLocalVentCover(FlairLocalEntity, CoverEntity):
    """Flair Smart Vent damper supporting both standard and tilt cover controls."""

    _attr_device_class = CoverDeviceClass.DAMPER
    _attr_name = "Vent"
    _attr_supported_features = (
        CoverEntityFeature.OPEN
        | CoverEntityFeature.CLOSE
        | CoverEntityFeature.SET_POSITION
        | CoverEntityFeature.OPEN_TILT
        | CoverEntityFeature.CLOSE_TILT
        | CoverEntityFeature.SET_TILT_POSITION
    )

    def __init__(self, hub: FlairLocalHub, vent_id: str) -> None:
        super().__init__(hub)
        self._vent_id = vent_id
        self._attr_unique_id = f"flair_local_{vent_id}_vent"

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
    def _effective_position(self) -> int | None:
        vent = self._vent
        if vent is None:
            return None
        if vent.pop is not None:
            return int(vent.pop)
        if vent.target_pop is not None:
            return int(vent.target_pop)
        return None

    @property
    def current_cover_position(self) -> int | None:
        return self._effective_position

    @property
    def current_cover_tilt_position(self) -> int | None:
        return self._effective_position

    @property
    def is_closed(self) -> bool | None:
        pos = self._effective_position
        if pos is None:
            return None
        return pos <= _POSITION_TOLERANCE

    @property
    def is_opening(self) -> bool | None:
        vent = self._vent
        if vent is None or vent.target_pop is None or vent.pop is None:
            return False
        return vent.target_pop > vent.pop + _POSITION_TOLERANCE

    @property
    def is_closing(self) -> bool | None:
        vent = self._vent
        if vent is None or vent.target_pop is None or vent.pop is None:
            return False
        return vent.target_pop < vent.pop - _POSITION_TOLERANCE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        vent = self._vent
        if vent is None:
            return {}
        return {
            "vent_uuid": vent.device_id,
            "target_position": vent.target_pop,
            "reported_position": vent.pop,
            "firmware_version": vent.fvs,
            "hardware_version": vent.mve,
            "last_seen": vent.last_seen.isoformat() if vent.last_seen else None,
        }

    async def async_open_cover(self, **kwargs: Any) -> None:
        await self._hub.async_set_vent_position(self._vent_id, 100)

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self._hub.async_set_vent_position(self._vent_id, 0)

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        if ATTR_POSITION in kwargs:
            await self._hub.async_set_vent_position(self._vent_id, int(kwargs[ATTR_POSITION]))

    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        await self._hub.async_set_vent_position(self._vent_id, 100)

    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        await self._hub.async_set_vent_position(self._vent_id, 0)

    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        if ATTR_TILT_POSITION in kwargs:
            await self._hub.async_set_vent_position(self._vent_id, int(kwargs[ATTR_TILT_POSITION]))
