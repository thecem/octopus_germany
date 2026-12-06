"""Regression coverage for combined-price forecasts and Recorder serialization."""

# ruff: noqa: INP001, PT009

import json
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

import homeassistant  # noqa: F401
from homeassistant.components.recorder.db_schema import (
    MAX_STATE_ATTRS_BYTES,
    StateAttributes,
)
from homeassistant.components.sensor import SensorStateClass
from homeassistant.components.sensor.recorder import _normalize_states
from homeassistant.core import Event, State

from custom_components.octopus_germany.entities.electricity import (
    OctopusCombinedElectricityPriceSensor,
    OctopusElectricityPriceSensor,
)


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
                "custom_components.octopus_germany.entities.electricity.is_product_current",
                return_value=True,
            ),
            patch(
                "custom_components.octopus_germany.entities.electricity.get_current_forecast_rate",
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
                    "unrecorded_attributes": sensor._unrecorded_attributes,  # noqa: SLF001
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
                    "unrecorded_attributes": sensor._unrecorded_attributes,  # noqa: SLF001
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
