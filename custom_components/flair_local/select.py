"""Select platform for Flair Local Puck display settings."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DISPLAY_COLORS, SIGNAL_NEW_PUCK, TEMPERATURE_SCALES
from .coordinator import FlairLocalConfigEntry, FlairLocalHub, PuckState
from .entity import FlairLocalEntity, puck_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FlairLocalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Flair Local select entities."""
    hub = entry.runtime_data
    added_pucks: set[str] = set()

    @callback
    def _async_add_puck(puck_id: str) -> None:
        if puck_id in added_pucks:
            return
        added_pucks.add(puck_id)
        async_add_entities(
            [
                FlairLocalPuckSelect(
                    hub,
                    puck_id,
                    key="tds",
                    name="Temperature Scale",
                    options=TEMPERATURE_SCALES,
                    icon="mdi:temperature-celsius",
                ),
                FlairLocalPuckSelect(
                    hub,
                    puck_id,
                    key="pdc",
                    name="Background Color",
                    options=DISPLAY_COLORS,
                    icon="mdi:invert-colors",
                ),
            ]
        )

    for pid in list(hub.pucks):
        _async_add_puck(pid)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_NEW_PUCK}_{entry.entry_id}", _async_add_puck
        )
    )


class FlairLocalPuckSelect(FlairLocalEntity, SelectEntity):
    """Select entity for a Flair Puck display setting."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        hub: FlairLocalHub,
        puck_id: str,
        *,
        key: str,
        name: str,
        options: list[str],
        icon: str,
    ) -> None:
        super().__init__(hub)
        self._puck_id = puck_id
        self._setting_key = key
        self._attr_name = name
        self._attr_options = options
        self._attr_icon = icon
        self._attr_unique_id = f"flair_local_{puck_id}_{key}"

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
    def current_option(self) -> str | None:
        puck = self._puck
        if puck is None:
            return None
        val = getattr(puck, self._setting_key, None)
        return str(val) if val in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        await self._hub.async_set_puck_setting(self._puck_id, self._setting_key, option)
