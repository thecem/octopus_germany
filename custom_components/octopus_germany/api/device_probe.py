"""Opt-in, read-only device diagnostics without identifiers or measurements."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError

from .graphql.device_probe import BACKEND_DEVICE_PROBE_QUERY, KRAKEN_DEVICE_PROBE_QUERY

if TYPE_CHECKING:
    from python_graphql_client import GraphqlClient

    from custom_components.octopus_germany.octopus_germany import OctopusGermany

_LOGGER = logging.getLogger(__name__)

DEVICE_PROBE_OPTION = "device_capability_report"
DEVICE_PROBE_REQUEST = "check_device_capabilities"
DEVICE_PROBE_REMOVE = "remove_device_capability_report"
_REQUEST_TIMEOUT_SECONDS = 15

_DEVICE_TYPES = frozenset(
    {
        "BATTERIES",
        "CHARGE_POINTS",
        "ELECTRICITY_METERS",
        "ELECTRIC_VEHICLES",
        "HEAT_PUMPS",
        "INVERTERS",
        "STORAGE_HEATERS",
        "THERMOSTATS",
    }
)
_BACKEND_TYPES = {
    "ElectricChargerDevice": "CHARGE_POINTS",
    "HeatPumpControllerDevice": "HEAT_PUMPS",
    "InverterDevice": "INVERTERS",
}
_KRAKEN_FIELDS = {
    "inverter.connectionStatus": ("telemetry", "inverter", "connectionStatus"),
    "inverter.powerInKw": ("telemetry", "inverter", "powerInKw"),
    "battery.connectionStatus": ("telemetry", "battery", "connectionStatus"),
    "battery.powerInKw": ("telemetry", "battery", "powerInKw"),
    "battery.stateOfCharge": ("telemetry", "battery", "stateOfCharge"),
    "solar.powerInKw": ("telemetry", "solar", "powerInKw"),
    "grid.powerInKw": ("telemetry", "grid", "powerInKw"),
    "site.consumptionInKw": ("telemetry", "site", "consumptionInKw"),
    "site.exportInKw": ("telemetry", "site", "exportInKw"),
}
_BACKEND_FIELDS = {
    "heat_pump.temperatureInCelsius": (
        "status",
        "sensors",
        "telemetry",
        "temperatureInCelsius",
    ),
    "heat_pump.humidityPercentage": (
        "status",
        "sensors",
        "telemetry",
        "humidityPercentage",
    ),
    "heat_pump.setpointInCelsius": (
        "status",
        "zones",
        "telemetry",
        "setpointInCelsius",
    ),
    "heat_pump.mode": ("status", "zones", "telemetry", "mode"),
    "heat_pump.relaySwitchedOn": ("status", "zones", "telemetry", "relaySwitchedOn"),
    "heat_pump.heatDemand": ("status", "zones", "telemetry", "heatDemand"),
    "inverter.isConnected": ("status", "isConnected"),
    "inverter.stateOfCharge": ("status", "stateOfCharge"),
    "inverter.chargingState": ("status", "chargingState"),
}


class DeviceProbeError(Exception):
    """A device capability check could not be started."""


def sanitize_stored_report(value: Any) -> dict[str, Any] | None:
    """Rebuild a stored report from allowlisted names and nonnegative counts."""
    if not isinstance(value, dict) or value.get("version") != 1:
        return None
    result: dict[str, Any] = {"version": 1}
    for source, fields in (
        ("kraken", _KRAKEN_FIELDS),
        ("oe_backend", _BACKEND_FIELDS),
    ):
        data = value.get(source)
        if not isinstance(data, dict):
            return None
        successful = data.get("successful_accounts")
        failed = data.get("failed_accounts")
        types = data.get("device_types")
        available = data.get("available_fields")
        if (
            type(successful) is not int
            or successful < 0
            or type(failed) is not int
            or failed < 0
            or not isinstance(types, dict)
            or not isinstance(available, list)
        ):
            return None
        if any(
            not isinstance(name, str)
            or name not in _DEVICE_TYPES | {"OTHER"}
            or type(count) is not int
            or count < 0
            for name, count in types.items()
        ) or any(
            not isinstance(field, str) or field not in fields for field in available
        ):
            return None
        result[source] = {
            "successful_accounts": successful,
            "failed_accounts": failed,
            "device_types": dict(sorted(types.items())),
            "available_fields": sorted(set(available)),
        }
    return result


def _has_value(value: Any, path: tuple[str, ...]) -> bool:
    """Check a known field path without retaining its value."""
    if not path:
        return value is not None
    if isinstance(value, list):
        return any(_has_value(item, path) for item in value)
    if not isinstance(value, dict):
        return False
    return _has_value(value.get(path[0]), path[1:])


async def _check_source(
    client: GraphqlClient,
    query: str,
    root: str,
    account_numbers: list[str],
    *,
    backend: bool,
) -> dict[str, Any]:
    """Aggregate only allowlisted types and field names from one endpoint."""
    counts: dict[str, int] = {}
    available_fields: set[str] = set()
    successful = 0
    failed = 0
    for account_number in account_numbers:
        try:
            async with asyncio.timeout(_REQUEST_TIMEOUT_SECONDS):
                response = await client.execute_async(
                    query=query, variables={"accountNumber": account_number}
                )
        except ClientError, TimeoutError, ValueError:
            _LOGGER.warning("Device capability check failed for %s", root)
            failed += 1
            continue
        data = response.get("data") if isinstance(response, dict) else None
        devices = data.get(root) if isinstance(data, dict) else None
        if (
            not isinstance(response, dict)
            or response.get("errors")
            or not isinstance(devices, list)
            or any(not isinstance(device, dict) for device in devices)
        ):
            _LOGGER.warning(
                "Device capability check returned an invalid %s result", root
            )
            failed += 1
            continue
        successful += 1
        for device in devices:
            if backend:
                typename = device.get("__typename")
                device_type = (
                    _BACKEND_TYPES.get(typename, "OTHER")
                    if isinstance(typename, str)
                    else "OTHER"
                )
                fields = _BACKEND_FIELDS
            else:
                raw_type = device.get("deviceType")
                device_type = (
                    raw_type
                    if isinstance(raw_type, str) and raw_type in _DEVICE_TYPES
                    else "OTHER"
                )
                fields = _KRAKEN_FIELDS
            counts[device_type] = counts.get(device_type, 0) + 1
            available_fields.update(
                label for label, path in fields.items() if _has_value(device, path)
            )
    return {
        "successful_accounts": successful,
        "failed_accounts": failed,
        "device_types": dict(sorted(counts.items())),
        "available_fields": sorted(available_fields),
    }


async def async_probe_devices(
    api: OctopusGermany, account_numbers: list[str]
) -> dict[str, Any]:
    """Read both APIs and return only anonymous aggregate capability metadata."""
    if not account_numbers:
        raise DeviceProbeError
    if not await api.ensure_token():
        raise DeviceProbeError
    kraken = await _check_source(
        api._get_graphql_client(),  # noqa: SLF001
        KRAKEN_DEVICE_PROBE_QUERY,
        "devices",
        account_numbers,
        backend=False,
    )
    backend = await _check_source(
        api._get_oe_backend_graphql_client(),  # noqa: SLF001
        BACKEND_DEVICE_PROBE_QUERY,
        "octopusDevices",
        account_numbers,
        backend=True,
    )
    return {"version": 1, "kraken": kraken, "oe_backend": backend}
