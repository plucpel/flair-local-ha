"""Base entity helpers for Flair Local."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .coordinator import FlairLocalHub, PuckState, VentState


def puck_device_info(puck: PuckState) -> DeviceInfo:
    """Return DeviceInfo for a Flair Gateway Puck."""
    sw_parts = []
    if puck.fvs is not None:
        sw_parts.append(f"subghz:{puck.fvs}")
    if puck.fvw is not None:
        sw_parts.append(f"wifi:{puck.fvw}")
    return DeviceInfo(
        identifiers={(DOMAIN, puck.device_id)},
        manufacturer="Flair",
        model="Gateway Puck (Local)",
        name=f"Flair Puck {puck.short_id}",
        sw_version=" ".join(sw_parts) if sw_parts else None,
        hw_version=str(puck.mve) if puck.mve is not None else None,
    )


def vent_device_info(hub: FlairLocalHub, vent: VentState) -> DeviceInfo:
    """Return DeviceInfo for a Flair Smart Vent."""
    via_device = None
    if hub.pucks:
        first_puck_id = next(iter(hub.pucks))
        via_device = (DOMAIN, first_puck_id)
    return DeviceInfo(
        identifiers={(DOMAIN, vent.device_id)},
        manufacturer="Flair",
        model=f"Smart Vent v{vent.mve}" if vent.mve else "Smart Vent (Local)",
        name=f"Flair Vent {vent.short_id}",
        sw_version=str(vent.fvs) if vent.fvs is not None else None,
        via_device=via_device,
    )


class FlairLocalEntity(Entity):
    """Base class for Flair Local push entities."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: FlairLocalHub) -> None:
        self._hub = hub

    async def async_added_to_hass(self) -> None:
        """Subscribe to hub updates when added to Home Assistant."""
        self.async_on_remove(self._hub.async_add_listener(self.async_write_ha_state))
