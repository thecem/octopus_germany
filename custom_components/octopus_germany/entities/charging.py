"""Charging-related sensor entities for the Octopus Germany integration."""

from __future__ import annotations

import contextlib
import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy
from homeassistant.helpers.restore_state import RestoreEntity

from custom_components.octopus_germany.data_processing import (
    get_electricity_meter_type,
)
from custom_components.octopus_germany.entity import (
    OctopusEntity,
)
from custom_components.octopus_germany.entity import (
    get_account_device_info as _get_account_device_info,
)
from custom_components.octopus_germany.smartflex.sessions import (
    OctopusSmartChargingSessionsSensor,
)

if TYPE_CHECKING:
    from homeassistant.helpers.device_registry import DeviceInfo

    from custom_components.octopus_germany.coordinator import OctopusDataCoordinator

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "OctopusElectricitySmartMeterReadingsSensor",
    "OctopusSmartChargingSessionsSensor",
]


class OctopusElectricitySmartMeterReadingsSensor(
    OctopusEntity, SensorEntity, RestoreEntity
):
    """Sensor for previous-day accumulative electricity smart meter consumption."""

    def __init__(
        self, account_number: str, coordinator: OctopusDataCoordinator
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._account_number = account_number

        # Use fallback values during initialization.
        # Values are refreshed once coordinator data is available.
        self._attr_name = "Previous Accumulative Electricity Consumption"
        self._attr_unique_id = (
            f"octopus_germany_electricity_{account_number}_"
            "previous_accumulative_consumption"
        )
        self._attr_icon = "mdi:lightning-bolt"
        self._attr_device_class = SensorDeviceClass.ENERGY
        self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
        self._attr_state_class = SensorStateClass.TOTAL

        # Base attributes - will be updated when data is available
        self._attributes = {
            "account_number": account_number,
            "is_smart_meter": True,
        }

        self._state = None
        self._last_reset = None
        self._meter_info_cached = None

    def _get_meter_info(self) -> dict:
        """Get meter information from coordinator data."""
        if (
            self.coordinator.data
            and self._account_number in self.coordinator.data
            and "meter" in self.coordinator.data[self._account_number]
        ):
            return self.coordinator.data[self._account_number]["meter"]
        return {}

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        meter_info = self._get_meter_info()
        if meter_info and meter_info.get("number"):
            meter_number = meter_info["number"]
            return f"Previous Accumulative Electricity Consumption ({meter_number})"
        return "Previous Accumulative Electricity Consumption"

    @property
    def entity_registry_enabled_default(self) -> bool:
        """Return if the entity should be enabled when first added."""
        # Always enable - data availability will be handled by the available property
        return True

    @property
    def native_value(self) -> float | None:
        """Return the total consumption for the previous available day."""
        if (
            self.coordinator.data
            and self._account_number in self.coordinator.data
            and "electricity_smart_meter_readings"
            in self.coordinator.data[self._account_number]
        ):
            readings = self.coordinator.data[self._account_number][
                "electricity_smart_meter_readings"
            ]
            if readings and len(readings) > 0:
                # Calculate total consumption for the day, converting values to float
                total_consumption = 0.0
                for reading in readings:
                    value = reading.get("value", 0)
                    try:
                        # Convert string or numeric value to float
                        if isinstance(value, str):
                            total_consumption += float(value)
                        else:
                            total_consumption += float(value or 0)
                    except ValueError, TypeError:
                        # Skip invalid values
                        continue
                return round(total_consumption, 3)
        return None

    @property
    def last_reset(self) -> datetime | None:
        """Return the time when the sensor was last reset."""
        return self._last_reset

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return detailed attributes following Octopus Energy pattern."""
        if (
            self.coordinator.data
            and self._account_number in self.coordinator.data
            and "electricity_smart_meter_readings"
            in self.coordinator.data[self._account_number]
        ):
            readings = self.coordinator.data[self._account_number][
                "electricity_smart_meter_readings"
            ]
            if readings:
                # Calculate totals and create detailed breakdown
                total_consumption = 0.0
                for reading in readings:
                    value = reading.get("value", 0)
                    try:
                        # Convert string or numeric value to float
                        if isinstance(value, str):
                            total_consumption += float(value)
                        else:
                            total_consumption += float(value or 0)
                    except ValueError, TypeError:
                        # Skip invalid values
                        continue

                # Create charges array similar to Octopus Energy
                charges = []
                for reading in readings:
                    value = reading.get("value", 0)
                    try:
                        # Convert to float for consistency
                        if isinstance(value, str):
                            consumption_value = float(value)
                        else:
                            consumption_value = float(value or 0)
                    except ValueError, TypeError:
                        consumption_value = 0.0

                    charges.append(
                        {
                            "start": reading.get("start_time"),
                            "end": reading.get("end_time"),
                            "consumption": consumption_value,
                        }
                    )

                # Get date information
                date_info = self.coordinator.data[self._account_number].get(
                    "electricity_smart_meter_readings_date"
                )
                date_label = self.coordinator.data[self._account_number].get(
                    "electricity_smart_meter_readings_label", "previous day"
                )

                # Get meter info for attributes
                meter_info = self._get_meter_info()

                # Update base attributes with current data
                self._attributes.update(
                    {
                        "meter_id": meter_info.get("id"),
                        "meter_number": meter_info.get("number"),
                        "meter_type": get_electricity_meter_type(meter_info),
                        "total": round(
                            total_consumption, 6
                        ),  # More precision for total
                        "total_readings": len(readings),
                        "reading_date": date_info,
                        "reading_period": date_label,
                        "charges": charges,
                        "data_last_retrieved": self.coordinator.data[
                            self._account_number
                        ].get("last_updated"),
                    }
                )

                # Set last reset time to start of the day
                if readings and readings[0].get("start_time"):
                    try:
                        first_reading_time = datetime.fromisoformat(
                            readings[0]["start_time"]
                        )
                        self._last_reset = first_reading_time.replace(
                            hour=0, minute=0, second=0, microsecond=0
                        )
                    except ValueError, TypeError:
                        pass

                return self._attributes

        return self._attributes

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return (
            self.coordinator is not None
            and self.coordinator.last_update_success
            and isinstance(self.coordinator.data, dict)
            and self._account_number in self.coordinator.data
        )

    async def async_added_to_hass(self) -> None:
        """Call when entity about to be added to hass."""
        await super().async_added_to_hass()

        # Restore previous state if available
        if (
            state := await self.async_get_last_state()
        ) is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            with contextlib.suppress(ValueError, TypeError):
                self._state = float(state.state)

            # Restore attributes
            if state.attributes:
                self._attributes.update(state.attributes)

        _LOGGER.debug("Restored smart meter sensor state: %s", self._state)

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return _get_account_device_info(self._account_number)
