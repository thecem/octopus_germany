"""Tests for tariff capability detection and conditional API fields."""

import asyncio
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

# HA 2026.10 installs its validation alias before integrations import voluptuous.
import homeassistant
import voluptuous as vol
from aiohttp import ClientConnectionError, web
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from custom_components.octopus_germany import _async_fetch_account_data
from custom_components.octopus_germany.api.accounts import AccountDiscoveryError
from custom_components.octopus_germany.api.queries import (
    AGREEMENT_STANDING_CHARGES_QUERY,
    ELECTRICITY_METERS_QUERY,
    VEHICLE_DETAILS_QUERY,
)
from custom_components.octopus_germany.binary_sensor import (
    OctopusIntelligentDispatchingBinarySensor,
    _create_intelligent_binary_entities,
)
from custom_components.octopus_germany.config_flow import (
    OctopusGermanyConfigFlow,
    build_options_schema,
)
from custom_components.octopus_germany.const import (
    CONF_EMAIL,
    CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS,
    CONF_INTELLIGENT_UPDATE_INTERVAL,
    CONF_PASSWORD,
    CONF_UPDATE_INTERVAL,
    DEFAULT_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
    DOMAIN,
    INTELLIGENT_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)
from custom_components.octopus_germany.coordinator import (
    OctopusDataCoordinator,
    normalize_update_interval,
)
from custom_components.octopus_germany.cost_report import (
    build_cost_report_basis_rows,
    build_daily_cost_report,
    build_monthly_cost_summaries,
    cost_report_headers,
    format_cost_report_value,
)
from custom_components.octopus_germany.data_processing import (
    calculate_dispatch_state,
    create_empty_account_data,
    extract_charging_sessions,
    extract_device_data,
    extract_gross_rate,
    extract_meter_data,
    get_electricity_meter_type,
    get_product_type,
    merge_graphql_responses,
    merge_normalized_account_data,
    normalize_agreement_prices,
    normalize_agreement_products,
    normalize_direct_products,
    normalize_timeslots,
    normalize_unit_rate_forecast,
    process_ledgers,
)
from custom_components.octopus_germany.entities.charging import (
    OctopusElectricitySmartMeterReadingsSensor as ChargingSmartMeterReadingsSensor,
)
from custom_components.octopus_germany.entities.electricity import (
    OctopusCombinedElectricityPriceSensor,
    OctopusElectricityPriceSensor,
    OctopusSection14aModuleSensor,
    OctopusVariableGridFeeSensor,
)
from custom_components.octopus_germany.file_exports import (
    OctopusExportDownloadView,
    async_notify_export_ready,
    async_register_export_download_view,
    export_file_path,
)
from custom_components.octopus_germany.grid_fee_schedule import load_grid_fee_schedule
from custom_components.octopus_germany.lifecycle import (
    _merge_intelligent_coordinator_data,
    _migrate_legacy_device_entity_ids,
    async_remove_config_entry_device,
)
from custom_components.octopus_germany.lifecycle import (
    async_setup_entry as async_setup_integration_entry,
)
from custom_components.octopus_germany.lifecycle import (
    async_unload_entry as async_unload_integration_entry,
)
from custom_components.octopus_germany.models import (
    TariffCapabilities,
    account_has_electricity,
    detect_tariff_capabilities,
    filter_active_accounts,
    has_intelligent_capability,
    select_primary_account,
)
from custom_components.octopus_germany.octopus_germany import (
    ACCOUNT_DISCOVERY_QUERY,
    COMPREHENSIVE_QUERY,
    INTELLIGENT_DATA_QUERY,
    OctopusGermany,
    SmartMeterFetchError,
    TokenManager,
)
from custom_components.octopus_germany.sensor import (
    OctopusElectricityBalanceSensor,
    OctopusElectricitySmartMeterReadingsSensor,
    OctopusSmartChargingSessionsSensor,
    _create_device_entities,
    _create_electricity_meter_register_sensors,
    get_electricity_meter_device_info,
    get_electricity_meter_specific_device_info,
)
from custom_components.octopus_germany.sensor import (
    async_setup_entry as async_setup_sensor_entry,
)
from custom_components.octopus_germany.service_handlers import (
    _fetch_grid_fee_schedules,
    _group_readings_by_local_date,
    _is_eam_2025_module3_prefill,
    _measurement_range_bounds,
    _parse_manual_module3_rates,
    _resolve_account_context,
    _summarize_measurement_metadata,
)
from custom_components.octopus_germany.services import (
    async_handle_refresh_intelligent_data,
    async_request_intelligent_refresh,
)
from custom_components.octopus_germany.switch import (
    BoostChargeSwitch,
    OctopusSwitch,
    _get_intelligent_devices,
)
from custom_components.octopus_germany.tariff import (
    format_uk_rates,
    get_active_grid_fee,
    get_active_timeslot_rate,
    get_current_forecast_rate,
    get_next_grid_fee_change,
    get_next_price_change,
    is_product_current,
    normalize_variable_grid_fees,
    parse_tariff_time,
)


class TariffCapabilitiesTest(unittest.TestCase):
    """Verify feature detection for supported account response shapes."""

    def test_device_removal_only_allows_confirmed_missing_devices(self) -> None:
        """Only devices absent from the last successful refresh can be removed."""

        async def exercise() -> None:
            coordinator = Mock(
                last_update_success=True,
                data={
                    "account-1": {
                        "devices": [{"id": "active-device"}],
                    }
                },
            )
            config_entry = Mock(
                entry_id="entry-1",
                runtime_data=Mock(
                    intelligent_coordinator=coordinator,
                    capabilities_by_account={
                        "account-1": Mock(has_intelligent_dispatches=True)
                    },
                ),
            )
            active_device = Mock(
                config_entry_id="entry-1",
                identifiers={(DOMAIN, "device_active-device")},
            )
            removed_device = Mock(
                config_entry_id="entry-1",
                identifiers={(DOMAIN, "device_removed-device")},
            )
            unrelated_device = Mock(
                config_entry_id="entry-1",
                identifiers={(DOMAIN, "A-EXAMPLE")},
            )

            assert not await async_remove_config_entry_device(
                Mock(), config_entry, active_device
            )
            assert await async_remove_config_entry_device(
                Mock(), config_entry, removed_device
            )
            assert not await async_remove_config_entry_device(
                Mock(), config_entry, unrelated_device
            )

            coordinator.last_update_success = False
            assert not await async_remove_config_entry_device(
                Mock(), config_entry, removed_device
            )
            coordinator.last_update_success = True
            coordinator.data = {}
            assert not await async_remove_config_entry_device(
                Mock(), config_entry, removed_device
            )

        asyncio.run(exercise())

    def test_setup_retries_failed_login_without_guessing_the_cause(self) -> None:
        """A failed login may be transient and must not permanently fail setup."""
        api = Mock(login=AsyncMock(return_value=False), fetch_accounts=AsyncMock())
        hass = Mock()
        entry = Mock(data={"email": "test@example.com", "password": "test-password"})

        with patch(
            "custom_components.octopus_germany.lifecycle.OctopusGermany",
            return_value=api,
        ):
            with self.assertRaises(ConfigEntryNotReady):
                asyncio.run(async_setup_integration_entry(hass, entry))

        api.fetch_accounts.assert_not_awaited()
        hass.config_entries.async_forward_entry_setups.assert_not_called()

    def test_setup_retries_after_real_login_transport_failures(self) -> None:
        """Transport exceptions from the GraphQL client lead to an HA retry."""
        for error in (ClientConnectionError("offline"), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                api = object.__new__(OctopusGermany)
                api._email = "test@example.com"
                api._password = "test-password"  # noqa: S105
                api._token_manager = TokenManager()
                client = Mock(execute_async=AsyncMock(side_effect=error))
                hass = Mock()
                entry = Mock(
                    data={"email": "test@example.com", "password": "test-password"}
                )
                with (
                    patch(
                        "custom_components.octopus_germany.lifecycle.OctopusGermany",
                        return_value=api,
                    ),
                    patch(
                        "custom_components.octopus_germany.octopus_germany.GraphqlClient",
                        return_value=client,
                    ),
                    patch(
                        "custom_components.octopus_germany.octopus_germany.asyncio.sleep",
                        new=AsyncMock(),
                    ),
                    self.assertRaises(ConfigEntryNotReady),
                ):
                    asyncio.run(async_setup_integration_entry(hass, entry))
                assert client.execute_async.await_count == 5

    def test_setup_handles_account_discovery_failure(self) -> None:
        """Stored account numbers allow setup; otherwise Home Assistant retries."""

        async def exercise(error: Exception, has_stored_account: bool) -> None:
            hass = Mock()
            hass.config_entries.async_forward_entry_setups = AsyncMock()
            entry = Mock(
                entry_id="test-entry",
                data={
                    "email": "test@example.com",
                    "password": "test-password",
                    **({"account_number": "account-1"} if has_stored_account else {}),
                },
                options={},
            )
            api = Mock(
                login=AsyncMock(return_value=True),
                fetch_accounts=AsyncMock(side_effect=error),
            )
            coordinator = Mock(data={}, async_config_entry_first_refresh=AsyncMock())
            with (
                patch(
                    "custom_components.octopus_germany.lifecycle.OctopusGermany",
                    return_value=api,
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.OctopusDataCoordinator",
                    return_value=coordinator,
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.async_setup_statistics_import",
                    new=AsyncMock(),
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.dr.async_get",
                    return_value=Mock(),
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle._migrate_legacy_device_entity_ids"
                ),
            ):
                if has_stored_account:
                    assert await async_setup_integration_entry(hass, entry)
                    assert entry.runtime_data.account_numbers == ["account-1"]
                else:
                    with self.assertRaises(ConfigEntryNotReady):
                        await async_setup_integration_entry(hass, entry)
                    hass.config_entries.async_forward_entry_setups.assert_not_awaited()

        for error in (ClientConnectionError("offline"), AccountDiscoveryError("API")):
            asyncio.run(exercise(error, False))
            asyncio.run(exercise(error, True))

    def test_setup_reports_unusable_accounts_as_retryable(self) -> None:
        """Do not silently fail when no account can be used during setup."""
        for accounts, stored in (
            ([], False),
            ([{"number": "A-CLOSED", "status": "DORMANT"}], False),
            ([{"number": "A-CLOSED", "status": "DORMANT"}], True),
        ):
            with self.subTest(accounts=accounts, stored=stored):
                hass = Mock()
                hass.config_entries.async_forward_entry_setups = AsyncMock()
                entry = Mock(
                    data={
                        "email": "test@example.com",
                        "password": "test-password",
                        **({"account_number": "A-CLOSED"} if stored else {}),
                    },
                    options={},
                )
                api = Mock(
                    login=AsyncMock(return_value=True),
                    fetch_accounts=AsyncMock(return_value=accounts),
                )
                with (
                    patch(
                        "custom_components.octopus_germany.lifecycle.OctopusGermany",
                        return_value=api,
                    ),
                    self.assertRaises(ConfigEntryNotReady),
                ):
                    asyncio.run(async_setup_integration_entry(hass, entry))
                hass.config_entries.async_forward_entry_setups.assert_not_awaited()

    def test_setup_retry_recovers_when_account_becomes_active(self) -> None:
        """A later successful discovery can complete setup without replacing the entry."""

        async def exercise() -> None:
            hass = Mock()
            hass.config_entries.async_forward_entry_setups = AsyncMock()
            entry = Mock(
                entry_id="test-entry",
                data={"email": "test@example.com", "password": "test-password"},
                options={},
            )
            api = Mock(
                login=AsyncMock(return_value=True),
                fetch_accounts=AsyncMock(
                    side_effect=[
                        [{"number": "A-EXAMPLE", "status": "DORMANT"}],
                        [{"number": "A-EXAMPLE", "status": "ACTIVE"}],
                    ]
                ),
            )
            coordinator = Mock(data={}, async_config_entry_first_refresh=AsyncMock())
            with (
                patch(
                    "custom_components.octopus_germany.lifecycle.OctopusGermany",
                    return_value=api,
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.OctopusDataCoordinator",
                    return_value=coordinator,
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.async_setup_statistics_import",
                    new=AsyncMock(),
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.dr.async_get",
                    return_value=Mock(),
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle._migrate_legacy_device_entity_ids"
                ),
            ):
                with self.assertRaises(ConfigEntryNotReady):
                    await async_setup_integration_entry(hass, entry)
                hass.config_entries.async_forward_entry_setups.assert_not_awaited()
                assert await async_setup_integration_entry(hass, entry)
                assert entry.runtime_data.account_numbers == ["A-EXAMPLE"]
                hass.config_entries.async_forward_entry_setups.assert_awaited_once()

        asyncio.run(exercise())

    def test_base_poll_failure_retries_setup_and_recovers_availability(self) -> None:
        """A failed poll must not make stale account data look current."""

        async def exercise() -> None:
            hass = Mock(data={}, is_stopping=False, loop=asyncio.get_running_loop())
            hass.config_entries.async_forward_entry_setups = AsyncMock()
            entry = Mock(
                entry_id="test-entry",
                state=ConfigEntryState.SETUP_IN_PROGRESS,
                pref_disable_polling=True,
                data={
                    "email": "test@example.com",
                    "password": "test-password",
                    "account_numbers": ["account-1", "account-2"],
                    "account_number": "account-1",
                },
                options={},
            )
            api = Mock(
                login=AsyncMock(return_value=True),
                fetch_accounts=AsyncMock(return_value=[]),
            )
            account_data = {"account-1": {"devices": []}}
            fetch = AsyncMock(side_effect=[{}, account_data, {}, account_data])
            with (
                patch(
                    "custom_components.octopus_germany.lifecycle.OctopusGermany",
                    return_value=api,
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle._async_fetch_account_data",
                    new=fetch,
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.async_setup_statistics_import",
                    new=AsyncMock(),
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle.dr.async_get",
                    return_value=Mock(),
                ),
                patch(
                    "custom_components.octopus_germany.lifecycle._migrate_legacy_device_entity_ids"
                ),
            ):
                with self.assertRaises(ConfigEntryNotReady):
                    await async_setup_integration_entry(hass, entry)
                hass.config_entries.async_forward_entry_setups.assert_not_awaited()

                assert await async_setup_integration_entry(hass, entry)
                coordinator = entry.runtime_data.coordinator
                assert isinstance(coordinator, OctopusDataCoordinator)
                entity = OctopusElectricityBalanceSensor("account-1", coordinator)
                missing_account = OctopusElectricityBalanceSensor(
                    "account-2", coordinator
                )
                assert entity.available
                assert not missing_account.available
                setattr(  # noqa: B010
                    coordinator.update_method,
                    "last_api_call",
                    datetime.now(UTC) - timedelta(hours=1),
                )
                await coordinator.async_refresh()
                assert not coordinator.last_update_success
                assert not entity.available
                assert coordinator.data == account_data

                setattr(  # noqa: B010
                    coordinator.update_method, "last_api_call", datetime.now(UTC)
                )
                await coordinator.async_refresh()
                assert coordinator.last_update_success
                assert entity.available
                assert fetch.await_count == 4
                await coordinator.async_shutdown()

        asyncio.run(exercise())

    def test_intelligent_refresh_does_not_hide_base_poll_failure(self) -> None:
        """An Intelligent update cannot mark a failed base poll as successful."""
        coordinator = Mock(
            data={"account-1": {"devices": []}}, last_update_success=False
        )
        intelligent = Mock(data={"account-1": {"devices": [{"id": "device-1"}]}})

        _merge_intelligent_coordinator_data(coordinator, intelligent)

        assert not coordinator.last_update_success
        coordinator.async_update_listeners.assert_called_once()

    def test_dispatch_sensor_cleans_up_its_coordinator_and_timer(self) -> None:
        """Unsubscribe the listener and timer when the sensor is removed."""
        listener_cancel = Mock()
        timer_cancel = Mock()
        coordinator = Mock(
            data={"account-1": {"devices": []}},
            async_add_listener=Mock(return_value=listener_cancel),
        )
        sensor = OctopusIntelligentDispatchingBinarySensor(
            "account-1", coordinator, "device-1", "Car"
        )
        sensor.hass = Mock()
        with patch(
            "custom_components.octopus_germany.binary_sensor.async_track_time_interval",
            return_value=timer_cancel,
        ) as track_interval:
            asyncio.run(sensor.async_added_to_hass())
            coordinator.async_add_listener.assert_called_once_with(
                sensor._handle_coordinator_update,
                None,
            )
            track_interval.assert_called_once_with(
                sensor.hass,
                sensor._periodic_update,
                timedelta(seconds=30),
            )
            with patch.object(sensor, "async_write_ha_state") as write_state:
                track_interval.call_args.args[1](datetime.now(UTC))
                write_state.assert_called_once_with()
            sensor._call_on_remove_callbacks()
        listener_cancel.assert_called_once_with()
        timer_cancel.assert_called_once_with()

    def test_setup_registers_account_devices_without_deprecated_mapping(self) -> None:
        """Register all account devices without unpacking DeviceInfo."""
        api = Mock(login=AsyncMock(return_value=True), fetch_accounts=AsyncMock())
        api.fetch_accounts.return_value = []
        coordinator = Mock(
            data={},
            async_config_entry_first_refresh=AsyncMock(),
        )
        entry = Mock(
            entry_id="test-entry",
            data={
                "email": "test@example.com",
                "password": "test-password",
                "account_numbers": ["account-1", "account-2"],
                "account_number": "account-1",
            },
            options={},
        )
        hass = Mock(data={})
        hass.config_entries.async_forward_entry_setups = AsyncMock()
        hass.services.has_service.return_value = True
        registry = Mock()
        with (
            patch(
                "custom_components.octopus_germany.lifecycle.OctopusGermany",
                return_value=api,
            ),
            patch(
                "custom_components.octopus_germany.lifecycle.OctopusDataCoordinator",
                return_value=coordinator,
            ) as coordinator_factory,
            patch(
                "custom_components.octopus_germany.lifecycle.async_setup_statistics_import",
                new=AsyncMock(),
            ),
            patch(
                "custom_components.octopus_germany.lifecycle.dr.async_get",
                return_value=registry,
            ),
            patch(
                "custom_components.octopus_germany.lifecycle._migrate_legacy_device_entity_ids"
            ),
            patch.object(DeviceInfo, "keys", side_effect=AssertionError("Deprecated")),
        ):
            self.assertTrue(asyncio.run(async_setup_integration_entry(hass, entry)))

        self.assertIs(entry.runtime_data.api, api)
        self.assertIs(coordinator_factory.call_args.kwargs["config_entry"], entry)
        self.assertIs(entry.runtime_data.coordinator, coordinator)
        self.assertEqual(
            entry.runtime_data.account_numbers, ["account-1", "account-2"]
        )
        self.assertIsNone(entry.runtime_data.intelligent_coordinator)
        self.assertEqual(registry.async_get_or_create.call_count, 2)
        for index, account in enumerate(["account-1", "account-2"]):
            self.assertEqual(
                registry.async_get_or_create.call_args_list[index].kwargs,
                {
                    "config_entry_id": "test-entry",
                    "identifiers": {("octopus_germany", account)},
                    "name": f"Octopus Energy Germany ({account})",
                    "manufacturer": "Octopus Energy Germany",
                    "configuration_url": "https://my.octopusenergy.de/",
                    "entry_type": DeviceEntryType.SERVICE,
                },
            )

    def test_runtime_data_resolves_the_matching_loaded_account(self) -> None:
        """Find the right coordinator and API without using a global data cache."""
        first_coordinator = Mock(data={"account-1": {}})
        second_coordinator = Mock(data={"account-2": {}})
        first_api, second_api = Mock(), Mock()
        hass = Mock()
        hass.config_entries.async_loaded_entries.return_value = [
            Mock(runtime_data=Mock(coordinator=first_coordinator, api=first_api)),
            Mock(runtime_data=Mock(coordinator=second_coordinator, api=second_api)),
        ]
        self.assertEqual(
            _resolve_account_context(hass, "account-2"),
            (second_coordinator, second_api),
        )
        with self.assertRaises(ServiceValidationError):
            _resolve_account_context(hass, "unloaded-account")

    def test_unloading_entries_keeps_integration_services(self) -> None:
        """Actions stay registered even after the last entry unloads."""

        async def exercise(other_entry_loaded: bool) -> None:
            coordinator = Mock(async_shutdown=AsyncMock())
            intelligent = Mock(async_shutdown=AsyncMock())
            entry = Mock(
                entry_id="entry-1",
                runtime_data=Mock(
                    coordinator=coordinator, intelligent_coordinator=intelligent
                ),
            )
            hass = Mock()
            hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
            hass.config_entries.async_loaded_entries.return_value = [
                entry,
                *([Mock(entry_id="entry-2")] if other_entry_loaded else []),
            ]
            hass.services.has_service.return_value = True
            self.assertTrue(
                await async_unload_integration_entry(hass, entry)
            )
            coordinator.async_shutdown.assert_awaited_once()
            intelligent.async_shutdown.assert_awaited_once()
            hass.services.async_remove.assert_not_called()

        asyncio.run(exercise(other_entry_loaded=True))
        asyncio.run(exercise(other_entry_loaded=False))

    def test_config_flow_does_not_declare_obsolete_connection_class(self) -> None:
        assert "CONNECTION_CLASS" not in OctopusGermanyConfigFlow.__dict__
        repository = Path(__file__).resolve().parents[1]
        manifest = json.loads(
            (repository / "custom_components/octopus_germany/manifest.json").read_text(
                encoding="utf-8"
            )
        )
        assert manifest["iot_class"] == "cloud_polling"

    def test_marketplace_metadata_targets_home_assistant_2026122(self) -> None:
        repository = Path(__file__).resolve().parents[1]
        integration = repository / "custom_components" / "octopus_germany"
        metadata = json.loads((repository / "hacs.json").read_text(encoding="utf-8"))
        manifest = json.loads(
            (integration / "manifest.json").read_text(encoding="utf-8")
        )
        assert metadata["homeassistant"] == "2026.12.2"
        assert (
            "homeassistant==2026.12.2"
            in (repository / "requirements.txt")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        assert (integration / "brand/icon.png").is_file()
        assert (integration / "brand/icon@2x.png").is_file()
        categories = json.loads(
            (
                Path(homeassistant.__file__).parent
                / "generated/integration_categories.json"
            ).read_text(encoding="utf-8")
        )
        known_categories = {
            f"{category['slug']}.{subcategory['slug']}"
            for category in categories
            for subcategory in category["subcategories"]
        }
        assert manifest["categories"] == ["energy.energy_prices", "energy.ev_charging"]
        assert set(manifest["categories"]) <= known_categories
        top_section = (repository / "RELEASE_NOTES.md").read_text(encoding="utf-8")
        assert top_section.splitlines()[2].startswith(
            f"## Version {manifest['version']} ("
        )

    def test_electricity_meter_type_uses_gateway_not_data_availability(self) -> None:
        cases = [
            ({"meterType": "MME", "hasSmartMeterGateway": True}, "iMSys"),
            ({"meterType": "MME", "hasSmartMeterGateway": False}, "MME"),
            ({"meterType": "MME"}, "MME"),
            ({"meterType": "MME", "hasSmartMeterGateway": None}, "MME"),
            ({"hasSmartMeterGateway": True}, "iMSys"),
            ({"hasSmartMeterGateway": False}, "Unknown"),
            ({"meterType": "CONVENTIONAL"}, "CONVENTIONAL"),
            ({"meterType": None}, "Unknown"),
            ({"shouldReceiveSmartMeterData": True}, "Unknown"),
            ({}, "Unknown"),
            (None, "Unknown"),
        ]
        for meter, expected in cases:
            with self.subTest(meter=meter):
                self.assertEqual(get_electricity_meter_type(meter), expected)

    def test_meter_devices_distinguish_historical_meter_from_imsys(self) -> None:
        old_meter = {
            "id": "meter-old",
            "number": "meter-number-old",
            "hasSmartMeterGateway": False,
            "activeTo": "2025-09-27",
        }
        new_meter = {
            "id": "meter-new",
            "number": "meter-number-new",
            "meterType": "MME",
            "hasSmartMeterGateway": True,
        }

        old_device = get_electricity_meter_specific_device_info("account-1", old_meter)
        new_device = get_electricity_meter_specific_device_info("account-1", new_meter)

        assert old_device["model"] == "Electricity Meter"
        assert new_device["model"] == "iMSys"
        assert old_device["identifiers"] != new_device["identifiers"]
        assert old_device["name"] == "Electricity Meter (meter-number-old)"
        assert new_meter["meterType"] == "MME"

    def test_account_meter_device_uses_api_type_and_handles_missing_meter(self) -> None:
        for meter, expected in [
            ({"number": "meter-1", "meterType": "MME"}, "MME"),
            ({"meterType": "MME", "hasSmartMeterGateway": True}, "iMSys"),
            (None, "Electricity Meter"),
        ]:
            with self.subTest(meter=meter):
                device = get_electricity_meter_device_info(
                    {"account-1": {"meter": meter}}, "account-1"
                )
                assert device["model"] == expected
        assert (
            get_electricity_meter_device_info({}, "account-1")["model"]
            == "Electricity Meter"
        )

    def test_electricity_sensor_attributes_classify_meter_consistently(self) -> None:
        for gateway, expected in [(True, "iMSys"), (False, "MME")]:
            with self.subTest(gateway=gateway):
                coordinator = Mock(
                    last_update_success=True,
                    data={
                        "account-1": {
                            "meter": {
                                "meterType": "MME",
                                "hasSmartMeterGateway": gateway,
                            },
                            "electricity_smart_meter_readings": [{"value": "1.5"}],
                        }
                    },
                )
                price = OctopusElectricityPriceSensor("account-1", coordinator)
                consumption = OctopusElectricitySmartMeterReadingsSensor(
                    "account-1", coordinator
                )
                assert price.extra_state_attributes["meter_type"] == expected
                assert consumption.extra_state_attributes["meter_type"] == expected
                assert consumption.native_value == 1.5

    def test_comprehensive_query_requests_gateway_for_electricity_meters(self) -> None:
        electricity_fields = COMPREHENSIVE_QUERY.split("electricityMalos", 1)[1]
        electricity_fields = electricity_fields.split("gasMalos", 1)[0]
        assert "hasSmartMeterGateway" in electricity_fields
        assert "meterType" in electricity_fields

    def test_meter_discovery_query_uses_supported_fields_and_gateway(self) -> None:
        assert "meterType" not in ELECTRICITY_METERS_QUERY
        assert "hasSmartMeterGateway" in ELECTRICITY_METERS_QUERY

    def test_extract_meter_data_keeps_all_meters_and_contract_status(self) -> None:
        account_data = {
            "allProperties": [
                {
                    "electricityMalos": [
                        {
                            "maloNumber": "malo-active",
                            "agreements": [{"isActive": True}],
                            "meters": [
                                {
                                    "id": "meter-active",
                                    "number": "0251",
                                    "meloNumber": "melo-active",
                                }
                            ],
                        },
                        {
                            "maloNumber": "malo-old",
                            "agreements": [{"isActive": False}],
                            "meter": {
                                "id": "meter-singular",
                                "number": "meter-singular",
                                "meloNumber": "melo-singular",
                            },
                            "meters": [
                                {
                                    "id": "meter-2",
                                    "number": "1LGZ",
                                    "meloNumber": "melo-old",
                                },
                                {"id": "meter-3", "number": "meter-3"},
                                {"id": "meter-4", "number": "meter-4"},
                                {
                                    "number": "meter-without-id",
                                    "meloNumber": "melo-without-id",
                                },
                            ],
                        },
                    ]
                }
            ]
        }

        meters = extract_meter_data(account_data)["electricity_meters"]

        assert len(meters) == 6
        assert meters[0]["number"] == "0251"
        assert meters[0]["malo_agreement_active"]
        assert meters[0]["malo_number"] == "malo-active"
        assert all(not meter["malo_agreement_active"] for meter in meters[1:])
        locations = extract_meter_data(account_data)["electricity_meter_locations"]
        assert {location["melo_number"] for location in locations} == {
            "melo-active",
            "melo-singular",
            "melo-old",
            "melo-without-id",
        }

    def test_meter_register_sensor_uses_meter_id_and_obis_history(self) -> None:
        account_data = {
            "electricity_meters": [
                {
                    "id": "meter-1",
                    "number": "1LGZ",
                    "meterType": "MME",
                    "hasSmartMeterGateway": False,
                    "malo_number": "malo-1",
                    "malo_agreement_active": True,
                }
            ]
        }
        coordinator = Mock()
        coordinator.data = {
            "account-1": {
                "electricity_meter_readings": {
                    "meter-1": [
                        *[
                            {
                                "value": str(1234.5 - index),
                                "readAt": f"2026-10-{1 + index:02d}T12:00:00+02:00",
                                "registerObisCode": "1-0:1.8.0",
                            }
                            for index in range(25)
                        ],
                        {
                            "value": "75.25",
                            "readAt": "2026-10-01T12:00:00+02:00",
                            "registerObisCode": "1-0:2.8.0",
                        },
                    ]
                }
            }
        }
        coordinator.last_update_success = True

        sensors = _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

        assert len(sensors) == 2
        assert sensors[0].native_value == 1234.5
        assert sensors[1].native_value == 75.25
        assert sensors[0].extra_state_attributes["meter_id"] == "meter-1"
        assert sensors[0].extra_state_attributes["meter_type"] == "MME"
        assert sensors[0].extra_state_attributes["api_meter_type"] == "MME"
        assert sensors[0].extra_state_attributes["has_smart_meter_gateway"] is False
        assert sensors[0].extra_state_attributes["meter_type_source"] == "meterType"
        assert sensors[0].extra_state_attributes["malo_agreement_active"]
        assert len(sensors[0].extra_state_attributes["reading_history"]) == 25
        assert (
            sensors[0].extra_state_attributes["reading_history"][0]["value_kwh"]
            == 1234.5
        )

    def test_fetch_electricity_meter_register_readings_follows_all_pages(self) -> None:
        api = object.__new__(OctopusGermany)
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(
            side_effect=[
                {
                    "data": {
                        "electricityMeterReadings": {
                            "edges": [
                                {
                                    "node": {
                                        "value": "1234.5",
                                        "registerObisCode": "1-0:1.8.0",
                                    }
                                }
                            ],
                            "pageInfo": {"hasNextPage": True, "endCursor": "r1"},
                        }
                    }
                },
                {
                    "data": {
                        "electricityMeterReadings": {
                            "edges": [
                                {
                                    "node": {
                                        "value": "1200.0",
                                        "registerObisCode": "1-0:1.8.0",
                                    }
                                }
                            ],
                            "pageInfo": {"hasNextPage": False, "endCursor": "r2"},
                        }
                    }
                },
            ]
        )
        api._get_graphql_client = Mock(return_value=client)

        readings = asyncio.run(
            api.fetch_electricity_meter_register_readings("account-1", "meter-1")
        )

        assert readings == [
            {"value": "1234.5", "registerObisCode": "1-0:1.8.0"},
            {"value": "1200.0", "registerObisCode": "1-0:1.8.0"},
        ]
        assert client.execute_async.await_count == 2

    def test_latest_reading_selects_newest_valid_total_import_register(self) -> None:
        from custom_components.octopus_germany.lifecycle import (
            _latest_import_reading,
        )

        readings = [
            {
                "registerObisCode": "1-65:1.8.63",
                "value": "0",
                "readAt": "2026-12-03T00:00:00Z",
            },
            {
                "registerObisCode": "1-0:1.8.0",
                "value": "2720",
                "readAt": "2026-12-01T22:30:00Z",
            },
            {
                "registerObisCode": "1-0:1.8.0",
                "value": "2726.423",
                "readAt": "2026-12-02T00:00:00+01:00",
            },
            {
                "registerObisCode": "1.8.0",
                "value": "NaN",
                "readAt": "2026-12-04T00:00:00Z",
            },
            {"registerObisCode": "1.8.0", "value": "3000", "readAt": "invalid"},
            {
                "registerObisCode": "1.8.0",
                "value": "3000",
                "readAt": "2026-12-05T00:00:00",
            },
        ]
        assert _latest_import_reading(readings)["value"] == "2726.423"
        assert _latest_import_reading(readings[:1]) is None
        assert _latest_import_reading([]) is None
        assert (
            _latest_import_reading(
                [
                    {
                        "registerObisCode": "1.8.0",
                        "value": 0,
                        "readAt": "2026-12-01T00:00:00Z",
                    }
                ]
            )["value"]
            == 0
        )

    def test_latest_reading_does_not_use_historical_meter_when_active_missing(
        self,
    ) -> None:
        from custom_components.octopus_germany.lifecycle import (
            _select_latest_import_reading,
        )

        meters = [
            {"id": "old", "is_active": False},
            {"id": "active", "is_active": True},
        ]
        readings = {
            "old": [
                {
                    "registerObisCode": "1.8.0",
                    "value": "12",
                    "readAt": "2026-12-01T00:00:00Z",
                }
            ],
            "active": [
                {
                    "registerObisCode": "1.8.1",
                    "value": "2",
                    "readAt": "2026-12-02T00:00:00Z",
                }
            ],
        }
        with self.assertLogs(
            "custom_components.octopus_germany.lifecycle", "WARNING"
        ) as logs:
            assert _select_latest_import_reading(meters, readings, "account-1") is None
        assert "1.8.0" in logs.output[0]
        assert "active" in logs.output[0]
        del readings["active"]
        assert _select_latest_import_reading(meters, readings, "account-1") is None
        readings["active"] = [
            {
                "registerObisCode": "1.8.0",
                "value": "3",
                "readAt": "2026-12-02T00:00:00Z",
            }
        ]
        assert (
            _select_latest_import_reading(meters, readings, "account-1")["value"] == "3"
        )
        meters[1]["is_active"] = False
        assert (
            _select_latest_import_reading(meters, readings, "account-1")["value"]
            == "12"
        )

    def test_latest_reading_sensor_starts_unavailable_and_recovers(self) -> None:
        account_data = {
            "malo_number": "malo-1",
            "electricity_meters": [{"id": "meter-1"}],
            "electricity_latest_reading": None,
        }
        coordinator = Mock(data={"account-1": account_data}, last_update_success=True)
        hass = Mock()
        entry = Mock(
            entry_id="entry-1",
            data={"account_numbers": ["account-1"]},
            runtime_data=Mock(coordinator=coordinator, account_number="account-1"),
        )
        add_entities = Mock()
        asyncio.run(async_setup_sensor_entry(hass, entry, add_entities))
        sensor = next(
            entity
            for entity in add_entities.call_args.args[0]
            if entity.unique_id == "octopus_account-1_electricity_latest_reading"
        )
        assert not sensor.available
        account_data["electricity_latest_reading"] = {"value": "12"}
        assert sensor.available
        assert sensor.native_value == 12

    def test_register_sensors_skip_empty_and_blank_obis_codes(self) -> None:
        account_data = {"electricity_meters": [{"id": "meter-1"}, {"id": "empty"}]}
        coordinator = Mock(
            data={
                "account-1": {
                    "electricity_meter_readings": {
                        "meter-1": [
                            {"registerObisCode": "1-0:1.8.0", "value": "0"},
                            {"registerObisCode": "2.8.0", "value": None},
                            {"registerObisCode": "2.8.0", "value": ""},
                            {"registerObisCode": "2.8.0", "value": "invalid"},
                            {"registerObisCode": "2.8.0", "value": "NaN"},
                            {"registerObisCode": "2.8.0", "value": "Infinity"},
                            {"registerObisCode": "", "value": "1"},
                            {"registerObisCode": " ", "value": "1"},
                            {"registerObisCode": "1-0: ", "value": "1"},
                            {"value": "1"},
                        ]
                    }
                }
            }
        )

        sensors = _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

        assert len(sensors) == 1
        import_sensor = sensors[0]
        assert import_sensor.native_value == 0
        assert import_sensor.unique_id == "octopus_account-1_meter-1_electricity_1.8.0"
        coordinator.data = None
        assert not _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

    def test_setup_creates_register_sensor_for_fallback_meter_without_malo(
        self,
    ) -> None:
        account_data = {
            "meter": {
                "id": "meter-1",
                "number": "1LGZ",
                "meterType": "MME",
                "hasSmartMeterGateway": False,
            },
            "electricity_meter_readings": {
                "meter-1": [
                    {"registerObisCode": "1-0:1.8.0", "value": "10"},
                    {"registerObisCode": "1-0:2.8.1", "value": "3"},
                ]
            },
        }
        coordinator = Mock(data={"account-1": account_data})
        hass = Mock()
        entry = Mock(
            entry_id="entry-1",
            data={"account_numbers": ["account-1"]},
            runtime_data=Mock(coordinator=coordinator, account_number="account-1"),
        )
        add_entities = Mock()

        asyncio.run(async_setup_sensor_entry(hass, entry, add_entities))

        register_sensors = [
            entity
            for entity in add_entities.call_args.args[0]
            if entity.unique_id.startswith("octopus_account-1_meter-1_electricity_")
        ]
        assert [entity._obis_code for entity in register_sensors] == [
            "1.8.0",
            "2.8.1",
        ]
        assert all(entity.device_info["model"] == "MME" for entity in register_sensors)

    def test_register_sensors_are_created_for_every_meter_in_array(self) -> None:
        account_data = {
            "electricity_meters": [
                {"id": "meter-1", "number": "1LGZ", "meterType": "MME"},
                {
                    "id": "meter-2",
                    "number": "2LGZ",
                    "meterType": "MME",
                    "hasSmartMeterGateway": True,
                },
            ]
        }
        coordinator = Mock(
            data={
                "account-1": {
                    "electricity_meter_readings": {
                        "meter-1": [{"registerObisCode": "1.8.0", "value": "10"}],
                        "meter-2": [{"registerObisCode": "1.8.0", "value": "20"}],
                    }
                }
            }
        )

        sensors = _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

        assert [sensor.unique_id for sensor in sensors] == [
            "octopus_account-1_meter-1_electricity_1.8.0",
            "octopus_account-1_meter-2_electricity_1.8.0",
        ]
        assert [sensor.native_value for sensor in sensors] == [10, 20]
        assert [sensor.device_info["model"] for sensor in sensors] == ["MME", "iMSys"]

    def test_register_sensors_are_not_created_without_readings_for_any_meter(
        self,
    ) -> None:
        account_data = {
            "electricity_meters": [
                {"id": f"meter-{index}", "number": f"serial-{index}"}
                for index in range(1, 5)
            ]
        }
        coordinator = Mock(data={"account-1": {"electricity_meter_readings": {}}})

        sensors = _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

        assert sensors == []

    def test_register_sensors_expose_complete_history_per_obis_code(self) -> None:
        account_data = {
            "electricity_meters": [
                {"id": f"meter-{index}", "number": f"serial-{index}"}
                for index in range(1, 5)
            ]
        }
        readings_by_meter = {
            f"meter-{index}": [
                {
                    "registerObisCode": "1-0:1.8.0",
                    "value": str(index * 10),
                    "readAt": "2026-10-08T12:00:00+02:00",
                },
                {
                    "registerObisCode": "1.8.0",
                    "value": str(index * 10 - 1),
                    "readAt": "2026-10-07T12:00:00+02:00",
                },
                {
                    "registerObisCode": "1-0:2.8.0",
                    "value": str(index),
                    "readAt": "2026-10-08T12:00:00+02:00",
                },
            ]
            for index in range(1, 5)
        }
        coordinator = Mock(
            data={"account-1": {"electricity_meter_readings": readings_by_meter}}
        )

        sensors = _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

        assert len(sensors) == 8
        sensors_by_meter_and_code = {
            (sensor._meter_id, sensor._obis_code): sensor for sensor in sensors
        }
        for index in range(1, 5):
            import_sensor = sensors_by_meter_and_code[(f"meter-{index}", "1.8.0")]
            export_sensor = sensors_by_meter_and_code[(f"meter-{index}", "2.8.0")]
            assert import_sensor.native_value == index * 10
            assert [
                item["value_kwh"]
                for item in import_sensor.extra_state_attributes["reading_history"]
            ] == [index * 10, index * 10 - 1]
            assert export_sensor.native_value == index

    def test_register_sensors_discover_tariff_and_other_obis_codes(self) -> None:
        account_data = {"electricity_meters": [{"id": "meter-1", "number": "meter-1"}]}
        coordinator = Mock(
            last_update_success=True,
            data={
                "account-1": {
                    "electricity_meter_readings": {
                        "meter-1": [
                            {"registerObisCode": "1-0:1.8.1", "value": "NaN"},
                            {"registerObisCode": "1-0:1.8.1", "value": "10"},
                            {"registerObisCode": "1.8.1", "value": "9"},
                            {"registerObisCode": "1.8.2", "value": "20"},
                            {"registerObisCode": "1-0:2.8.1", "value": "30"},
                            {"registerObisCode": " 1-0:9.9.9 ", "value": "40"},
                        ]
                    }
                }
            },
        )

        sensors = _create_electricity_meter_register_sensors(
            "account-1", account_data, coordinator
        )

        assert [sensor._obis_code for sensor in sensors] == [
            "1.8.1",
            "1.8.2",
            "2.8.1",
            "9.9.9",
        ]
        assert [sensor.native_value for sensor in sensors] == [
            10,
            20,
            30,
            40,
        ]
        assert [sensor.name for sensor in sensors] == [
            "Import total (1.8.1)",
            "Import total (1.8.2)",
            "Export total (2.8.1)",
            "Register (9.9.9)",
        ]
        assert len({sensor.unique_id for sensor in sensors}) == len(sensors)
        assert len({sensor.suggested_object_id for sensor in sensors}) == len(sensors)
        assert sensors[0].native_unit_of_measurement == "kWh"
        assert sensors[-1].native_unit_of_measurement is None
        assert sensors[-1].device_class is None
        assert sensors[-1].state_class is None
        assert sensors[-1].extra_state_attributes["reading_history"][0]["value"] == 40
        assert len(sensors[0].extra_state_attributes["reading_history"]) == 2

    def test_register_sensors_discover_later_readings_without_duplicates(self) -> None:
        account_data = {
            "malo_number": "malo-1",
            "electricity_meters": [{"id": "meter-1"}],
            "electricity_meter_readings": {},
        }
        coordinator = Mock(data={"account-1": account_data})
        hass = Mock()
        entry = Mock(
            entry_id="entry-1",
            data={"account_numbers": ["account-1"]},
            runtime_data=Mock(coordinator=coordinator, account_number="account-1"),
        )
        add_entities = Mock()

        asyncio.run(async_setup_sensor_entry(hass, entry, add_entities))
        listener = coordinator.async_add_listener.call_args.args[0]
        entry.async_on_unload.assert_called_once_with(
            coordinator.async_add_listener.return_value
        )
        add_entities.reset_mock()
        account_data["electricity_meters"].append(
            {"id": "meter-2", "number": "serial-2"}
        )
        account_data["electricity_meter_readings"]["meter-1"] = [
            {"registerObisCode": "1.8.1", "value": "10"}
        ]
        listener()
        listener()

        add_entities.assert_called_once()
        added_entities = add_entities.call_args.args[0]
        assert len(added_entities) == 1
        assert {(entity._meter_id, entity._obis_code) for entity in added_entities} == {
            ("meter-1", "1.8.1")
        }

    def test_fetch_electricity_meters_follows_all_pages(self) -> None:
        api = object.__new__(OctopusGermany)
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(
            side_effect=[
                {
                    "data": {
                        "electricityMeters": {
                            "edges": [{"node": {"id": "meter-1"}}],
                            "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
                        }
                    }
                },
                {
                    "data": {
                        "electricityMeters": {
                            "edges": [{"node": {"id": "meter-2"}}],
                            "pageInfo": {"hasNextPage": False, "endCursor": "c2"},
                        }
                    }
                },
            ]
        )
        api._get_graphql_client = Mock(return_value=client)

        meters = asyncio.run(api.fetch_electricity_meters("account-1", "melo-1"))

        assert meters == [{"id": "meter-1"}, {"id": "meter-2"}]
        assert client.execute_async.await_count == 2
        assert (
            client.execute_async.await_args_list[1].kwargs["variables"]["after"] == "c1"
        )

    def test_fetch_electricity_meters_keeps_partial_data_with_graphql_errors(
        self,
    ) -> None:
        api = object.__new__(OctopusGermany)
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(
            return_value={
                "data": {
                    "electricityMeters": {
                        "edges": [
                            {
                                "node": {
                                    "id": "meter-1",
                                    "hasSmartMeterGateway": False,
                                }
                            }
                        ],
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                    }
                },
                "errors": [{"message": "Optional field unavailable"}],
            }
        )
        api._get_graphql_client = Mock(return_value=client)

        meters = asyncio.run(api.fetch_electricity_meters("account-1", "melo-1"))

        assert meters == [{"id": "meter-1", "hasSmartMeterGateway": False}]

    def test_standard_dynamic_tariff_has_no_intelligent_features(self) -> None:
        account_data = {
            "allProperties": [
                {
                    "electricityMalos": [
                        {
                            "meter": {"shouldReceiveSmartMeterData": True},
                            "agreements": [
                                {
                                    "product": {
                                        "code": "DYNAMIC-DE",
                                        "fullName": "Dynamic Electricity",
                                        "isTimeOfUse": True,
                                    }
                                }
                            ],
                        }
                    ]
                }
            ]
        }

        capabilities = detect_tariff_capabilities(account_data)

        assert capabilities.has_dynamic_prices
        assert capabilities.has_smart_meter
        assert not capabilities.has_intelligent_dispatches

    def test_normalize_update_interval_applies_default_and_bounds(self) -> None:
        assert normalize_update_interval("invalid", 30) == 30
        assert normalize_update_interval(0, 30) == 1
        assert normalize_update_interval(90, 30) == 60
        assert normalize_update_interval("5", 30) == 5

    def test_intelligent_entity_gate_requires_capability(self) -> None:
        assert not has_intelligent_capability({"devices": [{"id": "x"}]})
        assert has_intelligent_capability(
            {"tariff_capabilities": {"has_intelligent_dispatches": True}}
        )

    def test_account_filter_excludes_terminal_accounts_and_prefers_electricity(
        self,
    ) -> None:
        accounts = [
            {
                "number": "gas",
                "status": "ACTIVE",
                "ledgers": [{"ledgerType": "GAS_LEDGER"}],
            },
            {
                "number": "closed",
                "status": "DORMANT",
                "ledgers": [{"ledgerType": "ELECTRICITY_LEDGER"}],
            },
            {
                "number": "electricity",
                "status": "ACTIVE",
                "ledgers": [{"ledgerType": "ELECTRICITY_LEDGER"}],
            },
        ]

        active_accounts = filter_active_accounts(accounts)

        assert [account["number"] for account in active_accounts] == [
            "gas",
            "electricity",
        ]
        assert select_primary_account(active_accounts) == "electricity"

    def test_account_has_electricity_uses_discovery_ledgers(self) -> None:
        assert account_has_electricity(
            {"ledgers": [{"ledgerType": "ELECTRICITY_LEDGER"}]}
        )
        assert not account_has_electricity({"ledgers": [{"ledgerType": "GAS_LEDGER"}]})

    def test_device_preference_mode_is_scoped_away_from_inverters(self) -> None:
        for query in (
            INTELLIGENT_DATA_QUERY,
            COMPREHENSIVE_QUERY,
            VEHICLE_DETAILS_QUERY,
        ):
            assert "preferences {\n      mode" not in query
            assert "preferences {\n        mode" not in query

        assert "... on SmartFlexVehicle {\n      preferences { mode " in (
            INTELLIGENT_DATA_QUERY
        )
        assert "... on SmartFlexChargePoint {\n      preferences { mode " in (
            INTELLIGENT_DATA_QUERY
        )
        assert (
            "... on SmartFlexVehicle {\n      id\n      name\n      preferences { mode "
            in COMPREHENSIVE_QUERY
        )
        assert (
            "... on SmartFlexChargePoint {\n      preferences { mode "
            in COMPREHENSIVE_QUERY
        )
        assert "... on SmartFlexVehicle {\n      preferences { mode " in (
            VEHICLE_DETAILS_QUERY
        )

    def test_device_preferences_exclude_inverter_fields(self) -> None:
        """Only vehicle and charge-point fragments request fragile fields."""
        for query in (
            INTELLIGENT_DATA_QUERY,
            COMPREHENSIVE_QUERY,
            VEHICLE_DETAILS_QUERY,
        ):
            vehicle = query.split("... on SmartFlexVehicle {", 1)[1]
            charge_point = query.split("... on SmartFlexChargePoint {", 1)[1]
            for field in ("targetType", "unit", "gridExport"):
                assert field in vehicle.split("}", 1)[0]
                assert field in charge_point.split("}", 1)[0]
            assert query.count("targetType") == 2
            assert query.count("gridExport") == 2

        for query in (INTELLIGENT_DATA_QUERY, COMPREHENSIVE_QUERY):
            common_preferences = query.split("preferences {", 1)[1].split(
                "preferenceSetting", 1
            )[0]
            assert "schedules" in common_preferences
            assert all(
                field not in common_preferences
                for field in ("targetType", "unit", "gridExport")
            )
        assert (
            "preferences {"
            not in VEHICLE_DETAILS_QUERY.split("... on SmartFlexVehicle", 1)[0]
        )

    def test_intelligent_refresh_preserves_mixed_device_preferences(self) -> None:
        """Retain the complete mixed-device response and vehicle preferences."""
        api = object.__new__(OctopusGermany)
        api.ensure_token = AsyncMock(return_value=True)
        api.fetch_tariff_capabilities = AsyncMock(
            return_value=TariffCapabilities(has_intelligent_dispatches=True)
        )
        devices = [
            {"id": "inverter-1", "deviceType": "INVERTER", "preferences": {}},
            {
                "id": "vehicle-1",
                "deviceType": "ELECTRIC_VEHICLES",
                "preferences": {
                    "mode": "SMART",
                    "targetType": "PERCENTAGE",
                    "unit": "PERCENT",
                    "gridExport": False,
                },
            },
        ]
        client = Mock(
            execute_async=AsyncMock(return_value={"data": {"devices": devices}})
        )
        api._get_graphql_client = Mock(return_value=client)

        response = asyncio.run(api.fetch_intelligent_data("account-1"))

        assert response == {"data": {"devices": devices}}
        assert client.execute_async.await_args.kwargs["query"] == INTELLIGENT_DATA_QUERY

    def test_charging_sensor_uses_home_assistant_restore_entity(self) -> None:
        from homeassistant.helpers.restore_state import RestoreEntity

        assert issubclass(ChargingSmartMeterReadingsSensor, RestoreEntity)

    def test_device_entity_factory_skips_standard_tariffs(self) -> None:
        assert (
            _create_device_entities(
                "account-1", {"devices": [{"id": "device-1"}]}, Mock()
            )
            == []
        )

    def test_binary_entity_factory_skips_standard_tariffs(self) -> None:
        assert (
            _create_intelligent_binary_entities(
                "account-1", {"devices": [{"id": "device-1"}]}, Mock()
            )
            == []
        )

    def test_switch_device_gate_skips_standard_tariffs(self) -> None:
        assert _get_intelligent_devices({"devices": [{"id": "device-1"}]}) == []

    def test_tariff_helpers_calculate_simple_and_timeslot_rates(self) -> None:
        assert get_active_timeslot_rate({"type": "Simple", "grossRate": "25"}) == 0.25
        assert (
            get_active_timeslot_rate(
                {
                    "type": "TimeOfUse",
                    "timeslots": [
                        {
                            "rate": "10",
                            "activation_rules": [
                                {"from_time": "00:00:00", "to_time": "04:00:00"}
                            ],
                        }
                    ],
                },
                parse_tariff_time("02:00:00"),
            )
            == 0.1
        )

    def test_product_validity_compares_instants_not_iso_strings(self) -> None:
        product = {
            "validFrom": "2026-09-07T00:00:00+00:00",
            "validTo": "2026-09-07T22:00:00+00:00",
        }

        assert is_product_current(
            product, datetime.fromisoformat("2026-09-07T21:00:00+00:00")
        )
        assert not is_product_current(
            product, datetime.fromisoformat("2026-09-07T23:00:00+00:00")
        )

    def test_next_price_change_uses_local_timeslot_boundary(self) -> None:
        product = {
            "type": "TimeOfUse",
            "timeslots": [
                {"activation_rules": [{"from_time": "00:00:00", "to_time": "05:00:00"}]}
            ],
        }

        current_time = datetime.fromisoformat("2026-09-07T04:40:00+02:00")

        assert get_next_price_change(product, current_time) == datetime.fromisoformat(
            "2026-09-07T05:00:00+02:00"
        )

    def test_timeslot_default_uses_home_assistant_local_time(self) -> None:
        local_time = datetime.fromisoformat("2026-07-01T02:30:00+02:00")
        product = {
            "type": "TimeOfUse",
            "timeslots": [
                {
                    "rate": "10",
                    "activation_rules": [
                        {"from_time": "02:00:00", "to_time": "05:00:00"}
                    ],
                }
            ],
        }

        with patch(
            "custom_components.octopus_germany.tariff.local_now",
            return_value=local_time,
        ):
            assert get_active_timeslot_rate(product) == 0.1

    def test_tariff_helper_reads_current_forecast_rate(self) -> None:
        rate = get_current_forecast_rate(
            {
                "unitRateForecast": [
                    {
                        "validFrom": "2026-01-01T00:00:00+00:00",
                        "validTo": "2026-01-01T01:00:00+00:00",
                        "unitRateInformation": {"latestGrossUnitRateCentsPerKwh": "20"},
                    }
                ]
            },
            datetime.fromisoformat("2026-01-01T00:30:00+00:00"),
        )

        assert rate == 0.2

    def test_forecast_rate_path_keeps_utc_clock_available(self) -> None:
        rate = get_current_forecast_rate(
            {
                "unitRateForecast": [
                    {
                        "validFrom": "2026-01-01T00:00:00+00:00",
                        "validTo": "2026-01-01T01:00:00+00:00",
                        "unitRateInformation": {"latestGrossUnitRateCentsPerKwh": "20"},
                    }
                ]
            },
            datetime.fromisoformat("2026-01-01T00:30:00+00:00"),
        )

        assert rate == 0.2

    def test_forecast_rate_uses_home_assistant_local_time(self) -> None:
        product = {
            "unitRateForecast": [
                {
                    "validFrom": "2025-12-31T23:00:00+00:00",
                    "validTo": "2026-01-01T00:40:00+00:00",
                    "unitRateInformation": {"latestGrossUnitRateCentsPerKwh": "20"},
                }
            ]
        }

        with patch(
            "custom_components.octopus_germany.tariffs.dynamic.local_now",
            return_value=datetime.fromisoformat("2026-01-01T00:30:00+01:00"),
        ):
            assert get_current_forecast_rate(product) == 0.2

    def test_token_validity_uses_epoch_safe_utc_time(self) -> None:
        manager = TokenManager()
        manager.set_token("test-token", datetime.now(UTC).timestamp() + 3600)

        assert manager.is_valid

    def test_token_refresh_retries_after_transient_failure(self) -> None:
        manager = TokenManager()
        refresh = AsyncMock(side_effect=RuntimeError("temporary failure"))
        manager.set_refresh_callback(refresh)

        with (
            patch(
                "custom_components.octopus_germany.octopus_germany.asyncio.sleep",
                new=AsyncMock(side_effect=[None, asyncio.CancelledError()]),
            ),
            self.assertRaises(asyncio.CancelledError),
        ):
            asyncio.run(manager._auto_refresh_token())

        refresh.assert_awaited_once_with()

    def test_charging_sessions_sensor_reads_updated_coordinator_data(self) -> None:
        start = datetime.now(UTC).replace(day=1, hour=12, minute=0, second=0)
        session = {
            "device_id": "device-1",
            "device_name": "Car",
            "start": start.isoformat(),
            "energyAdded": {"value": "5.5"},
        }
        coordinator = Mock()
        coordinator.data = {
            "account-1": {"charging_sessions": [session]},
        }
        coordinator.last_update_success = True
        sensor = OctopusSmartChargingSessionsSensor(
            "account-1", coordinator, "Car", "device-1", []
        )

        assert sensor.native_value == 1
        assert sensor.extra_state_attributes["smart_sessions_count"] == 1

        coordinator.data["account-1"]["charging_sessions"] = []

        assert sensor.native_value == 0
        assert sensor.extra_state_attributes["smart_sessions_count"] == 0

    def test_same_named_devices_have_distinct_switch_unique_ids(self) -> None:
        coordinator = Mock()
        coordinator.data = {"account-1": {"devices": []}}
        api = Mock()
        entry = Mock()

        first = {
            "id": "device-1",
            "name": "Tesla Model Y",
            "status": {"isSuspended": False},
        }
        second = {**first, "id": "device-2"}

        first_smart_control = OctopusSwitch(api, first, coordinator, entry, "account-1")
        second_smart_control = OctopusSwitch(
            api, second, coordinator, entry, "account-1"
        )
        first_boost = BoostChargeSwitch(
            coordinator, api, "device-1", "Tesla Model Y", "account-1"
        )
        second_boost = BoostChargeSwitch(
            coordinator, api, "device-2", "Tesla Model Y", "account-1"
        )

        assert first_smart_control.unique_id != second_smart_control.unique_id
        assert first_boost.unique_id != second_boost.unique_id
        assert "device-1" in first_smart_control.unique_id
        assert "device-2" in second_smart_control.unique_id

    def test_entity_id_migration_keeps_both_ids_after_duplicate_upgrade(
        self,
    ) -> None:
        class FakeRegistry:
            class FakeEntity(dict):
                name = icon = area_id = disabled_by = hidden_by = None
                aliases = ()
                labels = categories = options = None
                device_class = unit_of_measurement = None
                compat_aliases = compat_name = None

                @property
                def config_entry_id(self):
                    return self["config_entry_id"]

                @property
                def entity_id(self):
                    return self["entity_id"]

            def __init__(self) -> None:
                self.entities = {
                    "sensor.octopus_energy_germany_account_car_status": self.FakeEntity(
                        {
                            "entity_id": "sensor.octopus_energy_germany_account_car_status",
                            "unique_id": "octopus_account_car_status",
                            "config_entry_id": "entry-1",
                        }
                    ),
                    "sensor.octopus_energy_germany_account_car_status_2": self.FakeEntity(
                        {
                            "entity_id": "sensor.octopus_energy_germany_account_car_status_2",
                            "unique_id": "octopus_account_device-1_status",
                            "config_entry_id": "entry-1",
                        }
                    ),
                }

            def async_get_entity_id(
                self, domain: str, platform: str, unique_id: str
            ) -> str | None:
                del platform
                return next(
                    (
                        entity_id
                        for entity_id, entity in self.entities.items()
                        if entity_id.startswith(f"{domain}.")
                        and entity["unique_id"] == unique_id
                    ),
                    None,
                )

            def async_get(self, entity_id: str) -> dict | None:
                return self.entities.get(entity_id)

            def async_remove(self, entity_id: str) -> None:
                del self.entities[entity_id]

            def async_update_entity(
                self, entity_id: str, *, new_entity_id=None, new_unique_id=None
            ) -> None:
                entity = self.entities.pop(entity_id)
                if new_entity_id:
                    entity["entity_id"] = new_entity_id
                    entity_id = new_entity_id
                if new_unique_id:
                    entity["unique_id"] = new_unique_id
                self.entities[entity_id] = entity

        registry = FakeRegistry()
        hass = Mock()
        entry = Mock(entry_id="entry-1")
        account_data = {
            "devices": [
                {"id": "device-1", "name": "Car"},
            ]
        }

        with patch(
            "custom_components.octopus_germany.entity_migration.er.async_get",
            return_value=registry,
        ):
            _migrate_legacy_device_entity_ids(
                hass,
                entry,
                {"account": account_data},
                ["account"],
            )

        assert set(registry.entities) == {
            "sensor.octopus_energy_germany_account_car_status",
            "sensor.octopus_energy_germany_account_car_status_2",
        }
        assert (
            registry.entities["sensor.octopus_energy_germany_account_car_status"][
                "unique_id"
            ]
            == "octopus_account_car_status"
        )

    def test_format_uk_rates_preserves_card_compatibility_shape(self) -> None:
        rates = format_uk_rates(
            {
                "unitRateForecast": [
                    {
                        "validFrom": "2026-01-01T01:00:00+00:00",
                        "validTo": "2026-01-01T02:00:00+00:00",
                        "unitRateInformation": {"latestGrossUnitRateCentsPerKwh": "20"},
                    }
                ]
            }
        )

        assert rates == [
            {
                "start": "2026-01-01T01:00:00+00:00",
                "end": "2026-01-01T02:00:00+00:00",
                "value_inc_vat": 0.2,
            }
        ]

    def test_options_schema_applies_defaults_and_coerces_intervals(self) -> None:
        schema = build_options_schema("user@example.test", 30, 3)
        validated = schema(
            {
                CONF_EMAIL: "user@example.test",
                CONF_PASSWORD: "secret",
                CONF_UPDATE_INTERVAL: "15",
                CONF_INTELLIGENT_UPDATE_INTERVAL: "5",
            }
        )

        assert validated[CONF_UPDATE_INTERVAL] == 15
        assert validated[CONF_INTELLIGENT_UPDATE_INTERVAL] == 5
        assert (
            validated[CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS]
            == DEFAULT_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS
        )

    def test_options_schema_validates_export_download_token_lifetime(self) -> None:
        schema = build_options_schema("user@example.test", 30, 3)
        values = {
            CONF_EMAIL: "user@example.test",
            CONF_PASSWORD: "secret",
        }
        for hours in (1, 6, 24, 168):
            with self.subTest(hours=hours):
                assert (
                    schema(
                        {**values, CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS: str(hours)}
                    )[CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS]
                    == hours
                )
        for invalid_hours in (0, 169, "invalid"):
            with self.subTest(invalid_hours=invalid_hours):
                with self.assertRaises(vol.Invalid):
                    schema(
                        {
                            **values,
                            CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS: invalid_hours,
                        }
                    )
        custom_schema = build_options_schema("user@example.test", 30, 3, 6)
        assert custom_schema(values)[CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS] == 6

    def test_options_schema_rejects_intervals_outside_bounds(self) -> None:
        schema = build_options_schema("user@example.test", 30, 3)

        with self.assertRaises(vol.Invalid):
            schema(
                {
                    CONF_EMAIL: "user@example.test",
                    CONF_PASSWORD: "secret",
                    CONF_UPDATE_INTERVAL: 0,
                    CONF_INTELLIGENT_UPDATE_INTERVAL: 3,
                }
            )

    def test_legacy_options_use_current_polling_defaults(self) -> None:
        schema = build_options_schema(
            "user@example.test",
            UPDATE_INTERVAL,
            INTELLIGENT_UPDATE_INTERVAL,
        )
        validated = schema(
            {
                CONF_EMAIL: "user@example.test",
                CONF_PASSWORD: "secret",
            }
        )

        assert validated[CONF_UPDATE_INTERVAL] == 30
        assert validated[CONF_INTELLIGENT_UPDATE_INTERVAL] == 3

    def test_refresh_service_updates_only_intelligent_coordinators(self) -> None:
        intelligent = Mock()
        intelligent.async_request_refresh = AsyncMock()
        hass = Mock()
        hass.config_entries.async_loaded_entries.return_value = [
            Mock(runtime_data=Mock(intelligent_coordinator=intelligent)),
            Mock(runtime_data=Mock(intelligent_coordinator=None)),
        ]

        asyncio.run(async_handle_refresh_intelligent_data(hass, Mock()))

        intelligent.async_request_refresh.assert_awaited_once_with()

    def test_refresh_helper_can_target_an_account(self) -> None:
        intelligent = Mock()
        intelligent.async_request_refresh = AsyncMock()
        hass = Mock()
        hass.config_entries.async_loaded_entries.return_value = [
            Mock(
                runtime_data=Mock(
                    account_numbers=["account-1"], intelligent_coordinator=intelligent
                )
            ),
            Mock(
                runtime_data=Mock(
                    account_numbers=["account-2"], intelligent_coordinator=Mock()
                )
            ),
        ]

        refreshed = asyncio.run(async_request_intelligent_refresh(hass, "account-1"))

        assert refreshed == 1
        intelligent.async_request_refresh.assert_awaited_once_with()

    def test_fetch_account_data_keeps_successful_accounts_when_one_fails(self) -> None:
        api = Mock()
        api.fetch_tariff_capabilities = AsyncMock(
            side_effect=[
                TariffCapabilities(has_dynamic_prices=True),
                RuntimeError("temporary failure"),
            ]
        )
        api.fetch_data_for_account = AsyncMock(return_value={"account": {}})

        async def process_api_data(data, account_number, api_client):
            return {account_number: {"account_number": account_number}}

        capabilities_by_account = {}
        result = asyncio.run(
            _async_fetch_account_data(
                api,
                ["account-1", "account-2"],
                process_api_data,
                capabilities_by_account,
            )
        )

        assert "account-1" in result
        assert "account-2" not in result
        assert "account-1" in capabilities_by_account

    def test_fetch_account_data_adds_optional_variable_grid_fees(self) -> None:
        api = Mock()
        api.fetch_tariff_capabilities = AsyncMock(return_value=TariffCapabilities())
        api.fetch_data_for_account = AsyncMock(return_value={"account": {}})
        api.fetch_variable_grid_fees = AsyncMock(
            return_value={
                "module": "MODULE_1",
                "gridFees": [
                    {
                        "gridFeeKwhRateType": "STANDARD",
                        "rateTypeIntervalStart": "06:00:00",
                        "rateTypeIntervalEnd": "23:00:00",
                        "validFrom": "2026-01-01T00:00:00+01:00",
                        "validTo": None,
                        "gridOperatorCode": "operator-1",
                        "gridFeeInCentsPerKwh": "5.480000",
                    }
                ],
            }
        )

        async def process_api_data(data, account_number, api_client):
            return {
                account_number: {
                    "account_number": account_number,
                    "grid_operator_code": "operator-1",
                    "grid_operator_name": "Grid Operator",
                }
            }

        result = asyncio.run(
            _async_fetch_account_data(
                api,
                ["account-1"],
                process_api_data,
                {},
            )
        )

        grid_fees = result["account-1"]["variable_grid_fees"]
        self.assertEqual(grid_fees["module"], "MODULE_1")
        self.assertEqual(grid_fees["rates"][0]["rate_eur_per_kwh"], 0.0548)
        api.fetch_variable_grid_fees.assert_awaited_once()

    def test_intelligent_product_enables_dispatches(self) -> None:
        account_data = {
            "allProperties": [
                {
                    "electricityMalos": [
                        {
                            "agreements": [
                                {
                                    "product": {
                                        "code": "INTELLIGENT-DE",
                                        "fullName": "Intelligent Octopus",
                                    }
                                }
                            ]
                        }
                    ]
                }
            ]
        }

        capabilities = detect_tariff_capabilities(account_data)

        assert capabilities.has_intelligent_dispatches

    def test_devices_enable_intelligent_capability(self) -> None:
        capabilities = detect_tariff_capabilities({"devices": [{"id": "vehicle-1"}]})

        assert capabilities.has_intelligent_dispatches

    def test_15min_server_error_enters_backoff(self) -> None:
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(side_effect=RuntimeError("502 HTML"))
        api._get_graphql_client = Mock(return_value=client)

        with self.assertRaises(SmartMeterFetchError):
            asyncio.run(
                api.fetch_electricity_15min_readings(
                    "account-1", "property-1", "2026-09-04"
                )
            )
        assert ("daily", "account-1", "property-1") in api._15min_scope_retry_until

        with self.assertRaises(SmartMeterFetchError):
            asyncio.run(
                api.fetch_electricity_15min_readings(
                    "account-1", "property-1", "2026-09-04"
                )
            )
        client.execute_async.assert_awaited_once()

    def test_15min_rate_limit_is_not_reported_as_no_data(self) -> None:
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        api._get_graphql_client = Mock(
            return_value=Mock(
                execute_async=AsyncMock(
                    return_value={
                        "errors": [
                            {
                                "message": "Too many requests.",
                                "extensions": {"errorCode": "KT-CT-1199"},
                            }
                        ]
                    }
                )
            )
        )

        with self.assertRaisesRegex(SmartMeterFetchError, "rate limit"):
            asyncio.run(
                api.fetch_electricity_15min_readings(
                    "account-1", "property-1", "2026-09-04"
                )
            )

        assert api._15min_retry_until is not None

    def test_fetch_all_data_reports_transport_errors_without_tracebacks(self) -> None:
        """Treat transient transport failures as failed polls without tracebacks."""
        for error in (ClientConnectionError("DNS lookup timed out"), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                api = object.__new__(OctopusGermany)
                api.ensure_token = AsyncMock(return_value=True)
                api.fetch_tariff_capabilities = AsyncMock(
                    return_value=TariffCapabilities()
                )
                api._get_graphql_client = Mock(
                    return_value=Mock(execute_async=AsyncMock(side_effect=error))
                )
                with self.assertLogs(
                    "custom_components.octopus_germany.api.accounts", level="WARNING"
                ) as logs:
                    result = asyncio.run(api.fetch_all_data("account-test"))
                assert result is None
                assert all(record.exc_info is None for record in logs.records)

    def test_measurement_range_backoff_starts_when_request_fails(self) -> None:
        """Start the full cooldown after even a slow request has failed."""
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock(execute_async=AsyncMock(side_effect=TimeoutError()))
        api._get_graphql_client = Mock(return_value=client)
        started = datetime(2026, 11, 7, 6, tzinfo=UTC)
        failed = started + timedelta(minutes=10)
        with patch(
            "custom_components.octopus_germany.api.meters.datetime", wraps=datetime
        ) as clock:
            clock.now.side_effect = [started, failed]
            with self.assertRaises(SmartMeterFetchError):
                asyncio.run(
                    api.fetch_electricity_measurements_range(
                        "property-test",
                        "malo-test",
                        started.isoformat(),
                        failed.isoformat(),
                        "Europe/Berlin",
                        "15min",
                    )
                )
        assert api._15min_scope_retry_until[
            ("range", "property-test", "malo-test")
        ] == (failed + timedelta(hours=3))

    def test_measurement_range_paginates_and_preserves_metadata(self) -> None:
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(
            side_effect=[
                {
                    "data": {
                        "property": {
                            "measurements": {
                                "edges": [
                                    {
                                        "node": {
                                            "__typename": "IntervalMeasurementType",
                                            "source": "meter",
                                            "value": "0E-18",
                                            "unit": "kwh",
                                            "startAt": "2026-09-19T00:00:00+02:00",
                                            "endAt": "2026-09-19T00:15:00+02:00",
                                            "durationInSeconds": 900,
                                            "metaData": {
                                                "utilityFilters": {
                                                    "marketSupplyPointId": "malo-1",
                                                    "deviceId": "meter-1",
                                                    "registerId": "register-1",
                                                    "readingDirection": "CONSUMPTION",
                                                    "readingFrequencyType": (
                                                        "RAW_INTERVAL"
                                                    ),
                                                    "readingQuality": "ACTUAL",
                                                }
                                            },
                                        }
                                    }
                                ],
                                "pageInfo": {
                                    "hasNextPage": True,
                                    "endCursor": "cursor-1",
                                },
                            }
                        }
                    }
                },
                {
                    "data": {
                        "property": {
                            "measurements": {
                                "edges": [],
                                "pageInfo": {
                                    "hasNextPage": False,
                                    "endCursor": "cursor-1",
                                },
                            }
                        }
                    }
                },
            ]
        )
        api._get_graphql_client = Mock(return_value=client)

        with patch(
            "custom_components.octopus_germany.api.meters.asyncio.sleep",
            new_callable=AsyncMock,
        ) as page_delay:
            readings = asyncio.run(
                api.fetch_electricity_measurements_range(
                    "property-1",
                    "malo-1",
                    "2026-09-18T22:00:00+00:00",
                    "2026-09-19T22:00:00+00:00",
                    "Europe/Berlin",
                    "15min",
                )
            )

        assert len(readings) == 1
        assert readings[0]["value"] == "0E-18"
        assert readings[0]["device_id"] == "meter-1"
        assert readings[0]["reading_quality"] == "ACTUAL"
        assert client.execute_async.await_count == 2
        assert client.execute_async.await_args_list[1].kwargs["variables"]["after"] == (
            "cursor-1"
        )
        page_delay.assert_awaited_once_with(2.0)

    def test_measurement_range_reports_rate_limit(self) -> None:
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        api._get_graphql_client = Mock(
            return_value=Mock(
                execute_async=AsyncMock(
                    return_value={
                        "errors": [
                            {
                                "message": "Too many requests.",
                                "extensions": {"errorCode": "KT-CT-1199"},
                            }
                        ]
                    }
                )
            )
        )

        with patch(
            "custom_components.octopus_germany.api.meters.asyncio.sleep",
            new_callable=AsyncMock,
        ) as retry_delay:
            with self.assertRaisesRegex(SmartMeterFetchError, "rate limit") as err:
                asyncio.run(
                    api.fetch_electricity_measurements_range(
                        "property-1",
                        "malo-1",
                        "2026-09-18T22:00:00+00:00",
                        "2026-09-19T22:00:00+00:00",
                        "Europe/Berlin",
                        "15min",
                    )
                )
        assert "KT-CT-1199" in str(err.exception)
        assert "Too many requests." in str(err.exception)
        assert api._15min_retry_until is not None
        assert [call.args[0] for call in retry_delay.await_args_list] == [5, 15, 30]
        with self.assertRaisesRegex(SmartMeterFetchError, "backoff"):
            asyncio.run(
                api.fetch_electricity_measurements_range(
                    "other-property", "other-malo", "start", "end", "UTC", "15min"
                )
            )
        with self.assertRaisesRegex(SmartMeterFetchError, "backoff"):
            asyncio.run(
                api.fetch_electricity_15min_readings(
                    "other-account", "other-property", "2026-09-04"
                )
            )
        assert api._get_graphql_client.return_value.execute_async.await_count == 4

    def test_measurement_failure_is_scoped_to_its_supply(self) -> None:
        """One failing supply must not delay another supply on the property."""
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock(
            execute_async=AsyncMock(
                side_effect=[
                    {
                        "errors": [
                            {
                                "message": "Internal error",
                                "extensions": {"errorCode": "KT-CT-7899"},
                            }
                        ]
                    },
                    {"data": {"property": {"measurements": {"edges": []}}}},
                ]
            )
        )
        api._get_graphql_client = Mock(return_value=client)
        args = ("start", "end", "UTC", "15min")

        with self.assertRaisesRegex(SmartMeterFetchError, "KT-CT-7899"):
            asyncio.run(
                api.fetch_electricity_measurements_range("property", "old", *args)
            )
        assert (
            asyncio.run(
                api.fetch_electricity_measurements_range("property", "current", *args)
            )
            == []
        )
        with self.assertRaisesRegex(SmartMeterFetchError, "backoff"):
            asyncio.run(
                api.fetch_electricity_measurements_range("property", "old", *args)
            )
        assert client.execute_async.await_count == 2
        api._15min_scope_retry_until[("range", "property", "old")] = datetime.now(
            UTC
        ) - timedelta(seconds=1)
        client.execute_async.side_effect = [
            {"data": {"property": {"measurements": {"edges": []}}}}
        ]
        assert (
            asyncio.run(
                api.fetch_electricity_measurements_range("property", "old", *args)
            )
            == []
        )
        assert ("range", "property", "old") not in api._15min_scope_retry_until

    def test_inflight_success_does_not_clear_another_rate_limit(self) -> None:
        """A concurrent successful request must not clear global rate limiting."""

        async def run() -> None:
            api = object.__new__(OctopusGermany)
            api._15min_retry_until = None
            api._15min_scope_retry_until = {}
            api.ensure_token = AsyncMock(return_value=True)
            started = asyncio.Event()
            release = asyncio.Event()

            async def execute(
                *, query: str, variables: dict[str, object]
            ) -> dict[str, object]:
                del variables
                if "query getAccountMeasurements" in query:
                    started.set()
                    await release.wait()
                    return {"data": {"property": {"measurements": {"edges": []}}}}
                return {
                    "errors": [
                        {
                            "message": "Too many requests.",
                            "extensions": {"errorCode": "KT-CT-1199"},
                        }
                    ]
                }

            api._get_graphql_client = Mock(
                return_value=Mock(execute_async=AsyncMock(side_effect=execute))
            )
            task = asyncio.create_task(
                api.fetch_electricity_measurements_range(
                    "property", "malo", "start", "end", "UTC", "15min"
                )
            )
            await started.wait()
            with self.assertRaisesRegex(SmartMeterFetchError, "rate limit"):
                await api.fetch_electricity_15min_readings(
                    "account", "other-property", "2026-09-04"
                )
            retry_until = api._15min_retry_until
            release.set()
            assert await task == []
            assert api._15min_retry_until == retry_until
            with self.assertRaisesRegex(SmartMeterFetchError, "backoff"):
                await api.fetch_electricity_measurements_range(
                    "other-property", "other-malo", "start", "end", "UTC", "15min"
                )

        asyncio.run(run())

    def test_measurement_range_retries_rate_limit(self) -> None:
        api = object.__new__(OctopusGermany)
        api._15min_retry_until = None
        api._15min_scope_retry_until = {}
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(
            side_effect=[
                {
                    "errors": [
                        {
                            "message": "Too many requests.",
                            "extensions": {"errorCode": "KT-CT-1199"},
                        }
                    ]
                },
                {
                    "data": {
                        "property": {
                            "measurements": {
                                "edges": [],
                                "pageInfo": {
                                    "hasNextPage": False,
                                    "endCursor": None,
                                },
                            }
                        }
                    }
                },
            ]
        )
        api._get_graphql_client = Mock(return_value=client)

        with patch(
            "custom_components.octopus_germany.api.meters.asyncio.sleep",
            new_callable=AsyncMock,
        ) as retry_delay:
            readings = asyncio.run(
                api.fetch_electricity_measurements_range(
                    "property-1",
                    "malo-1",
                    "2026-09-01T00:00:00+00:00",
                    "2026-10-01T00:00:00+00:00",
                    "Europe/Berlin",
                    "15min",
                )
            )

        assert readings == []
        assert client.execute_async.await_count == 2
        retry_delay.assert_awaited_once_with(5)
        assert api._15min_retry_until is None

    def test_measurement_range_uses_local_midnights_across_dst(self) -> None:
        assert _measurement_range_bounds(
            date(2026, 10, 25), date(2026, 10, 25), "Europe/Berlin"
        ) == ("2026-10-24T22:00:00+00:00", "2026-10-25T23:00:00+00:00")

    def test_measurements_are_grouped_by_local_start_date(self) -> None:
        grouped = _group_readings_by_local_date(
            [
                {
                    "start_time": "2026-09-18T22:00:00+00:00",
                    "value": "0E-18",
                }
            ],
            "Europe/Berlin",
        )

        assert list(grouped) == ["2026-09-19"]

    def test_measurement_metadata_reports_missing_optional_ids(self) -> None:
        summary = _summarize_measurement_metadata(
            [
                {
                    "source": "meter",
                    "reading_quality": "ACTUAL",
                    "reading_frequency": "RAW_INTERVAL",
                    "device_id": "meter-1",
                    "register_id": None,
                },
                {
                    "source": "estimated",
                    "reading_quality": "ESTIMATED",
                    "reading_frequency": "RAW_INTERVAL",
                    "device_id": None,
                    "register_id": None,
                },
            ]
        )

        assert summary["measurement_count"] == 2
        assert summary["sources"] == ["estimated", "meter"]
        assert summary["reading_qualities"] == ["ACTUAL", "ESTIMATED"]
        assert summary["device_ids"] == ["meter-1"]
        assert summary["missing_device_id_count"] == 1
        assert summary["missing_register_id_count"] == 2

    def test_variable_grid_fees_use_oe_backend_and_daily_cache(self) -> None:
        api = object.__new__(OctopusGermany)
        api._variable_grid_fees_cache = {}
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock(
            execute_async=AsyncMock(
                return_value={
                    "data": {
                        "variableGridFees": {
                            "module": "MODULE_1",
                            "gridFees": [
                                {
                                    "gridFeeKwhRateType": "OFFPEAK",
                                    "gridFeeInCentsPerKwh": "1.64",
                                }
                            ],
                        }
                    }
                }
            )
        )
        api._get_oe_backend_graphql_client = Mock(return_value=client)

        first = asyncio.run(
            api.fetch_variable_grid_fees("account-1", "operator-1", date(2026, 9, 20))
        )
        second = asyncio.run(
            api.fetch_variable_grid_fees("account-1", "operator-1", date(2026, 9, 20))
        )

        assert first == second
        client.execute_async.assert_awaited_once()
        variables = client.execute_async.await_args.kwargs["variables"]
        assert variables == {
            "accountNumber": "account-1",
            "gridOperatorCode": "operator-1",
            "date": "2026-09-20",
        }

    def test_optional_api_queries_only_handle_expected_request_errors(self) -> None:
        """Keep transport failures optional without hiding programming errors."""
        api = object.__new__(OctopusGermany)
        api._variable_grid_fees_cache = {}
        api.ensure_token = AsyncMock(return_value=True)
        api.fetch_tariff_capabilities = AsyncMock(
            return_value=TariffCapabilities(has_intelligent_dispatches=True)
        )
        client = Mock(execute_async=AsyncMock())
        api._get_graphql_client = Mock(return_value=client)
        api._get_oe_backend_graphql_client = Mock(return_value=client)
        calls = (
            lambda: api.fetch_agreement_standing_charges("account-1"),
            lambda: api.fetch_intelligent_data("account-1"),
            lambda: api.fetch_variable_grid_fees(
                "account-1", "operator-1", date(2026, 9, 20)
            ),
        )

        for call in calls:
            for error in (
                ClientConnectionError(),
                TimeoutError(),
                json.JSONDecodeError("invalid", "", 0),
                UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid"),
            ):
                with self.subTest(call=call, error=type(error).__name__):
                    client.execute_async.side_effect = error
                    assert asyncio.run(call()) is None
            with self.subTest(call=call, error="unexpected"):
                client.execute_async.side_effect = RuntimeError("unexpected failure")
                with self.assertRaisesRegex(RuntimeError, "unexpected failure"):
                    asyncio.run(call())

    def test_variable_grid_fees_normalize_and_select_local_rate(self) -> None:
        grid_fees = normalize_variable_grid_fees(
            {
                "module": "MODULE_1",
                "gridFees": [
                    {
                        "gridFeeKwhRateType": "PEAK",
                        "rateTypeIntervalStart": "17:00:00",
                        "rateTypeIntervalEnd": "22:00:00",
                        "validFrom": "2026-01-01T00:00:00+01:00",
                        "validTo": None,
                        "gridOperatorCode": "operator-1",
                        "gridFeeInCentsPerKwh": "10.520000",
                    },
                    {
                        "gridFeeKwhRateType": "OFFPEAK",
                        "rateTypeIntervalStart": "23:00:00",
                        "rateTypeIntervalEnd": "00:00:00",
                        "validFrom": "2026-01-01T00:00:00+01:00",
                        "validTo": None,
                        "gridOperatorCode": "operator-1",
                        "gridFeeInCentsPerKwh": "1.640000",
                    },
                ],
            },
            "Grid Operator",
        )

        assert grid_fees["module"] == "MODULE_1"
        assert grid_fees["grid_operator_code"] == "operator-1"
        assert grid_fees["grid_operator_name"] == "Grid Operator"
        assert grid_fees["rates"][0]["rate_eur_per_kwh"] == 0.1052
        assert (
            get_active_grid_fee(
                grid_fees, datetime.fromisoformat("2026-09-20T18:00:00+02:00")
            )["rate_type"]
            == "PEAK"
        )
        assert (
            get_active_grid_fee(
                grid_fees, datetime.fromisoformat("2026-09-20T23:30:00+02:00")
            )["rate_type"]
            == "OFFPEAK"
        )
        assert get_next_grid_fee_change(
            grid_fees, datetime.fromisoformat("2026-09-20T23:30:00+02:00")
        ) == datetime.fromisoformat("2026-09-21T00:00:00+02:00")

    def test_grid_fee_sensors_follow_coordinator_availability(self) -> None:
        """Do not show stale grid fees as available after a failed poll."""
        coordinator = Mock(
            last_update_success=True,
            data={
                "account-1": {
                    "variable_grid_fees": {
                        "module": "MODULE_1",
                        "rates": [
                            {
                                "start_time": "00:00:00",
                                "end_time": "00:00:00",
                                "rate_eur_per_kwh": 0.05,
                            }
                        ],
                    }
                }
            },
        )
        sensors = (
            OctopusSection14aModuleSensor("account-1", coordinator),
            OctopusVariableGridFeeSensor("account-1", coordinator),
        )
        assert all(sensor.available for sensor in sensors)
        coordinator.last_update_success = False
        assert all(not sensor.available for sensor in sensors)
        coordinator.last_update_success = True
        assert all(sensor.available for sensor in sensors)
        coordinator.data = {}
        assert all(not sensor.available for sensor in sensors)

    def test_section_14a_sensors_expose_reported_module_and_active_fee(self) -> None:
        coordinator = Mock()
        coordinator.last_update_success = True
        coordinator.data = {
            "account-1": {
                "variable_grid_fees": {
                    "module": "MODULE_1",
                    "grid_operator_name": "Grid Operator",
                    "rates": [
                        {
                            "rate_type": "STANDARD",
                            "start_time": "06:00:00",
                            "end_time": "11:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": None,
                            "grid_operator_code": "operator-1",
                            "rate_cents_per_kwh": "5.480000",
                            "rate_eur_per_kwh": 0.0548,
                        },
                        {
                            "rate_type": "STANDARD",
                            "start_time": "15:00:00",
                            "end_time": "17:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": None,
                            "grid_operator_code": "operator-1",
                            "rate_cents_per_kwh": "5.480000",
                            "rate_eur_per_kwh": 0.0548,
                        },
                        {
                            "rate_type": "STANDARD",
                            "start_time": "22:00:00",
                            "end_time": "23:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": None,
                            "grid_operator_code": "operator-1",
                            "rate_cents_per_kwh": "5.480000",
                            "rate_eur_per_kwh": 0.0548,
                        },
                        {
                            "rate_type": "PEAK",
                            "start_time": "17:00:00",
                            "end_time": "22:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": None,
                            "grid_operator_code": "operator-1",
                            "rate_cents_per_kwh": "10.520000",
                            "rate_eur_per_kwh": 0.1052,
                        },
                    ],
                }
            }
        }
        module_sensor = OctopusSection14aModuleSensor("account-1", coordinator)
        fee_sensor = OctopusVariableGridFeeSensor("account-1", coordinator)

        with patch(
            "custom_components.octopus_germany.tariff.local_now",
            return_value=datetime.fromisoformat("2026-09-20T18:00:00+02:00"),
        ):
            assert module_sensor.native_value == "MODULE_1"
            assert module_sensor.extra_state_attributes["rate_count"] == 4
            assert fee_sensor.native_value == 0.1052
            assert fee_sensor.extra_state_attributes["rate_type"] == "PEAK"
            assert (
                fee_sensor.extra_state_attributes["rates"]
                == coordinator.data["account-1"]["variable_grid_fees"]["rates"]
            )
            module_3_ht = fee_sensor.extra_state_attributes["module_3_rates"]["HT"]
            assert module_3_ht["periods"] == [
                {
                    "rate_eur_per_kwh_net": 0.1052,
                    "rate_cents_per_kwh_net": "10.520000",
                    "valid_from": "2026-01-01T00:00:00+01:00",
                    "valid_to": None,
                    "intervals": [{"start_time": "17:00:00", "end_time": "22:00:00"}],
                }
            ]
            module_3_st = fee_sensor.extra_state_attributes["module_3_rates"]["ST"]
            assert module_3_st["periods"] == [
                {
                    "rate_eur_per_kwh_net": 0.0548,
                    "rate_cents_per_kwh_net": "5.480000",
                    "valid_from": "2026-01-01T00:00:00+01:00",
                    "valid_to": None,
                    "intervals": [
                        {"start_time": "06:00:00", "end_time": "11:00:00"},
                        {"start_time": "15:00:00", "end_time": "17:00:00"},
                        {"start_time": "22:00:00", "end_time": "23:00:00"},
                    ],
                }
            ]

    def test_combined_electricity_price_uses_module3_delta_and_vat(self) -> None:
        coordinator = Mock(
            last_update_success=True,
            data={
                "account-1": {
                    "products": [
                        {
                            "code": "OCTOPUS_GO",
                            "name": "Octopus Go",
                            "type": "TimeOfUse",
                            "isTimeOfUse": True,
                            "validFrom": "2026-01-01T00:00:00+01:00",
                            "validTo": "2027-01-01T00:00:00+01:00",
                            "grossRate": "0",
                            "timeslots": [
                                {
                                    "name": "GO",
                                    "rate": "19.4327",
                                    "activation_rules": [
                                        {
                                            "from_time": "00:00:00",
                                            "to_time": "05:00:00",
                                        }
                                    ],
                                },
                                {
                                    "name": "STANDARD",
                                    "rate": "29.4406",
                                    "activation_rules": [
                                        {
                                            "from_time": "05:00:00",
                                            "to_time": "00:00:00",
                                        }
                                    ],
                                },
                            ],
                            "prices": [
                                {
                                    "name": "GO",
                                    "vat_percent": "19",
                                    "activation_rules": [
                                        {
                                            "from_time": "00:00:00",
                                            "to_time": "05:00:00",
                                        }
                                    ],
                                },
                                {
                                    "name": "STANDARD",
                                    "vat_percent": "19",
                                    "activation_rules": [
                                        {
                                            "from_time": "05:00:00",
                                            "to_time": "00:00:00",
                                        }
                                    ],
                                },
                            ],
                        }
                    ],
                    "variable_grid_fees": {
                        "module": "MODULE_1",
                        "rates": [
                            {
                                "rate_type": "OFFPEAK",
                                "start_time": "00:00:00",
                                "end_time": "06:00:00",
                                "valid_from": "2026-01-01T00:00:00+01:00",
                                "valid_to": None,
                                "rate_eur_per_kwh": 0.0164,
                            },
                            {
                                "rate_type": "OFFPEAK",
                                "start_time": "11:00:00",
                                "end_time": "15:00:00",
                                "valid_from": "2026-01-01T00:00:00+01:00",
                                "valid_to": None,
                                "rate_eur_per_kwh": 0.0164,
                            },
                            {
                                "rate_type": "STANDARD",
                                "start_time": "06:00:00",
                                "end_time": "11:00:00",
                                "valid_from": "2026-01-01T00:00:00+01:00",
                                "valid_to": None,
                                "rate_eur_per_kwh": 0.0548,
                            },
                            {
                                "rate_type": "PEAK",
                                "start_time": "17:00:00",
                                "end_time": "22:00:00",
                                "valid_from": "2026-01-01T00:00:00+01:00",
                                "valid_to": None,
                                "rate_eur_per_kwh": 0.1052,
                            },
                        ],
                    },
                }
            },
        )
        sensor = OctopusCombinedElectricityPriceSensor("account-1", coordinator)

        assert sensor.suggested_display_precision == 8
        with patch(
            "custom_components.octopus_germany.electricity.sensors.local_now",
            return_value=datetime.fromisoformat("2026-09-20T18:00:00+02:00"),
        ):
            assert round(sensor.native_value, 6) == 0.354382
            attributes = sensor.extra_state_attributes
            assert attributes["rate_type"] == "PEAK"
            assert attributes["vat_percent"] == 19
            assert attributes["combined_price_eur_per_kwh"] == 0.354382
            assert attributes["combined_price_eur_per_kwh_display"] == "0.35438200"
            assert attributes["base_price_gross_eur_per_kwh_display"] == "0.29440600"
            assert (
                attributes["standard_grid_fee_net_eur_per_kwh_display"] == "0.05480000"
            )
            assert attributes["active_grid_fee_net_eur_per_kwh_display"] == "0.10520000"
            assert (
                attributes["grid_fee_adjustment_gross_eur_per_kwh_display"]
                == "0.05997600"
            )
            combinations = attributes["price_combinations"]
            assert attributes["price_date"] == "2026-09-20"
            assert [item["label"] for item in combinations] == [
                "GO + NT",
                "STANDARD + NT",
                "STANDARD + ST",
                "STANDARD + HT",
            ]
            assert combinations[0]["combined_price_gross_eur_per_kwh_display"] == (
                "0.14863100"
            )
            assert combinations[0]["intervals"] == [
                {
                    "start": "2026-09-20T00:00:00+02:00",
                    "end": "2026-09-20T05:00:00+02:00",
                },
            ]

        with patch(
            "custom_components.octopus_germany.electricity.sensors.local_now",
            return_value=datetime.fromisoformat("2026-09-20T12:00:00+02:00"),
        ):
            assert round(sensor.native_value, 6) == 0.24871
            assert sensor.extra_state_attributes["rate_type"] == "OFFPEAK"

    def test_combined_electricity_price_requires_reported_vat_and_standard_rate(
        self,
    ) -> None:
        coordinator = Mock(
            last_update_success=True,
            data={
                "account-1": {
                    "products": [
                        {
                            "type": "Simple",
                            "validFrom": "2026-01-01T00:00:00+01:00",
                            "grossRate": "30",
                        }
                    ],
                    "variable_grid_fees": {
                        "rates": [
                            {
                                "rate_type": "PEAK",
                                "start_time": "17:00:00",
                                "end_time": "22:00:00",
                                "valid_from": "2026-01-01T00:00:00+01:00",
                                "rate_eur_per_kwh": 0.1052,
                            }
                        ]
                    },
                }
            },
        )
        sensor = OctopusCombinedElectricityPriceSensor("account-1", coordinator)

        with patch(
            "custom_components.octopus_germany.electricity.sensors.local_now",
            return_value=datetime.fromisoformat("2026-09-20T18:00:00+02:00"),
        ):
            assert sensor.native_value is None
            assert sensor.available is False

    def test_all_day_grid_fee_logs_debug_context_without_repeated_warnings(
        self,
    ) -> None:
        value = {
            "module": "MODULE_1",
            "gridFees": [
                {
                    "gridFeeKwhRateType": "STANDARD",
                    "rateTypeIntervalStart": "00:00:00",
                    "rateTypeIntervalEnd": "00:00:00",
                    "gridOperatorCode": "operator-1",
                    "gridFeeInCentsPerKwh": "6.530000",
                    "validFrom": "2026-01-01T00:00:00+01:00",
                    "validTo": None,
                }
            ],
        }
        logger_name = "custom_components.octopus_germany.tariff"
        with self.assertNoLogs(logger_name, level="WARNING"):
            for _ in range(3):
                grid_fees = normalize_variable_grid_fees(value, "Grid Operator")

        assert (
            get_active_grid_fee(
                grid_fees, datetime.fromisoformat("2026-10-08T15:00:00+02:00")
            )["rate_eur_per_kwh"]
            == 0.0653
        )

        with self.assertLogs(logger_name, level="DEBUG") as logs:
            normalize_variable_grid_fees(value, "Grid Operator")

        assert len(logs.records) == 1
        assert logs.records[0].levelname == "DEBUG"
        message = logs.records[0].getMessage()
        for expected in (
            "Octopus Energy (OE) API",
            "00:00:00 to 00:00:00",
            "fallback only when no valid specific interval matches",
            "an all-day rate alone does not indicate an error",
            "If time-varying grid fees are expected",
            "the API schedule may be incomplete",
            "grid_operator=Grid Operator",
            "grid_operator_code=operator-1",
            "module=MODULE_1",
            "rate_type=STANDARD",
            "rate_cents_per_kwh=6.530000",
            "valid_from=2026-01-01T00:00:00+01:00",
            "valid_to=None",
        ):
            with self.subTest(expected=expected):
                assert expected in message

    def test_specific_grid_fee_interval_does_not_log_fallback(self) -> None:
        with self.assertNoLogs(
            "custom_components.octopus_germany.tariff", level="DEBUG"
        ):
            normalize_variable_grid_fees(
                {
                    "module": "MODULE_3",
                    "gridFees": [
                        {
                            "gridFeeKwhRateType": "PEAK",
                            "rateTypeIntervalStart": "17:00:00",
                            "rateTypeIntervalEnd": "21:00:00",
                            "gridFeeInCentsPerKwh": "13.460000",
                        }
                    ],
                }
            )

    def test_grid_fee_fallback_does_not_override_specific_interval(self) -> None:
        grid_fees = normalize_variable_grid_fees(
            {
                "module": "MODULE_3",
                "gridFees": [
                    {
                        "gridFeeKwhRateType": "STANDARD",
                        "rateTypeIntervalStart": "00:00:00",
                        "rateTypeIntervalEnd": "00:00:00",
                        "gridOperatorCode": "operator-1",
                        "gridFeeInCentsPerKwh": "8.670000",
                    },
                    {
                        "gridFeeKwhRateType": "PEAK",
                        "rateTypeIntervalStart": "17:00:00",
                        "rateTypeIntervalEnd": "21:00:00",
                        "gridOperatorCode": "operator-1",
                        "gridFeeInCentsPerKwh": "13.460000",
                    },
                ],
            },
            "Grid Operator",
        )

        assert (
            get_active_grid_fee(
                grid_fees, datetime.fromisoformat("2026-09-21T17:25:00+02:00")
            )["rate_type"]
            == "PEAK"
        )

    def test_comprehensive_query_makes_intelligent_fields_conditional(self) -> None:
        assert "$includeIntelligent: Boolean!" in COMPREHENSIVE_QUERY
        assert "isActive" in COMPREHENSIVE_QUERY
        assert "isRevoked" in COMPREHENSIVE_QUERY
        assert "isTerminated" in COMPREHENSIVE_QUERY
        assert "netUnitRateCentsPerKwh" in COMPREHENSIVE_QUERY
        assert "vatRate" in COMPREHENSIVE_QUERY
        assert (
            "completedDispatches(accountNumber: $accountNumber)"
            in INTELLIGENT_DATA_QUERY
        )
        assert "devices(accountNumber: $accountNumber)" in INTELLIGENT_DATA_QUERY

    def test_standing_charges_use_a_separate_lightweight_query(self) -> None:
        assert "netMonthlyStandingCharge" not in COMPREHENSIVE_QUERY
        assert "standingChargeGrossRateInformation" not in COMPREHENSIVE_QUERY
        assert "netMonthlyStandingCharge" in AGREEMENT_STANDING_CHARGES_QUERY
        assert "standingChargeGrossRateInformation" in AGREEMENT_STANDING_CHARGES_QUERY
        assert "validFrom" in AGREEMENT_STANDING_CHARGES_QUERY
        assert "validTo" in AGREEMENT_STANDING_CHARGES_QUERY

    def test_standing_charge_results_merge_only_to_matching_agreements(self) -> None:
        account = {
            "allProperties": [
                {
                    "id": "property-1",
                    "electricityMalos": [
                        {
                            "maloNumber": "malo-1",
                            "agreements": [
                                {
                                    "id": "agreement-1",
                                    "validFrom": "2026-09-01T00:00:00+02:00",
                                    "validTo": "2028-09-01T00:00:00+02:00",
                                    "product": {"code": "SECURE"},
                                },
                                {
                                    "id": "agreement-2",
                                    "validFrom": "2024-12-23T00:00:00+01:00",
                                    "validTo": "2026-09-01T00:00:00+02:00",
                                    "product": {"code": "OLD"},
                                },
                            ],
                        }
                    ],
                }
            ]
        }
        standing_charges = {
            "allProperties": [
                {
                    "id": "property-1",
                    "electricityMalos": [
                        {
                            "maloNumber": "malo-1",
                            "agreements": [
                                {
                                    "id": "agreement-1",
                                    "product": {"code": "SECURE"},
                                    "validFrom": "2026-09-01T00:00:00+02:00",
                                    "validTo": "2028-09-01T00:00:00+02:00",
                                    "netMonthlyStandingCharge": "14.00",
                                    "standingChargeGrossRateInformation": [
                                        {
                                            "date": "2026-09-01",
                                            "grossRate": "16.66",
                                            "rateValidToDate": "2028-09-01",
                                            "vatRate": "19",
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        }

        OctopusGermany._merge_agreement_standing_charges(account, standing_charges)

        agreements = account["allProperties"][0]["electricityMalos"][0]["agreements"]
        assert agreements[0]["netMonthlyStandingCharge"] == "14.00"
        assert agreements[0]["standingChargeGrossRateInformation"][0]["grossRate"] == (
            "16.66"
        )
        assert "netMonthlyStandingCharge" not in agreements[1]

    def test_capability_api_error_disables_intelligent_features(self) -> None:
        api = object.__new__(OctopusGermany)
        api._capabilities_by_account = {}
        api.ensure_token = AsyncMock(return_value=True)
        api._get_graphql_client = Mock(
            return_value=Mock(
                execute_async=AsyncMock(
                    return_value={"errors": [{"message": "temporary failure"}]}
                )
            )
        )

        capabilities = asyncio.run(api.fetch_tariff_capabilities("account-123"))

        assert not capabilities.has_intelligent_dispatches
        assert not capabilities.has_dynamic_prices
        assert not capabilities.has_smart_meter

    def test_data_fetch_uses_cached_capability_to_select_fields(self) -> None:
        api = object.__new__(OctopusGermany)
        api.fetch_tariff_capabilities = AsyncMock(
            return_value=TariffCapabilities(has_intelligent_dispatches=False)
        )
        api.fetch_all_data = AsyncMock(return_value={"account": {}})

        result = asyncio.run(api.fetch_data_for_account("account-123"))

        assert result == {"account": {}}
        api.fetch_all_data.assert_awaited_once_with(
            "account-123",
            include_intelligent=False,
        )

    def test_submit_meter_readings_sends_account_number(self) -> None:
        api = object.__new__(OctopusGermany)
        api.ensure_token = AsyncMock(return_value=True)
        api._get_graphql_client = Mock(
            return_value=Mock(
                execute_async=AsyncMock(
                    return_value={
                        "data": {
                            "createElectricityMeterReadings": {
                                "readingDate": "2026-09-04",
                                "numberOfReadingsCreated": 1,
                            }
                        }
                    }
                )
            )
        )

        result = asyncio.run(
            api.submit_meter_readings(
                "electricity",
                "meter-1",
                "2026-09-04",
                [{"value": 1234, "registerObisCode": "1-0:1.8.0"}],
                "account-1",
            )
        )

        variables = (
            api._get_graphql_client.return_value.execute_async.await_args.kwargs[
                "variables"
            ]
        )
        assert variables["input"]["accountNumber"] == "account-1"
        assert result["success"]

    def test_smart_meter_server_error_enters_backoff(self) -> None:
        api = object.__new__(OctopusGermany)
        api._smart_meter_retry_until = None
        api.ensure_token = AsyncMock(return_value=True)
        client = Mock()
        client.execute_async = AsyncMock(
            return_value={"errors": [{"message": "upstream failure"}]}
        )
        api._get_graphql_client = Mock(return_value=client)

        with self.assertRaises(SmartMeterFetchError):
            asyncio.run(
                api.fetch_electricity_smart_meter_readings(
                    "account-1", "property-1", "2026-09-04"
                )
            )
        with self.assertRaises(SmartMeterFetchError):
            asyncio.run(
                api.fetch_electricity_smart_meter_readings(
                    "account-1", "property-1", "2026-09-04"
                )
            )

        client.execute_async.assert_awaited_once()

    def test_smart_meter_success_clears_previous_backoff(self) -> None:
        api = object.__new__(OctopusGermany)
        api._smart_meter_retry_until = datetime.now(UTC)
        api.ensure_token = AsyncMock(return_value=True)
        api._get_graphql_client = Mock(
            return_value=Mock(
                execute_async=AsyncMock(
                    return_value={
                        "data": {
                            "account": {
                                "property": {
                                    "measurements": {
                                        "edges": [
                                            {
                                                "node": {
                                                    "startAt": "2026-09-04T00:00:00+00:00",
                                                    "endAt": "2026-09-04T01:00:00+00:00",
                                                    "value": "1",
                                                    "unit": "kWh",
                                                }
                                            }
                                        ]
                                    }
                                }
                            }
                        }
                    }
                )
            )
        )

        readings = asyncio.run(
            api.fetch_electricity_smart_meter_readings(
                "account-1", "property-1", "2026-09-04"
            )
        )

        assert len(readings) == 1
        assert api._smart_meter_retry_until is None

    def test_account_discovery_query_requests_account_status(self) -> None:
        assert "status" in ACCOUNT_DISCOVERY_QUERY

    def test_no_fake_product_placeholder_remains(self) -> None:
        from pathlib import Path

        source = Path("custom_components/octopus_germany/__init__.py").read_text()
        assert '"code": "TEST_PRODUCT"' not in source

    def test_intelligent_data_is_skipped_for_standard_tariff(self) -> None:
        api = object.__new__(OctopusGermany)
        api.fetch_tariff_capabilities = AsyncMock(
            return_value=TariffCapabilities(has_intelligent_dispatches=False)
        )

        result = asyncio.run(api.fetch_intelligent_data("account-123"))

        assert result is None

    def test_merge_graphql_responses_adds_intelligent_data(self) -> None:
        base_response = {"data": {"account": {"id": "account-1"}}}
        intelligent_response = {
            "data": {
                "devices": [{"id": "device-1"}],
                "completedDispatches": [],
            }
        }

        merged = merge_graphql_responses(base_response, intelligent_response)

        assert merged["data"]["account"] == {"id": "account-1"}
        assert merged["data"]["devices"] == [{"id": "device-1"}]
        assert "errors" not in merged
        assert "devices" not in base_response["data"]

    def test_merge_graphql_responses_preserves_errors(self) -> None:
        merged = merge_graphql_responses(
            {"data": {}, "errors": [{"message": "base"}]},
            {"data": {}, "errors": [{"message": "intelligent"}]},
        )

        assert [error["message"] for error in merged["errors"]] == [
            "base",
            "intelligent",
        ]

    def test_merge_normalized_account_data_preserves_base_fields(self) -> None:
        merged = merge_normalized_account_data(
            {
                "account_number": "account-1",
                "electricity_balance": 12.5,
                "devices": [],
            },
            {
                "devices": [{"id": "device-1"}],
                "charging_sessions": [{"device_id": "device-1"}],
                "completed_dispatches": [],
            },
        )

        assert merged["account_number"] == "account-1"
        assert merged["electricity_balance"] == 12.5
        assert merged["devices"] == [{"id": "device-1"}]
        assert merged["charging_sessions"] == [{"device_id": "device-1"}]

    def test_empty_account_data_preserves_sensor_data_contract(self) -> None:
        account_data = create_empty_account_data("account-123")["account-123"]

        assert account_data["account_number"] == "account-123"
        assert account_data["products"] == []
        assert account_data["devices"] == []
        assert account_data["meter"] is None
        assert account_data["gas_meter"] is None

    def test_process_ledgers_converts_and_groups_balances(self) -> None:
        balances = process_ledgers(
            [
                {"ledgerType": "ELECTRICITY_LEDGER", "balance": 1234},
                {"ledgerType": "GAS_LEDGER", "balance": 500},
                {"ledgerType": "HEAT_LEDGER", "balance": -75},
                {"ledgerType": "OTHER_LEDGER", "balance": 25},
            ]
        )

        assert balances["electricity_balance"] == 12.34
        assert balances["gas_balance"] == 5
        assert balances["heat_balance"] == -0.75
        assert balances["other_ledgers"] == {"OTHER_LEDGER": 0.25}

    def test_normalize_direct_products_preserves_rate_and_identity(self) -> None:
        products = normalize_direct_products(
            [
                {
                    "code": "DYNAMIC-DE",
                    "fullName": "Dynamic Electricity",
                    "grossRateInformation": {"grossRate": "27.3"},
                    "isTimeOfUse": True,
                }
            ]
        )

        assert products[0]["code"] == "DYNAMIC-DE"
        assert products[0]["grossRate"] == "27.3"
        assert products[0]["isTimeOfUse"]

    def test_normalize_agreement_products_handles_electricity_and_gas_shapes(
        self,
    ) -> None:
        account_data = {
            "allProperties": [
                {
                    "electricityMalos": [
                        {
                            "agreements": [
                                {
                                    "product": {"code": "ELEC"},
                                    "unitRateInformation": {
                                        "__typename": "SimpleProductUnitRateInformation",
                                        "latestGrossUnitRateCentsPerKwh": "25",
                                    },
                                    "validFrom": "2026-01-01T00:00:00+00:00",
                                }
                            ]
                        }
                    ],
                    "gasMalos": [
                        {
                            "agreements": [
                                {
                                    "product": {"code": "GAS"},
                                    "unitRateInformation": {
                                        "__typename": "SimpleProductUnitRateInformation",
                                        "grossRateInformation": {"grossRate": "8"},
                                    },
                                    "validFrom": "2026-01-01T00:00:00+00:00",
                                }
                            ]
                        }
                    ],
                }
            ]
        }

        electricity = normalize_agreement_products(account_data, "electricityMalos")
        gas = normalize_agreement_products(account_data, "gasMalos")

        assert electricity[0]["grossRate"] == "25"
        assert gas[0]["grossRate"] == "8"

    def test_agreements_preserve_status_and_gross_net_vat_prices(self) -> None:
        products = normalize_agreement_products(
            {
                "allProperties": [
                    {
                        "electricityMalos": [
                            {
                                "agreements": [
                                    {
                                        "isActive": True,
                                        "isRevoked": False,
                                        "isTerminated": True,
                                        "netMonthlyStandingCharge": "13.90",
                                        "standingChargeGrossRateInformation": [
                                            {
                                                "date": "2025-07-01",
                                                "grossRate": "16.541",
                                                "rateValidToDate": "2026-07-01",
                                                "vatRate": "19",
                                            }
                                        ],
                                        "validFrom": "2025-07-01T00:00:00+02:00",
                                        "validTo": "2026-12-23T00:00:00+01:00",
                                        "product": {
                                            "code": "TOU",
                                            "fullName": "Time of Use",
                                            "isTimeOfUse": True,
                                        },
                                        "unitRateInformation": {
                                            "__typename": (
                                                "TimeOfUseProductUnitRateInformation"
                                            ),
                                            "rates": [
                                                {
                                                    "timeslotName": "GO",
                                                    "latestGrossUnitRateCentsPerKwh": (
                                                        "15.0654"
                                                    ),
                                                    "netUnitRateCentsPerKwh": "12.6600",
                                                    "grossRateInformation": {
                                                        "grossRate": "15.0654",
                                                        "vatRate": "19",
                                                    },
                                                    "timeslotActivationRules": [
                                                        {
                                                            "activeFromTime": (
                                                                "00:00:00"
                                                            ),
                                                            "activeToTime": "05:00:00",
                                                        }
                                                    ],
                                                }
                                            ],
                                        },
                                    },
                                    {
                                        "isActive": False,
                                        "isRevoked": False,
                                        "isTerminated": True,
                                        "validFrom": "2026-12-23T00:00:00+01:00",
                                        "validTo": "2027-12-23T00:00:00+01:00",
                                        "product": {
                                            "code": "FUTURE",
                                            "fullName": "Future Agreement",
                                        },
                                        "unitRateInformation": {
                                            "__typename": (
                                                "SimpleProductUnitRateInformation"
                                            ),
                                            "latestGrossUnitRateCentsPerKwh": (
                                                "33.6651"
                                            ),
                                            "netUnitRateCentsPerKwh": "28.2900",
                                            "grossRateInformation": {
                                                "grossRate": "33.6651",
                                                "vatRate": "19",
                                            },
                                        },
                                    },
                                ]
                            }
                        ]
                    }
                ]
            },
            "electricityMalos",
        )

        assert len(products) == 2
        assert products[0]["isActive"] is True
        assert products[0]["isTerminated"] is True
        assert products[0]["prices"][0]["gross_eur_per_kwh"] == 0.150654
        assert products[0]["prices"][0]["net_eur_per_kwh"] == 0.1266
        assert products[0]["prices"][0]["vat_percent"] == "19"

        coordinator = Mock(last_update_success=True)
        coordinator.data = {
            "account-1": {
                "products": products,
                "meter": {},
            }
        }
        with patch(
            "custom_components.octopus_germany.electricity.sensors.is_product_current",
            side_effect=lambda product: product.get("code") == "TOU",
        ):
            sensor = OctopusElectricityPriceSensor("account-1", coordinator)

        agreements = sensor.extra_state_attributes["agreements"]
        assert len(agreements) == 2
        assert agreements[0]["is_active"] is True
        assert agreements[0]["standing_charge_net_eur_per_month"] == "13.90"
        assert agreements[0]["standing_charge_gross_rates"] == [
            {
                "gross_eur_per_month": "16.541",
                "vat_percent": "19",
                "valid_from": "2025-07-01",
                "valid_to": "2026-07-01",
            }
        ]
        assert agreements[1]["code"] == "FUTURE"
        assert agreements[1]["standing_charge_net_eur_per_month"] is None
        assert agreements[1]["standing_charge_gross_rates"] == []
        assert agreements[1]["prices"][0]["gross_eur_per_kwh"] == 0.336651

    def test_cost_report_splits_tariff_module3_standing_charge_and_module1(
        self,
    ) -> None:
        """Aggregate agreement, network, standing-charge, and Module 1 amounts."""
        report = build_daily_cost_report(
            readings_by_date={
                "2026-10-01": [
                    {
                        "start_time": "2026-10-01T00:00:00+02:00",
                        "value": "1.0",
                    },
                    {
                        "start_time": "2026-10-01T17:00:00+02:00",
                        "value": "2.0",
                    },
                ]
            },
            products=[
                {
                    "code": "OCTOPUS_GO",
                    "name": "Octopus Go Secure 24",
                    "type": "TimeOfUse",
                    "validFrom": "2026-09-01T00:00:00+02:00",
                    "validTo": "2028-09-01T00:00:00+02:00",
                    "prices": [
                        {
                            "name": "GO",
                            "gross_eur_per_kwh": 0.194327,
                            "vat_percent": "19",
                            "activation_rules": [
                                {"from_time": "00:00:00", "to_time": "05:00:00"}
                            ],
                        },
                        {
                            "name": "STANDARD",
                            "gross_eur_per_kwh": 0.294406,
                            "vat_percent": "19",
                            "activation_rules": [
                                {"from_time": "05:00:00", "to_time": "00:00:00"}
                            ],
                        },
                    ],
                    "standing_charge_gross_rates": [
                        {
                            "gross_eur_per_month": "31.00",
                            "valid_from": "2026-09-01",
                            "valid_to": "2028-09-01",
                        }
                    ],
                }
            ],
            grid_fees_by_month={
                (2026, 10): {
                    "module": "MODULE_1",
                    "grid_operator_name": "Example Netz GmbH",
                    "grid_operator_code": "example-vnb",
                    "rates": [
                        {
                            "rate_type": "OFFPEAK",
                            "start_time": "00:00:00",
                            "end_time": "06:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": "2027-01-01T00:00:00+01:00",
                            "rate_eur_per_kwh": 0.0164,
                        },
                        {
                            "rate_type": "STANDARD",
                            "start_time": "06:00:00",
                            "end_time": "11:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": "2027-01-01T00:00:00+01:00",
                            "rate_eur_per_kwh": 0.0548,
                        },
                        {
                            "rate_type": "PEAK",
                            "start_time": "17:00:00",
                            "end_time": "22:00:00",
                            "valid_from": "2026-01-01T00:00:00+01:00",
                            "valid_to": "2027-01-01T00:00:00+01:00",
                            "rate_eur_per_kwh": 0.1052,
                        },
                    ],
                }
            },
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 1),
            timezone="Europe/Berlin",
            contract_start_network_charge_ct_kwh=7.65,
            module1_start_date=date(2026, 10, 1),
            module1_annual_net_eur=108.33,
            fallback_vat_fraction=0.19,
            module3_start_date=date(2026, 10, 1),
        )

        day = report[0]
        self.assertEqual(day["go_offpeak_kwh"], Decimal(1))
        self.assertEqual(day["standard_peak_kwh"], Decimal(2))
        self.assertEqual(day["total_kwh"], Decimal(3))
        self.assertEqual(day["grid_operator"], "Example Netz GmbH")
        self.assertEqual(day["network_module"], "MODULE_1")
        self.assertEqual(day["module3_rate_basis"], "Module 3 API rates")
        self.assertEqual(day["go_offpeak_grid_fee_net_ct_per_kwh"], Decimal("1.64"))
        self.assertEqual(day["go_offpeak_grid_fee_gross_ct_per_kwh"], Decimal("1.9516"))
        self.assertEqual(day["standard_peak_grid_fee_net_ct_per_kwh"], Decimal("10.52"))
        self.assertEqual(
            day["standard_peak_grid_fee_gross_ct_per_kwh"], Decimal("12.5188")
        )
        self.assertEqual(day["module3_rate_basis"], "Module 3 API rates")
        self.assertEqual(
            day["standing_charge_gross_eur"],
            Decimal("31.00") * Decimal(12) / Decimal(365),
        )
        self.assertGreater(day["module1_credit_net_eur"], Decimal(0))
        self.assertLess(day["network_adjustment_gross_eur"], Decimal(0))
        self.assertEqual(day["status"], "complete")
        monthly = build_monthly_cost_summaries(report)[0]
        self.assertEqual(monthly["date"], "MONTH_TOTAL 2026-10")
        self.assertEqual(
            monthly["monthly_total_gross_eur"],
            monthly["energy_cost_after_adjustment_gross_eur"]
            + monthly["standing_charge_gross_eur"]
            - monthly["module1_credit_gross_eur"],
        )
        self.assertEqual(monthly["go_offpeak_kwh"], Decimal(1))
        self.assertEqual(monthly["standard_peak_kwh"], Decimal(2))
        self.assertEqual(monthly["go_offpeak_grid_fee_net_ct_per_kwh"], Decimal("1.64"))
        self.assertEqual(
            monthly["standard_peak_grid_fee_gross_ct_per_kwh"], Decimal("12.5188")
        )
        headers = cost_report_headers(report)
        self.assertIn("go_offpeak_kwh", headers)
        self.assertIn("standard_peak_kwh", headers)

    def test_cost_report_uses_manual_module3_rates_when_api_schedule_is_missing(
        self,
    ) -> None:
        """Apply user-entered rates from the declared Module 3 effective date."""
        report = build_daily_cost_report(
            readings_by_date={
                "2025-07-01": [
                    {"start_time": "2025-07-01T02:00:00+02:00", "value": "1"}
                ]
            },
            products=[
                {
                    "code": "HEAT_SIMPLE",
                    "name": "Heat tariff",
                    "type": "Simple",
                    "validFrom": "2025-01-01T00:00:00+01:00",
                    "validTo": "2026-01-01T00:00:00+01:00",
                    "grossRate": "30",
                    "prices": [{"name": "Heat", "gross_eur_per_kwh": "0.30"}],
                    "standing_charge_gross_rates": [
                        {"gross_eur_per_month": "30", "valid_from": "2025-01-01"}
                    ],
                }
            ],
            grid_fees_by_month={
                (2025, 7): {
                    "module": "MODULE_1",
                    "grid_operator_name": "Example Netz GmbH",
                    "grid_operator_code": "example-vnb",
                    "rates": [],
                }
            },
            start_date=date(2025, 7, 1),
            end_date=date(2025, 7, 1),
            timezone="Europe/Berlin",
            contract_start_network_charge_ct_kwh=5,
            module1_start_date=None,
            module1_annual_net_eur=0,
            fallback_vat_fraction=Decimal("0.19"),
            module3_start_date=date(2025, 6, 1),
            manual_module3_rates=[
                {
                    "rate_type": "OFFPEAK",
                    "start_time": "00:00:00",
                    "end_time": "06:00:00",
                    "rate_eur_per_kwh": Decimal("0.02"),
                }
            ],
        )

        day = report[0]
        self.assertEqual(day["heat_offpeak_kwh"], Decimal(1))
        self.assertEqual(day["module3_rate_basis"], "Module 3 manual rates")
        self.assertEqual(day["network_rate_missing_kwh"], Decimal(0))

    def test_cost_report_marks_standard_grid_fee_fallback_for_missing_module3_data(
        self,
    ) -> None:
        """Report Module 1 STANDARD grid-fee use when selected Module 3 rates lack data."""
        report = build_daily_cost_report(
            readings_by_date={
                "2025-07-01": [
                    {"start_time": "2025-07-01T02:00:00+02:00", "value": "1"}
                ]
            },
            products=[
                {
                    "code": "HEAT_SIMPLE",
                    "name": "Heat tariff",
                    "type": "Simple",
                    "validFrom": "2025-01-01T00:00:00+01:00",
                    "validTo": "2026-01-01T00:00:00+01:00",
                    "grossRate": "30",
                    "prices": [{"name": "Heat", "gross_eur_per_kwh": "0.30"}],
                    "standing_charge_gross_rates": [
                        {"gross_eur_per_month": "30", "valid_from": "2025-01-01"}
                    ],
                }
            ],
            grid_fees_by_month={
                (2025, 7): {
                    "module": "MODULE_1",
                    "grid_operator_name": "Example Netz GmbH",
                    "grid_operator_code": "example-vnb",
                    "rates": [
                        {
                            "rate_type": "STANDARD",
                            "start_time": "00:00:00",
                            "end_time": "00:00:00",
                            "valid_from": "2025-01-01T00:00:00+01:00",
                            "rate_eur_per_kwh": Decimal("0.05"),
                        }
                    ],
                }
            },
            start_date=date(2025, 7, 1),
            end_date=date(2025, 7, 1),
            timezone="Europe/Berlin",
            contract_start_network_charge_ct_kwh=5,
            module1_start_date=None,
            module1_annual_net_eur=0,
            fallback_vat_fraction=Decimal("0.19"),
            module3_start_date=date(2025, 6, 1),
        )

        day = report[0]
        self.assertEqual(day["heat_standard_kwh"], Decimal(1))
        self.assertEqual(
            day["module3_rate_basis"],
            "API STANDARD grid fee fallback: Module 3 rates unavailable",
        )
        monthly = build_monthly_cost_summaries(report)[0]
        self.assertIn("fallback", monthly["status"])

    def test_manual_module3_grid_fees_convert_net_cents_to_eur(self) -> None:
        """Parse and recognize the prefilled 2025 Module 3 sample schedule."""
        rates = _parse_manual_module3_rates(
            '[{"rate_type":"OFFPEAK","start_time":"23:00:00","end_time":"06:00:00","rate_cents_per_kwh":1.99,"valid_from":"2025-04-01T00:00:00+02:00","valid_to":"2026-01-01T00:00:00+01:00"},'
            '{"rate_type":"STANDARD","start_time":"06:00:00","end_time":"11:00:00","rate_cents_per_kwh":6.64,"valid_from":"2025-04-01T00:00:00+02:00","valid_to":"2026-01-01T00:00:00+01:00"},'
            '{"rate_type":"OFFPEAK","start_time":"11:00:00","end_time":"15:00:00","rate_cents_per_kwh":1.99,"valid_from":"2025-04-01T00:00:00+02:00","valid_to":"2026-01-01T00:00:00+01:00"},'
            '{"rate_type":"STANDARD","start_time":"15:00:00","end_time":"17:00:00","rate_cents_per_kwh":6.64,"valid_from":"2025-04-01T00:00:00+02:00","valid_to":"2026-01-01T00:00:00+01:00"},'
            '{"rate_type":"PEAK","start_time":"17:00:00","end_time":"22:00:00","rate_cents_per_kwh":12.75,"valid_from":"2025-04-01T00:00:00+02:00","valid_to":"2026-01-01T00:00:00+01:00"},'
            '{"rate_type":"STANDARD","start_time":"22:00:00","end_time":"23:00:00","rate_cents_per_kwh":6.64,"valid_from":"2025-04-01T00:00:00+02:00","valid_to":"2026-01-01T00:00:00+01:00"}]'
        )

        self.assertEqual(len(rates), 6)
        self.assertTrue(_is_eam_2025_module3_prefill(rates))
        self.assertEqual(
            [rate["rate_type"] for rate in rates],
            ["OFFPEAK", "STANDARD", "OFFPEAK", "STANDARD", "PEAK", "STANDARD"],
        )
        self.assertEqual(
            [rate["rate_eur_per_kwh"] for rate in rates],
            [
                Decimal("0.0199"),
                Decimal("0.0664"),
                Decimal("0.0199"),
                Decimal("0.0664"),
                Decimal("0.1275"),
                Decimal("0.0664"),
            ],
        )
        self.assertEqual(rates[0]["start_time"], "23:00:00")
        self.assertEqual(rates[0]["end_time"], "06:00:00")

    def test_grid_fee_schedule_keeps_all_24_user_selected_hours(self) -> None:
        """Load every hourly type independently and map NT/ST/HT labels."""
        profile = ["NT"] * 6 + ["ST"] * 5 + ["NT"] * 4
        profile += ["ST"] * 2 + ["HT"] * 5 + ["ST", "NT"]
        schedule = {
            "format_version": 1,
            "grid_operators": [
                {
                    "grid_operator_code": "example-vnb",
                    "years": [
                        {
                            "year": 2026,
                            "valid_from": "2026-01-01",
                            "valid_to": "2027-01-01",
                            "module1_credit_net_eur": 108.33,
                            "basis_rate_net_ct_per_kwh": 5.48,
                            "rates_net_ct_per_kwh": {
                                "NT": 1.64,
                                "ST": 5.48,
                                "HT": 10.52,
                            },
                            "hourly_rate_types": profile,
                        }
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_path = Path(temp_dir) / "grid_fee_schedules.json"
            schedule_path.write_text(json.dumps(schedule), encoding="utf-8")
            loaded = load_grid_fee_schedule(
                schedule_path, "example-vnb", 2026, "Europe/Berlin"
            )

        self.assertIsNotNone(loaded)
        assert loaded is not None
        rates = loaded["rates"]
        self.assertEqual(len(rates), 24)
        self.assertEqual(rates[0]["start_time"], "00:00:00")
        self.assertEqual(rates[0]["end_time"], "01:00:00")
        self.assertEqual(rates[0]["rate_type"], "OFFPEAK")
        self.assertEqual(rates[6]["rate_type"], "STANDARD")
        self.assertEqual(rates[17]["rate_type"], "PEAK")
        self.assertEqual(rates[23]["start_time"], "23:00:00")
        self.assertEqual(rates[23]["end_time"], "00:00:00")
        self.assertEqual(rates[0]["rate_eur_per_kwh"], Decimal("0.0164"))
        self.assertEqual(loaded["module1_credit_net_eur"], Decimal("108.33"))

    def test_shipped_grid_fee_schedule_example_selects_by_operator_and_year(
        self,
    ) -> None:
        """Load the example's final/provisional years without guessing operators."""
        example_path = (
            Path(__file__).parents[1]
            / "docs"
            / "examples"
            / "grid_fee_schedules.example.json"
        )
        final_year = load_grid_fee_schedule(
            example_path, "REPLACE_WITH_GRID_OPERATOR_CODE", 2026, "Europe/Berlin"
        )
        provisional_year = load_grid_fee_schedule(
            example_path, "REPLACE_WITH_GRID_OPERATOR_CODE", 2027, "Europe/Berlin"
        )

        self.assertIsNotNone(final_year)
        self.assertEqual(len(final_year["rates"]), 24)
        self.assertEqual(final_year["rates"][0]["rate_type"], "OFFPEAK")
        self.assertEqual(provisional_year["status"], "provisional")
        self.assertIsNone(
            load_grid_fee_schedule(
                example_path, "another-operator", 2026, "Europe/Berlin"
            )
        )
        self.assertIsNone(
            load_grid_fee_schedule(
                example_path,
                "REPLACE_WITH_GRID_OPERATOR_CODE",
                2028,
                "Europe/Berlin",
            )
        )

    def test_grid_fee_schedule_supports_multiple_periods_within_one_year(
        self,
    ) -> None:
        """Keep all hourly intervals when a network fee changes mid-year."""
        hourly_rate_types = ["NT"] * 24
        schedule = {
            "format_version": 1,
            "grid_operators": [
                {
                    "grid_operator_code": "example-vnb",
                    "years": [
                        {
                            "year": 2026,
                            "module1_credit_net_eur": 108.33,
                            "schedules": [
                                {
                                    "valid_from": "2025-12-01",
                                    "valid_to": "2026-07-01",
                                    "rates_net_ct_per_kwh": {"NT": 1.5},
                                    "hourly_rate_types": hourly_rate_types,
                                },
                                {
                                    "valid_from": "2026-07-01",
                                    "valid_to": "2027-01-01",
                                    "rates_net_ct_per_kwh": {"NT": 1.75},
                                    "hourly_rate_types": hourly_rate_types,
                                },
                            ],
                        }
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            schedule_path = Path(temp_dir) / "grid_fee_schedules.json"
            schedule_path.write_text(json.dumps(schedule), encoding="utf-8")
            loaded = load_grid_fee_schedule(
                schedule_path, "example-vnb", 2026, "Europe/Berlin"
            )
            periods = schedule["grid_operators"][0]["years"][0]["schedules"]
            periods[1]["valid_from"] = "2026-06-30"
            schedule_path.write_text(json.dumps(schedule), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cannot overlap"):
                load_grid_fee_schedule(
                    schedule_path, "example-vnb", 2026, "Europe/Berlin"
                )

        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(len(loaded["rates"]), 48)
        self.assertEqual(loaded["rates"][0]["rate_cents_per_kwh"], "1.5")
        self.assertEqual(loaded["rates"][24]["rate_cents_per_kwh"], "1.75")
        self.assertEqual(loaded["rates"][23]["valid_to"], "2026-07-01T00:00:00+02:00")

    def test_standing_charge_monthly_api_rate_matches_daily_invoice_rate(self) -> None:
        """Convert a monthly API amount into the contract's per-day price."""
        gross_monthly = Decimal("17.74885")
        report = build_daily_cost_report(
            readings_by_date={
                "2025-12-01": [
                    {"start_time": "2025-12-01T00:00:00+01:00", "value": "1"}
                ]
            },
            products=[
                {
                    "code": "SECURE",
                    "name": "Intelligent Octopus Go",
                    "type": "Simple",
                    "validFrom": "2025-06-01T00:00:00+02:00",
                    "validTo": "2027-06-01T00:00:00+02:00",
                    "grossRate": "15.0654",
                    "prices": [{"name": "GO", "gross_eur_per_kwh": "0.150654"}],
                    "standing_charge_gross_rates": [
                        {
                            "gross_eur_per_month": str(gross_monthly),
                            "valid_from": "2025-06-01",
                            "valid_to": "2027-06-01",
                        }
                    ],
                }
            ],
            grid_fees_by_month={},
            start_date=date(2025, 12, 1),
            end_date=date(2025, 12, 31),
            timezone="Europe/Berlin",
            contract_start_network_charge_ct_kwh=0,
            module1_start_date=None,
            module1_annual_net_eur=0,
            fallback_vat_fraction=Decimal("0.19"),
        )

        monthly_gross_standing_charge = sum(
            (row["standing_charge_gross_eur"] for row in report), Decimal(0)
        )
        expected_invoice_amount = (
            gross_monthly * Decimal(12) * Decimal(31) / Decimal(365)
        )
        self.assertAlmostEqual(
            monthly_gross_standing_charge,
            expected_invoice_amount,
            delta=Decimal("0.00000000000000000001"),
        )
        self.assertAlmostEqual(
            float(report[0]["standing_charge_gross_eur"]), 0.583524, places=6
        )

    def test_cost_report_uses_heat_tariff_label_without_go_window(self) -> None:
        """Preserve API tariff labels rather than imposing GO/Standard buckets."""
        report = build_daily_cost_report(
            readings_by_date={
                "2026-10-01": [
                    {"start_time": "2026-10-01T02:00:00+02:00", "value": "2.5"}
                ]
            },
            products=[
                {
                    "code": "HEAT_SIMPLE",
                    "name": "Heat tariff",
                    "type": "Simple",
                    "validFrom": "2026-01-01T00:00:00+01:00",
                    "validTo": "2027-01-01T00:00:00+01:00",
                    "grossRate": "30.0",
                    "prices": [
                        {
                            "name": "Heat",
                            "gross_eur_per_kwh": "0.30",
                            "activation_rules": [],
                        }
                    ],
                    "standing_charge_gross_rates": [
                        {
                            "gross_eur_per_month": "30",
                            "valid_from": "2026-01-01",
                            "valid_to": "2027-01-01",
                        }
                    ],
                }
            ],
            grid_fees_by_month={
                (2026, 10): {
                    "module": "MODULE_1",
                    "grid_operator_name": "Quarterly Grid GmbH",
                    "grid_operator_code": "quarterly-vnb",
                    "rates": [
                        {
                            "rate_type": "STANDARD",
                            "valid_from": "2026-10-01T00:00:00+02:00",
                            "valid_to": "2027-01-01T00:00:00+01:00",
                            "rate_eur_per_kwh": "0.05",
                        }
                    ],
                }
            },
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 1),
            timezone="Europe/Berlin",
            contract_start_network_charge_ct_kwh=5,
            module1_start_date=None,
            module1_annual_net_eur=0,
            fallback_vat_fraction=0.19,
        )

        day = report[0]
        self.assertEqual(day["heat_standard_kwh"], Decimal("2.5"))
        self.assertEqual(day["tariff_heat_label"], "Heat")
        self.assertEqual(day["network_module"], "MODULE_1")
        self.assertEqual(day["grid_operator_code"], "quarterly-vnb")

    def test_cost_report_keeps_kwh_when_network_rate_is_missing(self) -> None:
        """Keep meter quantities visible when the API has no network rate."""
        report = build_daily_cost_report(
            readings_by_date={
                "2026-10-01": [
                    {"start_time": "2026-10-01T02:00:00+02:00", "value": "1.25"}
                ]
            },
            products=[
                {
                    "code": "HEAT_SIMPLE",
                    "name": "Heat tariff",
                    "type": "Simple",
                    "validFrom": "2026-01-01T00:00:00+01:00",
                    "validTo": "2027-01-01T00:00:00+01:00",
                    "grossRate": "30.0",
                    "prices": [{"name": "Heat", "gross_eur_per_kwh": "0.30"}],
                }
            ],
            grid_fees_by_month={},
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 1),
            timezone="Europe/Berlin",
            contract_start_network_charge_ct_kwh=5,
            module1_start_date=None,
            module1_annual_net_eur=0,
            fallback_vat_fraction=0.19,
        )

        day = report[0]
        self.assertEqual(day["total_kwh"], Decimal("1.25"))
        self.assertEqual(day["heat_base_kwh"], Decimal("1.25"))
        self.assertEqual(day["network_rate_missing_kwh"], Decimal("1.25"))
        self.assertEqual(day["status"], "incomplete: network rate missing")
        monthly = build_monthly_cost_summaries(report)[0]
        self.assertIsNone(monthly["monthly_total_gross_eur"])
        self.assertIn("incomplete", monthly["status"])

    def test_grid_fee_fetch_follows_short_validity_intervals(self) -> None:
        """Re-query the network operator when its API validity period ends."""
        client = Mock()
        client.fetch_variable_grid_fees = AsyncMock(
            side_effect=[
                {
                    "module": "MODULE_3",
                    "gridFees": [
                        {
                            "gridFeeKwhRateType": "STANDARD",
                            "rateTypeIntervalStart": "00:00:00",
                            "rateTypeIntervalEnd": "00:00:00",
                            "gridOperatorCode": "quarterly-vnb",
                            "gridFeeInCentsPerKwh": "5.0",
                            "validFrom": "2026-10-01T00:00:00+02:00",
                            "validTo": "2026-10-15T00:00:00+02:00",
                        }
                    ],
                },
                {
                    "module": "MODULE_3",
                    "gridFees": [
                        {
                            "gridFeeKwhRateType": "STANDARD",
                            "rateTypeIntervalStart": "00:00:00",
                            "rateTypeIntervalEnd": "00:00:00",
                            "gridOperatorCode": "quarterly-vnb",
                            "gridFeeInCentsPerKwh": "6.0",
                            "validFrom": "2026-10-15T00:00:00+02:00",
                            "validTo": "2026-11-01T00:00:00+01:00",
                        }
                    ],
                },
            ]
        )

        fee_data = asyncio.run(
            _fetch_grid_fee_schedules(
                client,
                "A-12345678",
                "quarterly-vnb",
                "Quarterly Grid GmbH",
                date(2026, 10, 1),
                date(2026, 10, 31),
                "Europe/Berlin",
            )
        )

        self.assertEqual(
            [call.args[2] for call in client.fetch_variable_grid_fees.await_args_list],
            [date(2026, 10, 1), date(2026, 10, 15)],
        )
        self.assertEqual(len(fee_data["rates"]), 2)
        self.assertEqual({rate["module"] for rate in fee_data["rates"]}, {"MODULE_3"})

    def test_cost_report_csv_formats_decimals_by_unit(self) -> None:
        """Keep useful precision without exposing Decimal's long scale."""
        self.assertEqual(
            format_cost_report_value("total_kwh", Decimal("1.975000000000000000")),
            "1,975",
        )
        self.assertEqual(
            format_cost_report_value(
                "network_adjustment_gross_eur", Decimal("-0.023737525")
            ),
            "-0,02",
        )
        self.assertEqual(
            format_cost_report_value("monthly_total_gross_eur", Decimal("31.858271")),
            "31,86",
        )
        self.assertEqual(
            format_cost_report_value(
                "tariff_go_contract_ap_gross_eur_per_kwh", Decimal("0.150654")
            ),
            "0,150654",
        )
        self.assertEqual(format_cost_report_value("unpriced_kwh", Decimal(0)), "0,000")

    def test_cost_report_basis_rows_capture_user_and_api_inputs(self) -> None:
        """Keep the exact calculation inputs and API schedule auditable in CSV."""
        rows = build_cost_report_basis_rows(
            products=[
                {
                    "code": "TOU-1",
                    "name": "Sample tariff",
                    "validFrom": "2025-01-01",
                    "validTo": "2026-01-01",
                    "prices": [{"name": "GO", "gross_eur_per_kwh": "0.15"}],
                    "standing_charge_net_eur_per_month": "14.90",
                    "standing_charge_gross_rates": [],
                }
            ],
            grid_fees_by_month={
                (2025, 7): {
                    "module": "MODULE_1",
                    "grid_operator_code": "sample-vnb",
                    "rates": [
                        {
                            "rate_type": "OFFPEAK",
                            "start_time": "23:00:00",
                            "end_time": "06:00:00",
                            "rate_cents_per_kwh": "1.99",
                            "valid_from": "2025-04-01T00:00:00+02:00",
                            "valid_to": "2026-01-01T00:00:00+01:00",
                        }
                    ],
                }
            },
            contract_start_network_charge_ct_kwh=Decimal("7.65"),
            module3_start_date=date(2025, 7, 1),
            manual_module3_rates=[],
            module1_start_date=date(2025, 3, 1),
            module1_annual_net_eur=Decimal("108.33"),
            vat_percent=Decimal(19),
        )

        self.assertEqual(
            [row["record_type"] for row in rows], ["BASIS", "BASIS", "BASIS"]
        )
        parameters = json.loads(rows[0]["basis_value"])
        self.assertEqual(
            parameters["contract_start_network_charge_net_ct_per_kwh"], "7.65"
        )
        self.assertEqual(parameters["module3_effective_date"], "2025-07-01")
        self.assertIn("agreement:TOU-1", {row["basis_key"] for row in rows})
        api_fees = next(
            row for row in rows if row["basis_key"] == "api_grid_fees:2025-07"
        )
        self.assertEqual(
            json.loads(api_fees["basis_value"])["rates"][0]["rate_type"], "OFFPEAK"
        )

    def test_export_files_are_sanitized_and_download_tokens_are_scoped(self) -> None:
        """Issue a file-scoped query token for direct downloads."""
        hass = Mock()
        hass.data = {}
        hass.config.config_dir = "/config"
        hass.config.path.side_effect = lambda *parts: str(
            Path("/config").joinpath(*parts)
        )
        hass.http.register_view = Mock()
        with (
            patch(
                "custom_components.octopus_germany.file_exports.Store.async_load",
                new=AsyncMock(return_value={}),
            ),
            patch(
                "custom_components.octopus_germany.file_exports.Store.async_save",
                new=AsyncMock(),
            ),
            patch(
                "custom_components.octopus_germany.file_exports.persistent_notification.async_create"
            ) as notify,
        ):
            view = asyncio.run(async_register_export_download_view(hass))
            path = export_file_path(hass, "../../customer report.csv")
            issued_at = datetime.now(UTC)
            url = asyncio.run(
                async_notify_export_ready(
                    hass, path.name, "Cost report", timedelta(hours=6)
                )
            )

        self.assertEqual(path.name, "customer_report.csv")
        self.assertFalse(OctopusExportDownloadView.requires_auth)
        parsed_url = urlsplit(url)
        query_token = parse_qs(parsed_url.query)["token"][0]
        self.assertEqual(parsed_url.scheme, "")
        self.assertEqual(parsed_url.netloc, "")
        self.assertEqual(
            parsed_url.path, "/api/octopus_germany/exports/customer_report.csv"
        )
        self.assertTrue(view._has_valid_download_token(path.name, query_token))
        self.assertFalse(view._has_valid_download_token("other.csv", query_token))
        expires_at = view._download_tokens[path.name][1]
        self.assertGreaterEqual(expires_at, issued_at + timedelta(hours=6))
        self.assertLessEqual(expires_at, datetime.now(UTC) + timedelta(hours=6))
        self.assertEqual(notify.call_args.args[0], hass)
        self.assertIn(
            f'<a href="{url}" target="_blank">Download {path.name}</a>',
            notify.call_args.args[1],
        )

    def test_export_download_validates_the_query_token_before_serving(self) -> None:
        """Serve only existing exports requested with their unexpired token."""

        async def exercise() -> None:
            with tempfile.TemporaryDirectory() as directory:
                filename = "report.csv"
                (Path(directory) / filename).write_text("data", encoding="utf-8")
                hass = Mock(data={})
                hass.config.config_dir = directory
                view = OctopusExportDownloadView(hass, Path(directory))
                token = "valid-token"  # noqa: S105
                view._download_tokens[filename] = (
                    token,
                    datetime.now(UTC) + timedelta(days=1),
                )
                request = Mock(query={"token": token})

                response = await view.get(request, filename)
                self.assertIsInstance(response, web.FileResponse)

                for bad_request in (
                    Mock(query={"token": "wrong-token"}),
                    Mock(query={}),
                ):
                    with self.assertRaises(web.HTTPUnauthorized):
                        await view.get(bad_request, filename)

        asyncio.run(exercise())

    def test_download_token_defaults_and_existing_expiry_survive_reload(self) -> None:
        async def exercise() -> None:
            hass = Mock(data={})
            hass.config.config_dir = "/config"
            existing_expiry = datetime.now(UTC) + timedelta(days=20)
            stored = {
                "old.csv": {
                    "token": "existing-download-key",
                    "expires_at": existing_expiry.isoformat(),
                }
            }
            with (
                patch(
                    "custom_components.octopus_germany.file_exports.Store.async_load",
                    new=AsyncMock(return_value=stored),
                ),
                patch(
                    "custom_components.octopus_germany.file_exports.Store.async_save",
                    new=AsyncMock(),
                ) as save,
            ):
                view = OctopusExportDownloadView(hass, Path("/config"))
                issued_at = datetime.now(UTC)
                download_key = await view.async_issue_download_token("new.csv")
                expires_at = view._download_tokens["new.csv"][1]
                self.assertGreaterEqual(expires_at, issued_at + timedelta(hours=24))
                self.assertLessEqual(
                    expires_at, datetime.now(UTC) + timedelta(hours=24)
                )
                self.assertEqual(view._download_tokens["old.csv"][1], existing_expiry)
                self.assertEqual(
                    save.await_args.args[0]["old.csv"]["expires_at"],
                    existing_expiry.isoformat(),
                )
                view._download_tokens["new.csv"] = (
                    download_key,
                    datetime.now(UTC) - timedelta(seconds=1),
                )
                with self.assertRaises(web.HTTPUnauthorized):
                    await view.get(Mock(query={"token": download_key}), "new.csv")

        asyncio.run(exercise())

    def test_price_sensor_keeps_agreements_without_current_product(self) -> None:
        products = [
            {
                "code": "FUTURE",
                "name": "Future Agreement",
                "type": "Simple",
                "validFrom": "2027-01-01T00:00:00+01:00",
                "validTo": "2028-01-01T00:00:00+01:00",
                "prices": [{"gross_eur_per_kwh": 0.3}],
            }
        ]
        coordinator = Mock(
            last_update_success=True,
            data={"account-1": {"products": products, "meter": {}}},
        )

        with patch(
            "custom_components.octopus_germany.electricity.sensors.is_product_current",
            return_value=False,
        ):
            sensor = OctopusElectricityPriceSensor("account-1", coordinator)

        assert sensor.extra_state_attributes["agreements"][0]["code"] == "FUTURE"

    def test_normalize_agreement_prices_handles_missing_values(self) -> None:
        prices = normalize_agreement_prices([{"timeslotName": "STANDARD"}])

        assert prices[0]["gross_eur_per_kwh"] is None
        assert prices[0]["net_eur_per_kwh"] is None

    def test_normalize_timeslots_preserves_rates_and_activation_rules(self) -> None:
        timeslots = normalize_timeslots(
            [
                {
                    "timeslotName": "GO",
                    "grossRateInformation": [{"grossRate": "12.5"}],
                    "timeslotActivationRules": [
                        {"activeFromTime": "00:00:00", "activeToTime": "04:00:00"}
                    ],
                },
                {
                    "timeslotName": "STANDARD",
                    "latestGrossUnitRateCentsPerKwh": "30.0",
                },
            ]
        )

        assert extract_gross_rate({"grossRate": "1.5"}) == "1.5"
        assert timeslots[0]["rate"] == "12.5"
        assert timeslots[0]["activation_rules"][0]["from_time"] == "00:00:00"
        assert timeslots[1]["rate"] == "30.0"

    def test_normalize_unit_rate_forecast_filters_invalid_entries(self) -> None:
        forecast = normalize_unit_rate_forecast(
            [{"validFrom": "2026-01-01"}, "invalid", None]
        )

        assert forecast == [{"validFrom": "2026-01-01"}]
        assert normalize_unit_rate_forecast(None) == []

    def test_get_product_type_handles_simple_and_time_of_use_rates(self) -> None:
        assert (
            get_product_type({"__typename": "SimpleProductUnitRateInformation"})
            == "Simple"
        )
        assert (
            get_product_type({"__typename": "TimeOfUseProductUnitRateInformation"})
            == "TimeOfUse"
        )
        assert get_product_type({}) == "Simple"

    def test_extract_meter_data_preserves_electricity_and_gas_fields(self) -> None:
        meter_data = extract_meter_data(
            {
                "allProperties": [
                    {
                        "id": "property-1",
                        "electricityMalos": [
                            {
                                "maloNumber": "DE0001",
                                "meters": [
                                    {
                                        "id": "meter-1",
                                        "meloNumber": "DE0002",
                                    }
                                ],
                            }
                        ],
                        "gasMalos": [
                            {
                                "maloNumber": "DE0003",
                                "meters": [
                                    {
                                        "id": "meter-2",
                                        "meloNumber": "DE0004",
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }
        )

        assert meter_data["property_ids"] == ["property-1"]
        assert meter_data["malo_number"] == "DE0001"
        assert meter_data["melo_number"] == "DE0002"
        assert meter_data["meter"] == {"id": "meter-1", "meloNumber": "DE0002"}
        assert meter_data["gas_malo_number"] == "DE0003"
        assert meter_data["gas_melo_number"] == "DE0004"
        assert meter_data["gas_meter"] == {"id": "meter-2", "meloNumber": "DE0004"}

    def test_extract_device_data_uses_first_valid_battery_size(self) -> None:
        device_data = extract_device_data(
            {
                "devices": [
                    {"id": "vehicle-1", "vehicleVariant": {"batterySize": "bad"}},
                    {"id": "vehicle-2", "vehicleVariant": {"batterySize": "54.5"}},
                ]
            }
        )

        assert device_data["devices"][0]["id"] == "vehicle-1"
        assert device_data["vehicle_battery_size_in_kwh"] == 54.5

    def test_calculate_dispatch_state_skips_invalid_dates(self) -> None:
        state = calculate_dispatch_state(
            [
                {"start": "not-a-date", "end": "not-a-date"},
                {
                    "start": "2099-01-01T10:00:00+00:00",
                    "end": "2099-01-01T11:00:00+00:00",
                },
            ]
        )

        assert state["current_start"] is None
        assert state["current_end"] is None
        assert state["next_start"] is not None
        assert state["next_end"] is not None

    def test_extract_charging_sessions_adds_compatibility_fields(self) -> None:
        sessions = extract_charging_sessions(
            [
                {
                    "id": "vehicle-1",
                    "name": "Car",
                    "deviceType": "VEHICLE",
                    "chargingSessions": {
                        "edges": [
                            {
                                "node": {
                                    "stateOfChargeFinal": 80,
                                    "stateOfChargeChange": 20,
                                }
                            }
                        ]
                    },
                }
            ]
        )

        assert len(sessions) == 1
        assert sessions[0]["soc_final"] == 80
        assert sessions[0]["soc_change"] == 20
        assert sessions[0]["device_id"] == "vehicle-1"
        assert (
            "completedDispatches(accountNumber: $accountNumber) "
            "@include(if: $includeIntelligent)" in COMPREHENSIVE_QUERY
        )
        assert (
            "devices(accountNumber: $accountNumber) @include(if: $includeIntelligent)"
            in COMPREHENSIVE_QUERY
        )


if __name__ == "__main__":
    unittest.main()
