"""Number platform for Flair Local Puck calibration and bounds."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_PUCK
from .coordinator import FlairLocalConfigEntry, FlairLocalHub, PuckState
from .entity import FlairLocalEntity, puck_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FlairLocalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Flair Local number entities."""
    hub = entry.runtime_data
    added_pucks: set[str] = set()

    @callback
    def _async_add_puck(puck_id: str) -> None:
        if puck_id in added_pucks:
            return
        added_pucks.add(puck_id)
        async_add_entities(
            [
                FlairLocalTempCalibrationNumber(hub, puck_id),
                FlairLocalSetpointBoundNumber(
                    hub, puck_id, key="sbl", name="Set Point Lower Limit", min_v=40, max_v=85
                ),
                FlairLocalSetpointBoundNumber(
                    hub, puck_id, key="sbh", name="Set Point Upper Limit", min_v=55, max_v=95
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


class FlairLocalTempCalibrationNumber(FlairLocalEntity, NumberEntity):
    """Temperature offset calibration (toc / 100.0 C) for a Flair Puck."""

    _attr_name = "Temperature Calibration"
    _attr_icon = "mdi:thermometer-lines"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = -10.0
    _attr_native_max_value = 10.0
    _attr_native_step = 0.1
    _attr_mode = NumberMode.BOX

    def __init__(self, hub: FlairLocalHub, puck_id: str) -> None:
        super().__init__(hub)
        self._puck_id = puck_id
        self._attr_unique_id = f"flair_local_{puck_id}_toc"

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
    def native_value(self) -> float | None:
        puck = self._puck
        return round(puck.toc / 100.0, 2) if puck else None

    async def async_set_native_value(self, value: float) -> None:
        await self._hub.async_set_puck_setting(self._puck_id, "toc", int(round(value * 100)))


class FlairLocalSetpointBoundNumber(FlairLocalEntity, NumberEntity):
    """Setpoint lower/upper bound (sbl/sbh, Fahrenheit) for a Flair Puck."""

    _attr_icon = "mdi:thermometer-chevron-up"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = UnitOfTemperature.FAHRENHEIT
    _attr_native_step = 1.0
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        hub: FlairLocalHub,
        puck_id: str,
        *,
        key: str,
        name: str,
        min_v: float,
        max_v: float,
    ) -> None:
        super().__init__(hub)
        self._puck_id = puck_id
        self._setting_key = key
        self._attr_name = name
        self._attr_native_min_value = min_v
        self._attr_native_max_value = max_v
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
    def native_value(self) -> float | None:
        puck = self._puck
        return float(getattr(puck, self._setting_key)) if puck else None

    async def async_set_native_value(self, value: float) -> None:
        await self._hub.async_set_puck_setting(self._puck_id, self._setting_key, int(round(value)))
