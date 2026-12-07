"""Sensors of the Swiss Feed-in Compensation integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ch_feedin_compensation import RULES
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FeedinConfigEntry
from .const import DOMAIN
from .coordinator import FeedinCoordinator, FeedinData

PARALLEL_UPDATES = 0
PRICE_UNIT = "CHF/kWh"


def _round(value: Decimal | None, digits: int = 5) -> float | None:
    return None if value is None else float(round(value, digits))


def _price_attributes(data: FeedinData) -> dict[str, Any]:
    result = data.now
    rule = data.decision.rule
    attributes: dict[str, Any] = {
        "rule": rule.value,
        "legal_basis": RULES[rule].legal_basis,
        "minimum_chf_kwh": _round(data.minimum_chf_kwh),
        "notices": [n.value for n in data.decision.notices],
    }
    if result is not None:
        attributes |= {
            "status": result.status.value,
            "quarter": str(result.quarter),
            "reference_price_chf_kwh": _round(result.rmp_chf_kwh),
            "spot_chf_kwh": _round(result.spot_chf_kwh),
            "difference_chf_kwh": _round(result.difference_chf_kwh),
            "fx_chf_per_eur": _round(result.fx_chf_per_eur),
            "fx_source": result.fx_source,
        }
    return attributes


@dataclass(frozen=True, kw_only=True)
class FeedinSensorDescription(SensorEntityDescription):
    """Describe a sensor."""

    value_fn: Callable[[FeedinData], Any]
    attributes_fn: Callable[[FeedinData], dict[str, Any]] | None = None


SENSORS: tuple[FeedinSensorDescription, ...] = (
    FeedinSensorDescription(
        key="price",
        translation_key="price",
        native_unit_of_measurement=PRICE_UNIT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=4,
        value_fn=lambda d: _round(d.now.unit_price_chf_kwh) if d.now else None,
        attributes_fn=_price_attributes,
    ),
    FeedinSensorDescription(
        key="compensation_total",
        translation_key="compensation_total",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="CHF",
        suggested_display_precision=2,
        # No state class: the long-term statistic is the external statistic
        # written by the integration (avoids a second, uncorrected statistic).
        value_fn=lambda d: _round(d.total_chf, 4),
        attributes_fn=lambda d: {
            "demo_mode": d.demo_mode,
            "start_date": d.start_date.isoformat() if d.start_date else None,
        },
    ),
    FeedinSensorDescription(
        key="minimum_price",
        translation_key="minimum_price",
        native_unit_of_measurement=PRICE_UNIT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=4,
        value_fn=lambda d: _round(d.minimum_chf_kwh),
    ),
    FeedinSensorDescription(
        key="reference_price",
        translation_key="reference_price",
        native_unit_of_measurement=PRICE_UNIT,
        suggested_display_precision=4,
        value_fn=lambda d: _round(d.latest_rmp.chf_per_kwh) if d.latest_rmp else None,
        attributes_fn=lambda d: {
            "quarter": str(d.latest_quarter) if d.latest_quarter else None
        },
    ),
    FeedinSensorDescription(
        key="last_write",
        translation_key="last_write",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.last_write,
    ),
    FeedinSensorDescription(
        key="spot_price",
        translation_key="spot_price",
        native_unit_of_measurement=PRICE_UNIT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=4,
        entity_registry_enabled_default=False,
        value_fn=lambda d: _round(d.spot_now_chf_kwh),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FeedinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(FeedinSensor(coordinator, d) for d in SENSORS)


class FeedinSensor(CoordinatorEntity[FeedinCoordinator], SensorEntity):
    """Sensor backed by the coordinator."""

    _attr_has_entity_name = True
    entity_description: FeedinSensorDescription

    def __init__(
        self, coordinator: FeedinCoordinator, description: FeedinSensorDescription
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="Swiss Federal Office of Energy (data)",
            model="Feed-in compensation",
        )

    @property
    def available(self) -> bool:
        """Return whether data is available."""
        return self.coordinator.data is not None and super().available

    @property
    def native_value(self) -> Any:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional attributes."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)
