"""
Octopus Germany Integration.

This module provides integration with the Octopus Germany API for Home Assistant.
"""

from __future__ import annotations

import inspect
import logging
import math
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from aiohttp import ClientError
from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed

from .api.accounts import AccountDiscoveryError
from .const import (
    CONF_INTELLIGENT_UPDATE_INTERVAL,
    CONF_UPDATE_INTERVAL,
    DEBUG_ENABLED,
    DOMAIN,
    INTELLIGENT_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)
from .coordinator import OctopusDataCoordinator, normalize_update_interval
from .data_processing import (
    calculate_dispatch_state,
    create_empty_account_data,
    extract_device_data,
    extract_meter_data,
    merge_normalized_account_data,
    normalize_agreement_products,
    normalize_direct_products,
    process_ledgers,
)
from .models import (
    CoordinatorData,
    account_has_electricity,
    detect_tariff_capabilities,
    filter_active_accounts,
    select_primary_account,
)
from .octopus_germany import OctopusGermany
from .runtime import OctopusConfigEntry, OctopusRuntimeData
from .sensor import _register_obis_code, get_account_device_info
from .statistics import async_setup_statistics_import
from .tariff import is_product_current, normalize_variable_grid_fees

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]

API_URL = "https://api.octopus.energy/v1/graphql/"


def _normalize_legacy_device_name(device_name: str) -> str:
    """Return the name format used by pre-UUID entity unique IDs."""
    normalized = device_name.lower().replace(" ", "_")
    for character in [
        "/",
        "\\",
        ",",
        ".",
        ":",
        ";",
        "|",
        "[",
        "]",
        "{",
        "}",
        "(",
        ")",
        "'",
        '"',
        "#",
        "?",
        "!",
        "@",
        "=",
        "+",
        "*",
        "%",
        "&",
        "<",
        ">",
    ]:
        normalized = normalized.replace(character, "_")
    return normalized


@callback
def _migrate_legacy_device_entity_ids(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator_data: CoordinatorData,
    account_numbers: list[str],
) -> None:
    """Keep existing entity IDs when switching device identities to UUIDs."""
    entity_registry = er.async_get(hass)
    migrated = 0

    for account_number in account_numbers:
        devices = coordinator_data.get(account_number, {}).get("devices", [])
        normalized_names = [
            _normalize_legacy_device_name(device.get("name", f"Device_{device['id']}"))
            for device in devices
            if device.get("id")
        ]

        for device in devices:
            device_id = device.get("id")
            if not device_id:
                continue
            device_name = device.get("name", f"Device_{device_id}")
            normalized_name = _normalize_legacy_device_name(device_name)

            # A name-based registry entry cannot be safely assigned when several
            # devices share that name; UUID entities handle that case directly.
            if normalized_names.count(normalized_name) != 1:
                continue

            entity_ids = (
                (
                    "sensor",
                    f"octopus_{account_number}_{normalized_name}_status",
                    f"octopus_{account_number}_{device_id}_status",
                ),
                (
                    "sensor",
                    f"octopus_{account_number}_{normalized_name}_soc",
                    f"octopus_{account_number}_{device_id}_soc",
                ),
                (
                    "sensor",
                    f"octopus_{account_number}_{normalized_name}_battery_size",
                    f"octopus_{account_number}_{device_id}_battery_size",
                ),
                (
                    "sensor",
                    f"octopus_{account_number}_{normalized_name}_active_power",
                    f"octopus_{account_number}_{device_id}_active_power",
                ),
                (
                    "sensor",
                    f"octopus_{account_number}_{normalized_name}_smart_charging_sessions",
                    f"octopus_{account_number}_{device_id}_smart_charging_sessions",
                ),
                (
                    "binary_sensor",
                    f"octopus_{account_number}_{normalized_name}_intelligent_dispatching",
                    f"octopus_{account_number}_{device_id}_intelligent_dispatching",
                ),
                (
                    "binary_sensor",
                    f"octopus_{account_number}_{normalized_name}_plugged",
                    f"octopus_{account_number}_{device_id}_plugged",
                ),
                (
                    "switch",
                    f"octopus_{account_number}_{normalized_name}_smart_control",
                    f"octopus_{account_number}_{device_id}_smart_control",
                ),
                (
                    "switch",
                    f"{DOMAIN}_{account_number}_{normalized_name}_boost_charge",
                    f"{DOMAIN}_{account_number}_{device_id}_boost_charge",
                ),
            )
            for domain, old_unique_id, new_unique_id in entity_ids:
                entity_id = entity_registry.async_get_entity_id(
                    domain, DOMAIN, old_unique_id
                )
                legacy_entity = (
                    entity_registry.async_get(entity_id) if entity_id else None
                )
                if not legacy_entity or legacy_entity.config_entry_id != entry.entry_id:
                    continue
                new_entity_id = entity_registry.async_get_entity_id(
                    domain, DOMAIN, new_unique_id
                )
                if new_entity_id:
                    new_entity = entity_registry.async_get(new_entity_id)
                    if (
                        new_entity
                        and new_entity.config_entry_id == entry.entry_id
                        and new_entity_id != legacy_entity.entity_id
                    ):
                        entity_registry.async_remove(legacy_entity.entity_id)
                        entity_registry.async_update_entity(
                            new_entity_id, new_entity_id=legacy_entity.entity_id
                        )
                        migrated += 1
                    continue
                entity_registry.async_update_entity(
                    entity_id, new_unique_id=new_unique_id
                )
                migrated += 1

    if migrated:
        _LOGGER.info("Migrated %d device entity identities to stable UUIDs", migrated)


async def _async_fetch_account_data(
    api: OctopusGermany,
    account_numbers: list[str],
    process_api_data: Any,
    capabilities_by_account: dict,
) -> CoordinatorData:
    """Fetch and normalize base data for all configured accounts."""
    all_accounts_data = {}
    for account_number in account_numbers:
        try:
            capabilities = await api.fetch_tariff_capabilities(account_number)
            capabilities_by_account[account_number] = capabilities
            account_data = await api.fetch_data_for_account(account_number)
            if not account_data:
                _LOGGER.warning("Failed to fetch data for account %s", account_number)
                continue

            processed = await process_api_data(account_data, account_number, api)
            processed[account_number]["tariff_capabilities"] = {
                "has_dynamic_prices": capabilities.has_dynamic_prices,
                "has_intelligent_dispatches": capabilities.has_intelligent_dispatches,
                "has_smart_meter": capabilities.has_smart_meter,
            }
            grid_operator_code = processed[account_number].get("grid_operator_code")
            if grid_operator_code:
                raw_grid_fees = await api.fetch_variable_grid_fees(
                    account_number,
                    grid_operator_code,
                    datetime.now(ZoneInfo("Europe/Berlin")).date(),
                )
                processed[account_number]["variable_grid_fees"] = (
                    normalize_variable_grid_fees(
                        raw_grid_fees,
                        processed[account_number].get("grid_operator_name"),
                    )
                )
            all_accounts_data.update(processed)
        except Exception:
            _LOGGER.exception("Error fetching data for account %s", account_number)
    return all_accounts_data


def _latest_import_reading(
    readings: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return the newest valid, timestamped total import reading."""
    latest = None
    latest_time = None
    for reading in readings:
        if _register_obis_code(reading) != "1.8.0":
            continue
        try:
            value = float(reading["value"])
            read_at = datetime.fromisoformat(reading["readAt"])
        except KeyError, TypeError, ValueError:
            _LOGGER.debug("Ignoring invalid total import register reading")
            continue
        if not math.isfinite(value) or read_at.utcoffset() is None:
            _LOGGER.debug(
                "Ignoring total import reading with invalid value or timezone"
            )
            continue
        if latest_time is None or read_at > latest_time:
            latest = reading
            latest_time = read_at
    return latest


def _select_latest_import_reading(
    meters: list[dict[str, Any]],
    readings_by_meter: dict[str, list[dict[str, Any]]],
    account_number: str,
) -> dict[str, Any] | None:
    """Select the active meter before looking for its total import reading."""
    active_meters = [
        meter for meter in meters if meter.get("id") and meter.get("is_active")
    ]
    if active_meters:
        selected_meter = active_meters[-1]
    else:
        selected_meter = next(
            (
                meter
                for meter in meters
                if meter.get("id") and readings_by_meter.get(str(meter["id"]))
            ),
            None,
        )
        if selected_meter is None:
            selected_meter = next(
                (
                    meter
                    for meter in meters
                    if str(meter.get("id")) in readings_by_meter
                ),
                None,
            )
    if selected_meter is None:
        return None

    meter_id = str(selected_meter["id"])
    if meter_id not in readings_by_meter:
        return None
    reading = _latest_import_reading(readings_by_meter[meter_id])
    if reading is None:
        _LOGGER.warning(
            "No valid timestamped 1.8.0 total import reading for account %s, meter %s; "
            "electricity latest reading is unavailable",
            account_number,
            meter_id,
        )
    return reading


def _merge_intelligent_coordinator_data(
    coordinator: OctopusDataCoordinator,
    intelligent_coordinator: OctopusDataCoordinator | None,
) -> None:
    """Merge Intelligent data without resetting base refresh scheduling."""
    if coordinator is None or intelligent_coordinator is None:
        return
    if not coordinator.data or not intelligent_coordinator.data:
        return

    merged_data = dict(coordinator.data)
    for account_num, intelligent_data in intelligent_coordinator.data.items():
        if account_num in merged_data:
            merged_data[account_num] = merge_normalized_account_data(
                merged_data[account_num], intelligent_data
            )

    coordinator.data = merged_data
    coordinator.async_update_listeners()


async def async_setup_entry(hass: HomeAssistant, entry: OctopusConfigEntry) -> bool:
    """Set up Octopus Germany from a config entry."""
    email = entry.data["email"]
    password = entry.data["password"]

    # Initialize API
    api = OctopusGermany(email, password)
    entry.async_on_unload(api.async_shutdown)

    # Log in once and reuse this entry's token.
    if not await api.login():
        msg = "Unable to log in to the Octopus Germany API"
        raise ConfigEntryNotReady(msg)

    # Enhanced multi-account support with all ledgers
    account_numbers = entry.data.get("account_numbers", [])
    active_accounts = []
    electricity_accounts: set[str] = set()
    polling_interval = entry.options.get(
        CONF_UPDATE_INTERVAL,
        entry.data.get(CONF_UPDATE_INTERVAL, UPDATE_INTERVAL),
    )
    polling_interval = normalize_update_interval(polling_interval, UPDATE_INTERVAL)
    intelligent_polling_interval = entry.options.get(
        CONF_INTELLIGENT_UPDATE_INTERVAL,
        entry.data.get(CONF_INTELLIGENT_UPDATE_INTERVAL, INTELLIGENT_UPDATE_INTERVAL),
    )
    intelligent_polling_interval = normalize_update_interval(
        intelligent_polling_interval, INTELLIGENT_UPDATE_INTERVAL
    )
    try:
        accounts = await api.fetch_accounts()
    except (ClientError, TimeoutError, AccountDiscoveryError) as err:
        if not account_numbers and not entry.data.get("account_number"):
            msg = "Unable to discover Octopus accounts"
            raise ConfigEntryNotReady(msg) from err
        _LOGGER.warning(
            "Unable to discover accounts; using stored account numbers: %s", err
        )
        accounts = None
    if accounts:
        active_accounts = filter_active_accounts(accounts)
        if not active_accounts:
            msg = "No active Octopus accounts found for the provided credentials"
            raise ConfigEntryNotReady(msg)
        account_numbers = [account["number"] for account in active_accounts]
        electricity_accounts = {
            account["number"]
            for account in active_accounts
            if account_has_electricity(account)
        }
        _LOGGER.info("Found %d active accounts", len(account_numbers))
        if account_numbers != entry.data.get("account_numbers", []):
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, "account_numbers": account_numbers}
            )
    elif not account_numbers:
        single_account = entry.data.get("account_number")
        if single_account:
            account_numbers = [single_account]
        else:
            msg = "No Octopus accounts found for the provided credentials"
            raise ConfigEntryNotReady(msg)

    primary_account_number = select_primary_account(active_accounts) or (
        account_numbers[0] if account_numbers else None
    )
    if not entry.data.get("account_number"):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "account_number": primary_account_number}
        )

    capabilities_by_account = {}
    intelligent_coordinator = None

    # Create data update coordinator with improved error handling and retry logic
    async def async_update_data() -> CoordinatorData:
        """Fetch data from API with improved error handling for all accounts."""
        current_time = datetime.now(UTC)

        # Add throttling to prevent too frequent API calls
        # Store last successful API call time on the function object
        if not hasattr(async_update_data, "last_api_call"):
            async_update_data.last_api_call = datetime.now(UTC) - timedelta(
                minutes=polling_interval
            )

        # Calculate time since last API call
        time_since_last_call = (
            current_time - async_update_data.last_api_call
        ).total_seconds()
        min_interval = (
            polling_interval * 60 * 0.9
        )  # 90% of the update interval in seconds

        # Get simplified caller information instead of full stack trace
        caller_info = "Unknown caller"
        if DEBUG_ENABLED:
            # Get the caller's frame (2 frames up from current)
            try:
                frame = inspect.currentframe()
                if frame:
                    frame = (
                        frame.f_back.f_back
                    )  # Go up two frames to find the actual caller
                    if frame:
                        # Extract useful caller information
                        caller_module = frame.f_globals.get(
                            "__name__", "unknown_module"
                        )
                        caller_function = frame.f_code.co_name
                        caller_line = frame.f_lineno
                        caller_info = f"{caller_module}.{caller_function}:{caller_line}"
                    del frame  # Clean up reference to avoid memory issues
            except Exception:
                caller_info = "Error getting caller info"

        _LOGGER.debug(
            "Coordinator update called at %s "
            "(Update interval: %s minutes, "
            "Time since last API call: %.1f seconds, Caller: %s)",
            current_time.strftime("%H:%M:%S"),
            polling_interval,
            time_since_last_call,
            caller_info,
        )

        # If called too soon after last API call, return cached data
        if (
            time_since_last_call < min_interval
            and hasattr(coordinator, "data")
            and coordinator.data
            and coordinator.last_update_success
        ):
            _LOGGER.debug(
                "Throttling API call - returning cached data from %s",
                async_update_data.last_api_call.strftime("%H:%M:%S"),
            )
            return coordinator.data

        _LOGGER.debug("Fetching data from API at %s", current_time.strftime("%H:%M:%S"))
        all_accounts_data = await _async_fetch_account_data(
            api,
            account_numbers,
            process_api_data,
            capabilities_by_account,
        )
        if not all_accounts_data:
            msg = "Failed to fetch data from the API for any account"
            raise UpdateFailed(msg)

        async_update_data.last_api_call = datetime.now(UTC)
        if intelligent_coordinator and intelligent_coordinator.data:
            for account_num, intelligent_data in intelligent_coordinator.data.items():
                if account_num in all_accounts_data:
                    all_accounts_data[account_num] = merge_normalized_account_data(
                        all_accounts_data[account_num], intelligent_data
                    )

        _LOGGER.debug(
            "Successfully fetched data from API at %s for %d accounts",
            datetime.now(UTC).strftime("%H:%M:%S"),
            len(all_accounts_data),
        )
        return all_accounts_data

    async def process_api_data(
        data: dict[str, Any],
        account_number: str,
        api: OctopusGermany,
        *,
        include_meter_readings: bool = True,
    ) -> CoordinatorData:
        """Process raw API response into structured data."""
        if not data:
            return {}

        result_data = create_empty_account_data(account_number)

        # Extract account data.
        # This should be available even if device-related endpoints fail.
        account_data = data.get("account", {})

        # Log what data we have - safely handle None values
        _LOGGER.debug(
            "Processing API data - fields available: %s",
            list(data.keys()) if data else [],
        )

        # Only try to access account_data keys if it's not None and is a dictionary
        if account_data and isinstance(account_data, dict):
            _LOGGER.debug("Account data fields: %s", list(account_data.keys()))
            capabilities = detect_tariff_capabilities(account_data)
            result_data[account_number]["tariff_capabilities"] = {
                "has_dynamic_prices": capabilities.has_dynamic_prices,
                "has_intelligent_dispatches": capabilities.has_intelligent_dispatches,
                "has_smart_meter": capabilities.has_smart_meter,
            }
        else:
            _LOGGER.warning("Account data is missing or invalid: %s", account_data)
            # Return the basic structure with default values
            return result_data

        # Extract ALL ledger data (not just electricity)
        ledgers = account_data.get("ledgers", [])
        result_data[account_number]["ledgers"] = ledgers

        ledger_balances = process_ledgers(ledgers)
        result_data[account_number].update(ledger_balances)

        _LOGGER.debug(
            "Processed %d ledgers for account %s: "
            "electricity=%.2f, gas=%.2f, heat=%.2f, other=%d",
            len(ledgers),
            account_number,
            ledger_balances["electricity_balance"],
            ledger_balances["gas_balance"],
            ledger_balances["heat_balance"],
            len(ledger_balances["other_ledgers"]),
        )

        result_data[account_number].update(extract_meter_data(account_data))

        result_data[account_number].update(extract_device_data(data))

        # Handle dispatch data if it exists
        # Try to fall back to cached data from coordinator if API omits the field
        cached_account = (coordinator.data or {}).get(account_number, {})

        if "plannedDispatches" not in data:
            planned_dispatches = cached_account.get("planned_dispatches", [])
            if planned_dispatches:
                _LOGGER.debug(
                    "API missing plannedDispatches for %s, "
                    "using cached data (%d dispatches)",
                    account_number,
                    len(planned_dispatches),
                )
            else:
                planned_dispatches = []  # No previous data available
        else:
            planned_dispatches = data.get("plannedDispatches") or []
        result_data[account_number]["planned_dispatches"] = planned_dispatches

        completed_dispatches = data.get("completedDispatches")
        if completed_dispatches is None:
            completed_dispatches = cached_account.get("completed_dispatches", [])
        result_data[account_number]["completed_dispatches"] = completed_dispatches

        result_data[account_number].update(calculate_dispatch_state(planned_dispatches))

        # Extract charging sessions from comprehensive query data
        # Sessions are now included in the devices query, no separate API call needed!
        charging_sessions = data.get("charging_sessions", [])
        if charging_sessions:
            _LOGGER.debug(
                "Found %d charging sessions for account %s from comprehensive query",
                len(charging_sessions),
                account_number,
            )
        result_data[account_number]["charging_sessions"] = charging_sessions

        # Extract products - ensure we always have product data
        direct_products = data.get("direct_products", [])
        products = normalize_direct_products(direct_products)

        # Check if we have direct products data first
        if direct_products:
            _LOGGER.debug("Found %d direct products", len(direct_products))

        # If no direct products, try to extract from the account data
        if not products:
            _LOGGER.debug("Extracting products from account data")
            products = normalize_agreement_products(account_data, "electricityMalos")

        # Log whether we found products
        if products:
            _LOGGER.debug(
                "Found %d products for account %s", len(products), account_number
            )
            for idx, product in enumerate(products):
                _LOGGER.debug(
                    "Product %d: code=%s, grossRate=%s",
                    idx + 1,
                    product.get("code"),
                    product.get("grossRate"),
                )
        elif account_number in electricity_accounts:
            _LOGGER.warning("No products found for account %s", account_number)
        else:
            _LOGGER.debug(
                "Account %s has no electricity ledger; skipping product warning",
                account_number,
            )

        result_data[account_number]["products"] = products

        # Extract gas products using the same agreement normalization contract.
        gas_products = normalize_agreement_products(account_data, "gasMalos")

        # Log gas products found
        if gas_products:
            _LOGGER.debug(
                "Found %d gas products for account %s",
                len(gas_products),
                account_number,
            )
            for idx, product in enumerate(gas_products):
                _LOGGER.debug(
                    "Gas Product %d: code=%s, grossRate=%s",
                    idx + 1,
                    product.get("code"),
                    product.get("grossRate"),
                )
        else:
            _LOGGER.debug("No gas products found for account %s", account_number)

        result_data[account_number]["gas_products"] = gas_products

        # Extract additional gas information
        # Gas price from current valid gas product
        gas_price = None
        gas_contract_start = None
        gas_contract_end = None

        if gas_products:
            # Find current valid gas product based on validity dates
            valid_gas_products = []

            for product in gas_products:
                valid_from = product.get("validFrom")

                if not valid_from:
                    continue

                if is_product_current(product):
                    valid_gas_products.append(product)

            if valid_gas_products:
                # Sort by validFrom to get the most recent one
                valid_gas_products.sort(
                    key=lambda p: p.get("validFrom", ""), reverse=True
                )
                current_gas_product = valid_gas_products[0]

                # Extract gas price
                try:
                    gross_rate_str = current_gas_product.get("grossRate", "0")
                    gas_price = (
                        float(gross_rate_str) / 100.0
                    )  # Convert from cents to EUR
                except ValueError, TypeError:
                    gas_price = None

                # Extract contract dates
                gas_contract_start = current_gas_product.get("validFrom")
                gas_contract_end = current_gas_product.get("validTo")

        result_data[account_number]["gas_price"] = gas_price
        result_data[account_number]["gas_contract_start"] = gas_contract_start
        result_data[account_number]["gas_contract_end"] = gas_contract_end

        # Calculate days until contract expiry
        gas_contract_days_until_expiry = None
        if gas_contract_end:
            try:
                end_date = datetime.fromisoformat(gas_contract_end)
                now_date = datetime.now(end_date.tzinfo)
                days_diff = (end_date - now_date).days
                gas_contract_days_until_expiry = max(
                    0, days_diff
                )  # Don't show negative days
            except (ValueError, TypeError) as e:
                _LOGGER.warning("Error calculating gas contract expiry days: %s", e)

        result_data[account_number]["gas_contract_days_until_expiry"] = (
            gas_contract_days_until_expiry
        )

        meter = result_data[account_number]["meter"]

        meter_locations = result_data[account_number].get(
            "electricity_meter_locations", []
        )
        if not meter_locations and meter:
            melo_number = meter.get("meloNumber") or result_data[account_number].get(
                "melo_number"
            )
            if melo_number:
                meter_locations = [
                    {
                        "melo_number": str(melo_number),
                        "malo_number": result_data[account_number].get("malo_number"),
                    }
                ]

        extracted_meters = result_data[account_number].get("electricity_meters", [])
        meters_by_id = {
            str(existing_meter["id"]): existing_meter
            for existing_meter in extracted_meters
            if existing_meter.get("id")
        }
        meters_without_id = [
            existing_meter
            for existing_meter in extracted_meters
            if not existing_meter.get("id")
        ]
        for location in meter_locations:
            melo_number = location.get("melo_number")
            if not melo_number:
                continue
            discovered_meters = await api.fetch_electricity_meters(
                account_number, str(melo_number)
            )
            if discovered_meters is None:
                continue
            for discovered_meter_data in discovered_meters:
                meter_id = discovered_meter_data.get("id")
                meter_number = discovered_meter_data.get("number")
                if not meter_id:
                    discovered_meter = {
                        **discovered_meter_data,
                        "malo_number": location.get("malo_number"),
                        "malo_agreement_active": location.get(
                            "malo_agreement_active", False
                        ),
                        "is_active": discovered_meter_data.get("activeTo") is None,
                    }
                    for index, existing_meter in enumerate(meters_without_id):
                        if (
                            meter_number
                            and existing_meter.get("number") == meter_number
                        ):
                            meters_without_id[index] = {
                                **existing_meter,
                                **discovered_meter,
                            }
                            break
                    else:
                        meters_without_id.append(discovered_meter)
                    continue
                meter_id = str(meter_id)
                for index, existing_meter in enumerate(meters_without_id):
                    if meter_number and existing_meter.get("number") == meter_number:
                        discovered_meter_data = {
                            **existing_meter,
                            **discovered_meter_data,
                        }
                        del meters_without_id[index]
                        break
                meters_by_id[meter_id] = {
                    **meters_by_id.get(meter_id, {}),
                    **discovered_meter_data,
                    "malo_number": location.get("malo_number"),
                    "malo_agreement_active": location.get(
                        "malo_agreement_active", False
                    ),
                    "is_active": discovered_meter_data.get("activeTo") is None,
                }
        result_data[account_number]["electricity_meters"] = list(meters_by_id.values())
        result_data[account_number]["electricity_meters"].extend(meters_without_id)

        # Gas meter smart reading capability
        gas_meter = result_data[account_number]["gas_meter"]
        gas_meter_smart_reading = None
        if gas_meter and isinstance(gas_meter, dict):
            gas_meter_smart_reading = gas_meter.get("shouldReceiveSmartMeterData", None)

        result_data[account_number]["gas_meter_smart_reading"] = gas_meter_smart_reading

        # Fetch latest gas meter reading if gas meter exists
        gas_latest_reading = None
        if include_meter_readings and gas_meter and gas_meter.get("id"):
            try:
                gas_meter_id = gas_meter.get("id")
                _LOGGER.debug(
                    "Attempting to fetch gas meter reading for account %s, meter %s",
                    account_number,
                    gas_meter_id,
                )
                gas_latest_reading = await api.fetch_gas_meter_reading(
                    account_number, gas_meter_id
                )

                if gas_latest_reading:
                    _LOGGER.debug(
                        "Successfully fetched gas meter reading: %s %s at %s",
                        gas_latest_reading.get("value"),
                        gas_latest_reading.get("units"),
                        gas_latest_reading.get("intervalEnd"),
                    )
                else:
                    _LOGGER.debug(
                        "No gas meter reading returned for meter %s", gas_meter_id
                    )

            except Exception as e:
                _LOGGER.warning(
                    "Failed to fetch gas meter reading for account %s, meter %s: %s",
                    account_number,
                    gas_meter_id,
                    str(e),
                )

        result_data[account_number]["gas_latest_reading"] = gas_latest_reading

        # Fetch recent cumulative-register readings for every electricity meter.
        electricity_latest_reading = None
        electricity_meter_readings = {}
        electricity_meters = result_data[account_number].get("electricity_meters") or []
        if not electricity_meters and meter and meter.get("id"):
            electricity_meters = [meter]

        if include_meter_readings:
            for electricity_meter in electricity_meters:
                electricity_meter_id = electricity_meter.get("id")
                if not electricity_meter_id:
                    continue
                try:
                    readings = await api.fetch_electricity_meter_register_readings(
                        account_number, str(electricity_meter_id)
                    )
                    if readings is not None:
                        electricity_meter_readings[str(electricity_meter_id)] = readings
                except Exception as e:
                    _LOGGER.warning(
                        "Failed to fetch electricity readings for account %s, "
                        "meter %s: %s",
                        account_number,
                        electricity_meter_id,
                        str(e),
                    )

            electricity_latest_reading = _select_latest_import_reading(
                electricity_meters, electricity_meter_readings, account_number
            )

        result_data[account_number]["electricity_latest_reading"] = (
            electricity_latest_reading
        )
        result_data[account_number]["electricity_meter_readings"] = (
            electricity_meter_readings
        )

        # Extract smart meter readings if available
        electricity_smart_meter_readings = data.get(
            "electricity_smart_meter_readings", []
        )
        result_data[account_number]["electricity_smart_meter_readings"] = (
            electricity_smart_meter_readings
        )

        if electricity_smart_meter_readings:
            _LOGGER.debug(
                "Processed %d smart meter readings for account %s",
                len(electricity_smart_meter_readings),
                account_number,
            )

        return result_data

    async def async_update_intelligent_data() -> CoordinatorData:
        """Fetch and normalize Intelligent data for eligible accounts."""
        intelligent_data = {}
        for account_num, capabilities in capabilities_by_account.items():
            if not capabilities.has_intelligent_dispatches:
                continue
            try:
                account_data = await api.fetch_all_data(
                    account_num,
                    include_intelligent=True,
                    include_meter_readings=False,
                )
                if account_data:
                    intelligent_data.update(
                        await process_api_data(
                            account_data,
                            account_num,
                            api,
                            include_meter_readings=False,
                        )
                    )
            except Exception as err:
                _LOGGER.warning(
                    "Error fetching Intelligent data for account %s: %s",
                    account_num,
                    err,
                )
        return intelligent_data

    coordinator = OctopusDataCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=f"{DOMAIN}_{primary_account_number}",
        update_method=async_update_data,
        update_interval_minutes=polling_interval,
    )

    # Initial data refresh - only once to prevent duplicate API calls
    await coordinator.async_config_entry_first_refresh()

    if any(
        capabilities.has_intelligent_dispatches
        for capabilities in capabilities_by_account.values()
    ):
        intelligent_coordinator = OctopusDataCoordinator(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{primary_account_number}_intelligent",
            update_method=async_update_intelligent_data,
            update_interval_minutes=intelligent_polling_interval,
        )
        await intelligent_coordinator.async_config_entry_first_refresh()
        _merge_intelligent_coordinator_data(coordinator, intelligent_coordinator)

        def _merge_intelligent_update() -> None:
            _merge_intelligent_coordinator_data(coordinator, intelligent_coordinator)

        entry.async_on_unload(
            intelligent_coordinator.async_add_listener(_merge_intelligent_update)
        )

    # Log the account data after update to help diagnose attribute issues
    if coordinator.data and primary_account_number in coordinator.data:
        _LOGGER.info(
            "Account %s data keys: %s",
            primary_account_number,
            list(coordinator.data[primary_account_number].keys()),
        )
        if "plannedDispatches" in coordinator.data[primary_account_number]:
            _LOGGER.info(
                "Found %d planned dispatches",
                len(coordinator.data[primary_account_number]["plannedDispatches"]),
            )
            _LOGGER.info(
                "First planned dispatch: %s",
                coordinator.data[primary_account_number]["plannedDispatches"][0]
                if coordinator.data[primary_account_number]["plannedDispatches"]
                else "None",
            )

    statistics_reconciler = await async_setup_statistics_import(
        hass, api, coordinator, account_numbers, entry
    )

    entry.runtime_data = OctopusRuntimeData(
        statistics_reconciler=statistics_reconciler,
        api=api,
        account_number=primary_account_number,
        account_numbers=account_numbers,
        capabilities_by_account=capabilities_by_account,
        coordinator=coordinator,
        intelligent_coordinator=intelligent_coordinator,
    )

    # Register account service devices before setting up platforms
    device_registry = dr.async_get(hass)
    for account_number in account_numbers:
        account_device_info = get_account_device_info(account_number)
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            **account_device_info.as_dict(),
        )
        _LOGGER.debug("Registered account service device for %s", account_number)

    _migrate_legacy_device_entity_ids(
        hass, entry, coordinator.data or {}, account_numbers
    )

    # Forward setup to platforms - no need to wait for another refresh
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_options))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: OctopusConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        data = entry.runtime_data
        if intelligent_coordinator := data.intelligent_coordinator:
            await intelligent_coordinator.async_shutdown()
        await data.coordinator.async_shutdown()
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant,  # noqa: ARG001
    config_entry: OctopusConfigEntry,
    device_entry: dr.AnyDeviceEntry,
) -> bool:
    """Allow manual removal of devices no longer returned by Octopus."""
    if device_entry.config_entry_id != config_entry.entry_id:
        return False

    device_ids = {
        identifier.removeprefix("device_")
        for domain, identifier in device_entry.identifiers
        if domain == DOMAIN and identifier.startswith("device_")
    }
    if len(device_ids) != 1:
        return False

    runtime_data = config_entry.runtime_data
    coordinator = runtime_data.intelligent_coordinator
    if (
        coordinator is None
        or not coordinator.last_update_success
        or not isinstance(coordinator.data, dict)
    ):
        return False

    intelligent_accounts = {
        account_number
        for account_number, capabilities in runtime_data.capabilities_by_account.items()
        if capabilities.has_intelligent_dispatches
    }
    if not intelligent_accounts or not intelligent_accounts.issubset(coordinator.data):
        return False

    device_id = next(iter(device_ids))
    for account_number in intelligent_accounts:
        data = coordinator.data[account_number]
        if not isinstance(data, dict):
            return False
        devices = data.get("devices")
        if not isinstance(devices, list):
            return False
        if any(not isinstance(device, dict) for device in devices):
            return False
        if any(device.get("id") == device_id for device in devices):
            return False

    return True


async def _async_update_options(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
    """Handle options update."""
    # update entry replacing data with new options
    hass.config_entries.async_update_entry(
        config_entry, data={**config_entry.data, **config_entry.options}
    )
    await hass.config_entries.async_reload(config_entry.entry_id)
