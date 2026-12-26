"""Regression coverage for combined-price forecasts and Recorder serialization."""

from __future__ import annotations

# ruff: noqa: INP001
import asyncio
import json
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path  # noqa: TC003
from types import MappingProxyType
from typing import TYPE_CHECKING
from unittest.mock import Mock, patch

import homeassistant  # noqa: F401
from homeassistant.components.recorder.db_schema import (
    MAX_STATE_ATTRS_BYTES,
    StateAttributes,
)
from homeassistant.components.sensor import SensorStateClass
from homeassistant.components.sensor.recorder import _normalize_states
from homeassistant.config_entries import SOURCE_USER, ConfigEntries, ConfigEntry
from homeassistant.core import Event, HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.octopus_germany.entities.devices import (
    OctopusVehicleBatterySizeSensor,
)
from custom_components.octopus_germany.entities.electricity import (
    OctopusCombinedElectricityPriceSensor,
    OctopusElectricityPriceSensor,
    OctopusSection14aModuleSensor,
    OctopusVariableGridFeeSensor,
)
from custom_components.octopus_germany.entities.gas import OctopusGasBalanceSensor
from custom_components.octopus_germany.entity_migration import (
    migrate_legacy_device_entity_ids,
)

if TYPE_CHECKING:
    import pytest


def test_entity_module_compatibility_imports() -> None:
    """Keep legacy entity class imports bound to the same implementations."""
    from custom_components.octopus_germany.electricity import sensors as electricity
    from custom_components.octopus_germany.entities import (
        devices as old_devices,
    )
    from custom_components.octopus_germany.entities import (
        electricity as old_electricity,
    )
    from custom_components.octopus_germany.entities import gas as old_gas
    from custom_components.octopus_germany.entities.charging import (
        OctopusSmartChargingSessionsSensor,
    )
    from custom_components.octopus_germany.gas import sensors as gas
    from custom_components.octopus_germany.smartflex import devices, sessions

    for old_module, new_module in (
        (old_electricity, electricity),
        (old_gas, gas),
        (old_devices, devices),
    ):
        for name in old_module.__all__:
            assert getattr(old_module, name) is getattr(new_module, name)
    assert (
        OctopusSmartChargingSessionsSensor
        is sessions.OctopusSmartChargingSessionsSensor
    )


def test_device_identity_migration_preserves_legacy_customizations(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Keep both entity IDs and their settings when a UUID duplicate exists."""

    async def exercise() -> None:
        hass = HomeAssistant(str(tmp_path))
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        dr.async_setup(hass)
        await dr.async_load(hass, load_empty=True)
        await er.async_load(hass, load_empty=True)
        registry = er.async_get(hass)
        entry = ConfigEntry(
            domain="octopus_germany",
            title="Example",
            data={},
            options={},
            source=SOURCE_USER,
            version=1,
            minor_version=1,
            unique_id="example",
            discovery_keys=MappingProxyType({}),
            subentries_data=None,
        )
        try:
            with patch.object(
                hass.config_entries, "async_get_entry", return_value=entry
            ):
                legacy = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    "octopus_account_car_soc",
                    config_entry=entry,
                    suggested_object_id="custom_vehicle_battery",
                )
                legacy = registry.async_update_entity(
                    legacy.entity_id,
                    name="My battery",
                    icon="mdi:star",
                    disabled_by=er.RegistryEntryDisabler.USER,
                )
                original_id = legacy.entity_id
                duplicate = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    "octopus_account_device-1_soc",
                    config_entry=entry,
                    suggested_object_id="duplicate_vehicle_battery",
                )
                duplicate = registry.async_update_entity(
                    duplicate.entity_id, new_entity_id="sensor.my_current_battery"
                )
                old_capacity = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    "octopus_account_car_battery_size",
                    config_entry=entry,
                    suggested_object_id="legacy_capacity",
                )
                new_capacity = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    "octopus_account_device-1_battery_size",
                    config_entry=entry,
                    suggested_object_id="new_capacity",
                )
                registry.async_update_entity(new_capacity.entity_id, name="My capacity")
                direct = registry.async_get_or_create(
                    "switch",
                    "octopus_germany",
                    "octopus_account_car_smart_control",
                    config_entry=entry,
                    suggested_object_id="my_charging_switch",
                )
                direct = registry.async_update_entity(
                    direct.entity_id, name="My charging switch"
                )
                ambiguous = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    "octopus_other_car_soc",
                    config_entry=entry,
                    suggested_object_id="ambiguous_vehicle",
                )
                migrate_legacy_device_entity_ids(
                    hass,
                    entry,
                    {
                        "account": {"devices": [{"id": "device-1", "name": "Car"}]},
                        "other": {
                            "devices": [
                                {"id": "device-2", "name": "Car"},
                                {"id": "device-3", "name": "Car"},
                            ]
                        },
                    },
                    ["account", "other"],
                )
                migrated = registry.async_get(original_id)
                assert migrated is not None
                assert migrated.unique_id == "octopus_account_car_soc"
                assert migrated.name == "My battery"
                assert migrated.icon == "mdi:star"
                assert migrated.disabled_by is er.RegistryEntryDisabler.USER
                assert registry.async_get(duplicate.entity_id) is not None
                assert registry.async_get(old_capacity.entity_id) is not None
                assert registry.async_get(new_capacity.entity_id).name == "My capacity"
                migrated_switch = registry.async_get(direct.entity_id)
                assert migrated_switch is not None
                assert (
                    migrated_switch.unique_id
                    == "octopus_account_device-1_smart_control"
                )
                assert migrated_switch.name == "My charging switch"
                assert registry.async_get(ambiguous.entity_id).unique_id == (
                    "octopus_other_car_soc"
                )
        finally:
            await hass.async_stop()

    asyncio.run(exercise())
    assert "review the duplicate entries manually" in caplog.text


def test_electricity_names_preserve_registered_customizations(tmp_path: Path) -> None:
    """Renaming price and grid-fee entities preserves registry identity and settings."""

    async def exercise() -> None:
        hass = HomeAssistant(str(tmp_path))
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        dr.async_setup(hass)
        await dr.async_load(hass, load_empty=True)
        await er.async_load(hass, load_empty=True)
        registry = er.async_get(hass)
        config_entry = ConfigEntry(
            domain="octopus_germany",
            title="Example",
            data={},
            options={},
            source=SOURCE_USER,
            version=1,
            minor_version=1,
            unique_id="example",
            discovery_keys=MappingProxyType({}),
            subentries_data=None,
        )
        coordinator = Mock(last_update_success=True, data={})
        sensors = (
            (OctopusSection14aModuleSensor, "Section 14a Module", "14a_module"),
            (OctopusVariableGridFeeSensor, "Variable Grid Fee", "variable_grid_fee"),
            (
                OctopusCombinedElectricityPriceSensor,
                "Electricity Price with Variable Grid Fee",
                "electricity_price_with_variable_grid_fee",
            ),
            (OctopusElectricityPriceSensor, "Electricity Price", "electricity_price"),
            (OctopusGasBalanceSensor, "Gas Balance", "gas_balance"),
        )
        try:
            with patch.object(
                hass.config_entries, "async_get_entry", return_value=config_entry
            ):
                device = dr.async_get(hass).async_get_or_create(
                    config_entry_id=config_entry.entry_id,
                    identifiers={("octopus_germany", "account-test")},
                    name="Octopus Energy Germany (account-test)",
                )
                for index, (sensor_type, expected_name, unique_suffix) in enumerate(
                    sensors
                ):
                    sensor = sensor_type("account-test", coordinator)
                    expected_unique_id = f"octopus_account-test_{unique_suffix}"
                    legacy = registry.async_get_or_create(
                        "sensor",
                        "octopus_germany",
                        expected_unique_id,
                        config_entry=config_entry,
                        device_id=device.id,
                        suggested_object_id=f"legacy_{index}",
                        original_name=f"Octopus account-test {expected_name}",
                        has_entity_name=False,
                    )
                    custom_id = f"sensor.custom_{index}"
                    legacy = registry.async_update_entity(
                        legacy.entity_id,
                        new_entity_id=custom_id,
                        name=f"Custom {index}",
                        icon="mdi:star",
                        disabled_by=er.RegistryEntryDisabler.USER,
                    )
                    friendly_name = er.async_get_legacy_friendly_name(hass, legacy)
                    assert sensor.has_entity_name
                    assert sensor.name == expected_name
                    assert sensor.unique_id == expected_unique_id
                    updated = registry.async_get_or_create(
                        "sensor",
                        "octopus_germany",
                        expected_unique_id,
                        config_entry=config_entry,
                        device_id=device.id,
                        original_name=sensor.name,
                        has_entity_name=sensor.has_entity_name,
                    )
                    assert updated.entity_id == custom_id
                    assert updated.name == f"Custom {index}"
                    assert (
                        er.async_get_legacy_friendly_name(hass, updated)
                        == friendly_name
                    )
                    assert updated.icon == "mdi:star"
                    assert updated.disabled_by is er.RegistryEntryDisabler.USER

                vehicle_coordinator = Mock(
                    last_update_success=True,
                    data={
                        "account-test": {
                            "devices": [
                                {
                                    "id": "vehicle-test",
                                    "name": "Example vehicle",
                                    "deviceType": "ELECTRIC_VEHICLES",
                                    "vehicleVariant": {"batterySize": 77},
                                }
                            ]
                        }
                    },
                )
                vehicle_sensor = OctopusVehicleBatterySizeSensor(
                    "account-test", vehicle_coordinator, "vehicle-test"
                )
                assert vehicle_sensor.has_entity_name
                assert vehicle_sensor.name == "Battery Size"
                vehicle_device = dr.async_get(hass).async_get_or_create(
                    config_entry_id=config_entry.entry_id,
                    **vehicle_sensor.device_info.as_dict(),
                )
                vehicle_legacy = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    vehicle_sensor.unique_id,
                    config_entry=config_entry,
                    device_id=vehicle_device.id,
                    suggested_object_id="legacy_vehicle_battery_size",
                    original_name=("Octopus account-test Example vehicle Battery Size"),
                    has_entity_name=False,
                )
                vehicle_legacy = registry.async_update_entity(
                    vehicle_legacy.entity_id,
                    new_entity_id="sensor.custom_vehicle_battery_size",
                    name="Custom vehicle battery size",
                    icon="mdi:star",
                    disabled_by=er.RegistryEntryDisabler.USER,
                )
                vehicle_updated = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    vehicle_sensor.unique_id,
                    config_entry=config_entry,
                    device_id=vehicle_device.id,
                    original_name=vehicle_sensor.name,
                    has_entity_name=vehicle_sensor.has_entity_name,
                )
                assert vehicle_updated.entity_id == "sensor.custom_vehicle_battery_size"
                assert vehicle_updated.name == "Custom vehicle battery size"
                assert vehicle_updated.icon == "mdi:star"
                assert vehicle_updated.disabled_by is er.RegistryEntryDisabler.USER

                new_sensor = OctopusElectricityPriceSensor("new-account", coordinator)
                new_unique_id = new_sensor.unique_id
                assert new_unique_id is not None
                new_device = dr.async_get(hass).async_get_or_create(
                    config_entry_id=config_entry.entry_id,
                    identifiers={("octopus_germany", "new-account")},
                    name="Example account",
                )
                new_entry = registry.async_get_or_create(
                    "sensor",
                    "octopus_germany",
                    new_unique_id,
                    config_entry=config_entry,
                    device_id=new_device.id,
                    object_id_base=new_sensor.suggested_object_id,
                    original_name=new_sensor.name,
                    has_entity_name=new_sensor.has_entity_name,
                )
                assert er.async_get_full_entity_name(hass, new_entry) == (
                    "Example account Electricity Price"
                )
                dr.async_get(hass).async_update_device(
                    new_device.id, name_by_user="Renamed account"
                )
                assert er.async_get_full_entity_name(hass, new_entry) == (
                    "Renamed account Electricity Price"
                )
        finally:
            await hass.async_stop()

    asyncio.run(exercise())


class ElectricityPriceRecorderTest(unittest.TestCase):
    """Verify price statistics and forecast recording."""

    def test_price_statistics_use_measurement_and_price_unit(self) -> None:
        """Check Home Assistant retains the price unit for new statistics."""
        sensor = OctopusElectricityPriceSensor(
            "account-test", Mock(last_update_success=True, data={})
        )
        self.assertIsNone(sensor.device_class)
        self.assertEqual(sensor.state_class, SensorStateClass.MEASUREMENT)
        state = State(
            "sensor.test_price",
            "0.25",
            {
                "unit_of_measurement": sensor.native_unit_of_measurement,
                "state_class": sensor.state_class,
            },
        )
        states = [(0.25, state)]
        unit_class, unit, normalized = _normalize_states(
            Mock(data={}), {}, states, state.entity_id, None
        )
        self.assertIsNone(unit_class)
        self.assertEqual(unit, "€/kWh")
        self.assertEqual(normalized, states)

    def test_dynamic_forecasts_remain_live_without_overflowing_recorder(self) -> None:
        """Keep both live forecast formats while recording smaller attributes."""
        start = datetime(2026, 12, 6, tzinfo=UTC)
        forecast = [
            {
                "validFrom": (start + timedelta(minutes=15 * index)).isoformat(),
                "validTo": (start + timedelta(minutes=15 * (index + 1))).isoformat(),
                "unitRateInformation": {
                    "__typename": "SimpleProductUnitRateInformation",
                    "latestGrossUnitRateCentsPerKwh": "25.1234",
                },
            }
            for index in range(96)
        ]
        product = {
            "code": "DYNAMIC",
            "type": "Simple",
            "isTimeOfUse": True,
            "validFrom": "2026-01-01T00:00:00+00:00",
            "unitRateForecast": forecast,
        }
        coordinator = Mock(
            last_update_success=True,
            data={"account-test": {"products": [product], "meter": {}}},
        )
        with (
            patch(
                "custom_components.octopus_germany.electricity.sensors.is_product_current",
                return_value=True,
            ),
            patch(
                "custom_components.octopus_germany.electricity.sensors.get_current_forecast_rate",
                return_value=0.251234,
            ),
        ):
            sensor = OctopusElectricityPriceSensor("account-test", coordinator)
            attributes = {
                **sensor.extra_state_attributes,
                "unit_of_measurement": sensor.native_unit_of_measurement,
                "state_class": sensor.state_class,
            }
            self.assertGreater(
                len(json.dumps(attributes).encode()), MAX_STATE_ATTRS_BYTES
            )
            self.assertGreater(
                len(json.dumps({"unit_rate_forecast": forecast}).encode()),
                MAX_STATE_ATTRS_BYTES,
            )
            state = State(
                "sensor.test_price",
                str(sensor.native_value),
                attributes,
                state_info={
                    "unrecorded_attributes": sensor._unrecorded_attributes,
                },
            )
            event = Event("state_changed", {"new_state": state})
            with self.assertNoLogs(
                "homeassistant.components.recorder.db_schema", "WARNING"
            ):
                encoded = StateAttributes.shared_attrs_bytes_from_event(event, None)

        recorded = json.loads(encoded)
        self.assertLess(len(encoded), MAX_STATE_ATTRS_BYTES)
        self.assertNotIn("rates", recorded)
        self.assertNotIn("unit_rate_forecast", recorded)
        self.assertEqual(recorded["rates_count"], 96)
        self.assertEqual(recorded["unit_of_measurement"], "€/kWh")
        self.assertEqual(recorded["state_class"], SensorStateClass.MEASUREMENT)
        self.assertEqual(state.state, "0.251234")
        self.assertEqual(len(state.attributes["rates"]), 96)
        self.assertEqual(state.attributes["unit_rate_forecast"], forecast)


class CombinedPriceRecorderTest(unittest.TestCase):
    """Verify the live forecast stays available without overflowing Recorder."""

    def test_large_forecast_is_live_but_not_recorded(self) -> None:
        """Check live state, unit retention, and excluded Recorder attributes."""
        sensor = OctopusCombinedElectricityPriceSensor(
            "account-test", Mock(last_update_success=True, data={})
        )
        forecast = [
            {
                "label": f"Tariff interval {index}",
                "combined_price_gross_eur_per_kwh": 0.25 + index / 10000,
                "combined_price_gross_eur_per_kwh_display": "0.25000000",
                "base_price_gross_eur_per_kwh_display": "0.25000000",
                "active_grid_fee_net_eur_per_kwh_display": "0.05000000",
                "intervals": [
                    {
                        "start": "2026-10-22T00:00:00+02:00",
                        "end": "2026-10-22T00:15:00+02:00",
                    }
                ],
            }
            for index in range(96)
        ]
        components = {
            "combined_price_eur_per_kwh": 0.25,
            "price_combinations": forecast,
        }
        with patch.object(sensor, "_price_components", return_value=components):
            attributes = {
                **sensor.extra_state_attributes,
                "unit_of_measurement": sensor.native_unit_of_measurement,
                "state_class": sensor.state_class,
            }
            self.assertGreater(
                len(json.dumps(attributes).encode()), MAX_STATE_ATTRS_BYTES
            )
            self.assertEqual(sensor.native_value, 0.25)
            self.assertIs(sensor.extra_state_attributes["price_combinations"], forecast)

            before = State("sensor.test_combined_price", "0.25", attributes)
            event = Event("state_changed", {"new_state": before})
            with self.assertLogs(
                "homeassistant.components.recorder.db_schema", "WARNING"
            ):
                self.assertEqual(
                    StateAttributes.shared_attrs_bytes_from_event(event, None), b"{}"
                )

            after = State(
                "sensor.test_combined_price",
                str(sensor.native_value),
                attributes,
                state_info={
                    "unrecorded_attributes": sensor._unrecorded_attributes,
                },
            )
            event = Event("state_changed", {"new_state": after})
            with self.assertNoLogs(
                "homeassistant.components.recorder.db_schema", "WARNING"
            ):
                encoded = StateAttributes.shared_attrs_bytes_from_event(event, None)

        recorded = json.loads(encoded)
        self.assertLess(len(encoded), MAX_STATE_ATTRS_BYTES)
        self.assertNotIn("price_combinations", recorded)
        self.assertEqual(recorded["unit_of_measurement"], "€/kWh")
        self.assertEqual(recorded["state_class"], sensor.state_class)
        self.assertEqual(recorded["combined_price_eur_per_kwh"], 0.25)
        self.assertEqual(after.state, "0.25")
        self.assertEqual(len(after.attributes["price_combinations"]), 96)
