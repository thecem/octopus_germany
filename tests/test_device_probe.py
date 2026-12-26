"""Tests for the opt-in device capability diagnostic."""

# ruff: noqa: INP001

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import ClientConnectionError

from custom_components.octopus_germany.api import device_probe
from custom_components.octopus_germany.api.device_probe import (
    DEVICE_PROBE_OPTION,
    DeviceProbeError,
    async_probe_devices,
    sanitize_stored_report,
)
from custom_components.octopus_germany.diagnostics import (
    async_get_config_entry_diagnostics,
)


def _api(
    kraken_responses: list[Any],
    backend_responses: list[Any],
    *,
    authenticated: bool = True,
) -> SimpleNamespace:
    kraken = SimpleNamespace(execute_async=AsyncMock(side_effect=kraken_responses))
    backend = SimpleNamespace(execute_async=AsyncMock(side_effect=backend_responses))
    return SimpleNamespace(
        ensure_token=AsyncMock(return_value=authenticated),
        _get_graphql_client=Mock(return_value=kraken),
        _get_oe_backend_graphql_client=Mock(return_value=backend),
    )


def test_probe_only_retains_allowlisted_metadata_and_tracks_partial_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Multiple accounts, zero values and rejected requests remain distinguishable."""

    async def exercise() -> None:
        private_value = "PRIVATE-NAME-AND-DEVICE-ID"
        api = _api(
            [
                {
                    "data": {
                        "devices": [
                            {
                                "deviceType": "INVERTERS",
                                "name": private_value,
                                "telemetry": {
                                    "battery": {"stateOfCharge": 0, "powerInKw": None},
                                    "inverter": {"connectionStatus": private_value},
                                },
                            },
                            {"deviceType": private_value, "id": private_value},
                        ]
                    }
                },
                {"errors": [{"message": private_value}], "data": {"devices": []}},
            ],
            [
                {
                    "data": {
                        "octopusDevices": [
                            {
                                "__typename": "HeatPumpControllerDevice",
                                "deviceId": private_value,
                                "status": {
                                    "sensors": [
                                        {"telemetry": {"temperatureInCelsius": 21}}
                                    ],
                                    "zones": [
                                        {"telemetry": {"relaySwitchedOn": False}}
                                    ],
                                },
                            },
                            {
                                "__typename": "InverterDevice",
                                "status": {"stateOfCharge": 55},
                            },
                        ]
                    }
                },
                ClientConnectionError(private_value),
            ],
        )
        report = await async_probe_devices(api, ["A-SECRET-1", "A-SECRET-2"])
        assert report["kraken"] == {
            "successful_accounts": 1,
            "failed_accounts": 1,
            "device_types": {"INVERTERS": 1, "OTHER": 1},
            "available_fields": ["battery.stateOfCharge", "inverter.connectionStatus"],
        }
        assert report["oe_backend"] == {
            "successful_accounts": 1,
            "failed_accounts": 1,
            "device_types": {"HEAT_PUMPS": 1, "INVERTERS": 1},
            "available_fields": [
                "heat_pump.relaySwitchedOn",
                "heat_pump.temperatureInCelsius",
                "inverter.stateOfCharge",
            ],
        }
        assert sanitize_stored_report(report) == report
        assert private_value not in str(report)
        assert "A-SECRET" not in str(report)
        assert private_value not in caplog.text

    asyncio.run(exercise())


def test_empty_devices_are_not_failures_and_invalid_results_are_failures() -> None:
    """Distinguish a valid empty result from an unavailable endpoint."""

    async def exercise() -> None:
        api = _api(
            [{"data": {"devices": []}}],
            [{"data": {"octopusDevices": None}}],
        )
        report = await async_probe_devices(api, ["A-EXAMPLE"])
        assert report["kraken"]["successful_accounts"] == 1
        assert report["kraken"]["device_types"] == {}
        assert report["oe_backend"]["failed_accounts"] == 1

    asyncio.run(exercise())


def test_unresponsive_api_times_out_without_blocking_other_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stalled request is reported as failed while the other source still runs."""

    async def exercise() -> None:
        api = _api([], [{"data": {"octopusDevices": []}}])

        async def stall(**_kwargs: Any) -> None:
            await asyncio.Event().wait()

        api._get_graphql_client.return_value.execute_async.side_effect = stall
        monkeypatch.setattr(device_probe, "_REQUEST_TIMEOUT_SECONDS", 0.01)
        report = await asyncio.wait_for(
            async_probe_devices(api, ["A-EXAMPLE"]), timeout=1
        )
        assert report["kraken"]["failed_accounts"] == 1
        assert report["oe_backend"]["successful_accounts"] == 1

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("accounts", "authenticated"), [([], True), (["A-EXAMPLE"], False)]
)
def test_probe_requires_accounts_and_authentication(
    accounts: list[str], *, authenticated: bool
) -> None:
    """Reject missing accounts or failed authentication before querying."""

    async def exercise() -> None:
        api = _api([], [], authenticated=authenticated)
        with pytest.raises(DeviceProbeError):
            await async_probe_devices(api, accounts)
        api._get_graphql_client.assert_not_called()

    asyncio.run(exercise())


def test_diagnostics_include_only_sanitized_report_without_reconciler() -> None:
    """Expose the report independently and reject untrusted field names."""

    async def exercise() -> None:
        api = _api(
            [{"data": {"devices": []}}],
            [{"data": {"octopusDevices": []}}],
        )
        report = await async_probe_devices(api, ["A-EXAMPLE"])
        report["extra"] = "PRIVATE"
        report["kraken"]["extra"] = "PRIVATE"
        entry = SimpleNamespace(
            options={DEVICE_PROBE_OPTION: report},
            runtime_data=SimpleNamespace(statistics_reconciler=None),
        )
        result = await async_get_config_entry_diagnostics(Mock(), entry)
        assert result["reconciliation"] == {"available": False}
        assert result["device_capabilities"] == sanitize_stored_report(report)
        assert "PRIVATE" not in str(result)

        report["kraken"]["device_types"] = {"PRIVATE": 1}
        result = await async_get_config_entry_diagnostics(Mock(), entry)
        assert result["device_capabilities"] == {"error": "invalid_report"}
        assert "PRIVATE" not in str(result)

    asyncio.run(exercise())
