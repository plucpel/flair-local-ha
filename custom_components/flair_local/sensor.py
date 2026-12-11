"""Sensor platform for Flair Local Pucks and Smart Vents."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_PUCK, SIGNAL_NEW_VENT
from .coordinator import (
    FlairLocalConfigEntry,
    FlairLocalHub,
    PuckState,
    VentState,
    decode_svo_voltage,
)
from .entity import FlairLocalEntity, puck_device_info, vent_device_info


@dataclass(frozen=True, kw_only=True)
class FlairPuckSensorDescription(SensorEntityDescription):
    """Describes a Flair Puck sensor."""

    value_fn: Callable[[PuckState], Any]


@dataclass(frozen=True, kw_only=True)
class FlairVentSensorDescription(SensorEntityDescription):
    """Describes a Flair Smart Vent sensor."""

    value_fn: Callable[[VentState], Any]


PUCK_SENSORS: tuple[FlairPuckSensorDescription, ...] = (
    FlairPuckSensorDescription(
        key="temperature",
        name="Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=2,
        value_fn=lambda p: round(p.dte / 100.0, 2)
        if p.dte is not None
        else (round(p.tem / 100.0, 2) if p.tem is not None else None),
    ),
    FlairPuckSensorDescription(
        key="raw_temperature",
        name="Internal Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        suggested_display_precision=2,
        value_fn=lambda p: round(p.tem / 100.0, 2) if p.tem is not None else None,
    ),
    FlairPuckSensorDescription(
        key="humidity",
        name="Humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda p: p.hum,
    ),
    FlairPuckSensorDescription(
        key="pressure",
        name="Pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.KPA,
        suggested_display_precision=2,
        value_fn=lambda p: round(p.pre / 100.0, 2) if p.pre is not None else None,
    ),
    FlairPuckSensorDescription(
        key="light",
        name="Ambient Light",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:brightness-6",
        value_fn=lambda p: p.lig,
    ),
    FlairPuckSensorDescription(
        key="voltage",
        name="Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=2,
        value_fn=lambda p: decode_svo_voltage(p.svo),
    ),
    FlairPuckSensorDescription(
        key="rssi",
        name="Wi-Fi RSSI",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda p: p.rss,
    ),
)

VENT_SENSORS: tuple[FlairVentSensorDescription, ...] = (
    FlairVentSensorDescription(
        key="duct_temperature",
        name="Duct Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=2,
        value_fn=lambda v: round(v.tem / 100.0, 2) if v.tem is not None else None,
    ),
    FlairVentSensorDescription(
        key="duct_pressure",
        name="Duct Pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.KPA,
        suggested_display_precision=2,
        value_fn=lambda v: round(v.pre / 100.0, 2) if v.pre is not None else None,
    ),
    FlairVentSensorDescription(
        key="voltage",
        name="Battery Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=2,
        value_fn=lambda v: decode_svo_voltage(v.svo),
    ),
    FlairVentSensorDescription(
        key="rssi",
        name="RF RSSI",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda v: v.rss,
    ),
    FlairVentSensorDescription(
        key="motor_run_time",
        name="Motor Run Time",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.mrt,
    ),
    FlairVentSensorDescription(
        key="motor_current",
        name="Motor Current",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.moc,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FlairLocalConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Flair Local sensors from a config entry."""
    hub = entry.runtime_data
    added_pucks: set[str] = set()
    added_vents: set[str] = set()

    @callback
    def _async_add_puck(puck_id: str) -> None:
        if puck_id in added_pucks:
            return
        added_pucks.add(puck_id)
        async_add_entities(
            FlairLocalPuckSensor(hub, puck_id, desc) for desc in PUCK_SENSORS
        )

    @callback
    def _async_add_vent(vent_id: str) -> None:
        if vent_id in added_vents:
            return
        added_vents.add(vent_id)
        async_add_entities(
            FlairLocalVentSensor(hub, vent_id, desc) for desc in VENT_SENSORS
        )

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


class FlairLocalPuckSensor(FlairLocalEntity, SensorEntity):
    """Sensor entity for a Flair Gateway Puck."""

    entity_description: FlairPuckSensorDescription

    def __init__(
        self,
        hub: FlairLocalHub,
        puck_id: str,
        description: FlairPuckSensorDescription,
    ) -> None:
        super().__init__(hub)
        self._puck_id = puck_id
        self.entity_description = description
        self._attr_unique_id = f"flair_local_{puck_id}_{description.key}"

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
    def native_value(self) -> Any:
        puck = self._puck
        return self.entity_description.value_fn(puck) if puck else None


class FlairLocalVentSensor(FlairLocalEntity, SensorEntity):
    """Sensor entity for a Flair Smart Vent."""

    entity_description: FlairVentSensorDescription

    def __init__(
        self,
        hub: FlairLocalHub,
        vent_id: str,
        description: FlairVentSensorDescription,
    ) -> None:
        super().__init__(hub)
        self._vent_id = vent_id
        self.entity_description = description
        self._attr_unique_id = f"flair_local_{vent_id}_{description.key}"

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
    def native_value(self) -> Any:
        vent = self._vent
        return self.entity_description.value_fn(vent) if vent else None
