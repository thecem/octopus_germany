"""Tests for credential validation without affecting a running integration."""

# ruff: noqa: INP001

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, patch

import pytest
from aiohttp import ClientConnectionError
from homeassistant import loader
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntries,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import frame
from homeassistant.helpers.selector import TextSelector
from homeassistant.helpers.translation import recursive_flatten

import custom_components.octopus_germany as integration_component
from custom_components.octopus_germany.api.auth import TokenManager
from custom_components.octopus_germany.api.device_probe import (
    DEVICE_PROBE_OPTION,
    DEVICE_PROBE_REMOVE,
    DEVICE_PROBE_REQUEST,
    DeviceProbeError,
)
from custom_components.octopus_germany.config_flow import (
    OctopusGermanyConfigFlow,
    OctopusGermanyOptionsFlow,
    validate_credentials,
)
from custom_components.octopus_germany.const import DOMAIN
from custom_components.octopus_germany.octopus_germany import OctopusGermany

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


@asynccontextmanager
async def config_flow_hass(directory: Path) -> AsyncGenerator[HomeAssistant]:
    """Run real Home Assistant flow managers with integration setup isolated."""
    hass = HomeAssistant(str(directory))
    loader.async_setup(hass)
    with (
        patch("homeassistant.helpers.frame._hass"),
        patch(
            "homeassistant.config_entries._async_get_flow_handler",
            new=AsyncMock(return_value=OctopusGermanyConfigFlow),
        ),
        patch(
            "homeassistant.config_entries._support_single_config_entry_only",
            new=AsyncMock(return_value=False),
        ),
    ):
        frame.async_setup(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        with (
            patch.object(
                hass.config_entries, "async_setup", new=AsyncMock(return_value=True)
            ),
            patch.object(hass.config_entries, "async_schedule_reload"),
        ):
            try:
                yield hass
            finally:
                await hass.async_stop()


def test_running_clients_own_and_stop_their_refresh_tasks() -> None:
    """Separate entries must not share tokens or stop each other's refresh."""

    async def exercise() -> None:
        first = OctopusGermany("test@example.com", "sample")
        second = OctopusGermany("test@example.com", "sample")
        await asyncio.sleep(0)
        first_manager = first._token_manager
        second_manager = second._token_manager
        assert first_manager is not second_manager
        first_manager.set_token("example-token", datetime.now(UTC).timestamp() + 3600)
        assert second_manager.token is None
        first_task = first_manager._refresh_task
        second_task = second_manager._refresh_task
        assert first_task is not None
        assert not first_task.done()
        assert second_task is not None
        assert not second_task.done()
        await first.async_shutdown()
        assert first_task.done()
        assert not second_task.done()
        await second.async_shutdown()

    asyncio.run(exercise())


def test_shutdown_before_refresh_task_starts() -> None:
    """Cleanup also works immediately after creating the API client."""

    async def exercise() -> None:
        api = OctopusGermany("test@example.com", "sample")
        task = api._token_manager._refresh_task
        assert task is not None
        await api.async_shutdown()
        assert task.done()
        assert api._token_manager.token is None
        await api.async_shutdown()

    asyncio.run(exercise())


def test_cancelled_shutdown_propagates_and_clears_token() -> None:
    """Cancellation of the shutdown caller is not swallowed by the refresh task."""

    async def exercise() -> None:
        manager = TokenManager()
        refresh_started = asyncio.Event()
        refresh_stopping = asyncio.Event()
        never_finish = asyncio.Event()

        async def refresh() -> None:
            refresh_started.set()
            try:
                await never_finish.wait()
            except asyncio.CancelledError:
                refresh_stopping.set()
                await never_finish.wait()
                raise

        manager.set_token("test-token", expiry=2_000_000_000)
        manager.set_refresh_callback(refresh)
        with patch(
            "custom_components.octopus_germany.api.auth.TOKEN_AUTO_REFRESH_INTERVAL", 0
        ):
            manager.start_auto_refresh()
            await refresh_started.wait()
            shutdown = asyncio.create_task(manager.stop_auto_refresh())
            await refresh_stopping.wait()
            shutdown.cancel()
            with pytest.raises(asyncio.CancelledError):
                await shutdown
        assert manager.token is None
        assert manager._refresh_callback is None

    asyncio.run(exercise())


def test_shutdown_surfaces_refresh_task_failure() -> None:
    """Unexpected refresh task errors remain visible while credentials are cleared."""

    async def exercise() -> None:
        manager = TokenManager()
        manager.set_token("test-token", expiry=2_000_000_000)
        manager.set_refresh_callback(AsyncMock())

        async def fail() -> None:
            message = "unexpected refresh failure"
            raise RuntimeError(message)

        task = asyncio.create_task(fail())
        manager._refresh_task = task
        await asyncio.wait({task})
        with pytest.raises(RuntimeError, match="unexpected refresh failure"):
            await manager.stop_auto_refresh()
        assert manager.token is None
        assert manager._refresh_callback is None

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("login_succeeds", "unload_succeeds", "cancel_setup"),
    [
        (False, True, False),
        (True, True, False),
        (True, False, False),
        (False, True, True),
    ],
)
def test_entry_lifecycle_stops_token_refresh(
    tmp_path: Path, *, login_succeeds: bool, unload_succeeds: bool, cancel_setup: bool
) -> None:
    """Home Assistant cleans up refresh only after failed setup or successful unload."""

    async def exercise() -> None:
        credentials = {"email": "test@example.com", "password": "sample"}
        account = {"number": "A-EXAMPLE"}
        with patch(
            "custom_components.octopus_germany.config_flow.validate_credentials",
            new=AsyncMock(return_value=(True, None, account)),
        ):
            async with config_flow_hass(tmp_path) as hass:
                flows = hass.config_entries.flow
                form = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
                result = await flows.async_configure(form["flow_id"], credentials)
                entry = result.get("result")
                assert entry is not None
                entry.supports_unload = True
                entry.supports_remove_device = True
                api = OctopusGermany("test@example.com", "sample")
                refresh_task = api._token_manager._refresh_task
                assert refresh_task is not None
                coordinator = Mock(
                    data={},
                    async_config_entry_first_refresh=AsyncMock(),
                    async_shutdown=AsyncMock(),
                )
                integration = Mock(
                    domain=DOMAIN,
                    async_get_component=AsyncMock(return_value=integration_component),
                    async_get_platform=AsyncMock(),
                )
                login_started = asyncio.Event()

                async def blocked_login() -> bool:
                    login_started.set()
                    await asyncio.Event().wait()
                    return False

                with (
                    patch("homeassistant.config_entries.report_usage"),
                    patch.object(
                        api,
                        "login",
                        new=AsyncMock(
                            return_value=login_succeeds,
                            side_effect=blocked_login if cancel_setup else None,
                        ),
                    ),
                    patch.object(
                        api, "fetch_accounts", new=AsyncMock(return_value=[account])
                    ),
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
                    patch.object(
                        hass.config_entries,
                        "async_forward_entry_setups",
                        new=AsyncMock(),
                    ),
                    patch.object(
                        hass.config_entries,
                        "async_unload_platforms",
                        new=AsyncMock(return_value=unload_succeeds),
                    ),
                ):
                    if cancel_setup:
                        setup_task = asyncio.create_task(
                            entry.async_setup_locked(hass, integration=integration)
                        )
                        await login_started.wait()
                        setup_task.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await setup_task
                    else:
                        async with entry.setup_lock:
                            await entry.async_setup(hass, integration=integration)
                    if login_succeeds:
                        assert entry.state is ConfigEntryState.LOADED
                        assert not refresh_task.done()
                        async with entry.setup_lock:
                            assert (
                                await entry.async_unload(hass, integration=integration)
                            ) is unload_succeeds
                        if not unload_succeeds:
                            assert not refresh_task.done()
                            await entry._async_process_on_unload(hass)
                    elif not cancel_setup:
                        assert entry.state is ConfigEntryState.SETUP_RETRY
                        entry.async_cancel_retry_setup()
                    assert refresh_task.done()
                    assert api._token_manager._refresh_task is None

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        (ClientConnectionError("offline"), "cannot_connect"),
        (TimeoutError(), "cannot_connect"),
        (
            {"errors": [{"message": "Unknown API error"}]},
            "login_failed",
        ),
    ],
)
def test_credential_validation_does_not_reuse_or_replace_active_token(
    failure: Exception | dict, expected_error: str
) -> None:
    """Do not reuse a shared token or replace its refresh callback."""

    async def exercise() -> None:
        active = OctopusGermany("test@example.com", "original-password")
        manager = active._token_manager
        example_token = "example-token"  # noqa: S105
        manager.set_token(
            example_token, (datetime.now(UTC) + timedelta(hours=2)).timestamp()
        )
        callback = manager._refresh_callback
        execute = AsyncMock()
        if isinstance(failure, Exception):
            execute.side_effect = failure
        else:
            execute.return_value = failure
        client = Mock(execute_async=execute)
        with (
            patch(
                "custom_components.octopus_germany.octopus_germany.GraphqlClient",
                return_value=client,
            ),
            patch(
                "custom_components.octopus_germany.octopus_germany.asyncio.sleep",
                new=AsyncMock(),
            ),
        ):
            result = await validate_credentials(
                Mock(), "test@example.com", "different-password"
            )
            assert result == (False, expected_error, None)
            assert client.execute_async.await_count == 5
            assert manager.token == example_token
            assert manager._refresh_callback is callback
        await active.async_shutdown()

    asyncio.run(exercise())


def test_credential_validation_accepts_success_without_creating_shared_task() -> None:
    """Successful temporary validation does not start a token-refresh task."""

    async def exercise() -> None:
        accounts = [{"number": "A-EXAMPLE"}]
        client = Mock(
            execute_async=AsyncMock(
                side_effect=[
                    {
                        "data": {
                            "obtainKrakenToken": {
                                "token": "example-token",
                                "payload": {
                                    "exp": (
                                        datetime.now(UTC) + timedelta(hours=2)
                                    ).timestamp()
                                },
                            }
                        }
                    },
                    {
                        "data": {"viewer": {"accounts": accounts}},
                        "errors": [{"message": "Optional field unavailable"}],
                    },
                ]
            )
        )
        with (
            patch.object(TokenManager, "start_auto_refresh") as start_refresh,
            patch(
                "custom_components.octopus_germany.octopus_germany.GraphqlClient",
                return_value=client,
            ),
        ):
            assert await validate_credentials(
                Mock(), "test@example.com", "test-password"
            ) == (True, None, accounts[0])
            assert client.execute_async.await_count == 2
            start_refresh.assert_not_called()

    asyncio.run(exercise())


def test_mixed_login_failures_are_not_reported_as_only_network_errors() -> None:
    """An API error among transport failures remains an ambiguous login failure."""

    async def exercise() -> None:
        client = Mock(
            execute_async=AsyncMock(
                side_effect=[
                    ClientConnectionError("offline"),
                    TimeoutError(),
                    {"errors": [{"message": "API error"}]},
                    TimeoutError(),
                    ClientConnectionError("offline"),
                ]
            )
        )
        with (
            patch(
                "custom_components.octopus_germany.octopus_germany.GraphqlClient",
                return_value=client,
            ),
            patch(
                "custom_components.octopus_germany.octopus_germany.asyncio.sleep",
                new=AsyncMock(),
            ),
        ):
            assert await validate_credentials(
                Mock(), "test@example.com", "test-password"
            ) == (False, "login_failed", None)

    asyncio.run(exercise())


def test_credential_validation_keeps_legacy_account_query_fallback() -> None:
    """A rejected primary account query can still use the compatible query."""

    async def exercise() -> None:
        accounts = [{"number": "A-EXAMPLE"}]
        client = Mock(
            execute_async=AsyncMock(
                side_effect=[
                    {
                        "data": {
                            "obtainKrakenToken": {
                                "token": "example-token",
                                "payload": {
                                    "exp": (
                                        datetime.now(UTC) + timedelta(hours=2)
                                    ).timestamp()
                                },
                            }
                        }
                    },
                    {"errors": [{"message": "Unsupported field"}]},
                    {
                        "data": {"viewer": {"accounts": accounts}},
                        "errors": [{"message": "Optional field unavailable"}],
                    },
                ]
            )
        )
        with patch(
            "custom_components.octopus_germany.octopus_germany.GraphqlClient",
            return_value=client,
        ):
            assert await validate_credentials(
                Mock(), "test@example.com", "test-password"
            ) == (True, None, accounts[0])

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("discovery_responses", "expected_error"),
    [
        ([ClientConnectionError("offline")], "cannot_connect"),
        ([TimeoutError()], "cannot_connect"),
        ([{"errors": []}, {"errors": [{"message": "API error"}]}], "unknown"),
        ([{"data": {}}, None], "unknown"),
        (
            [
                {"data": {"viewer": {"accounts": []}}},
                {"data": {"viewer": {"accounts": []}}},
            ],
            "no_accounts",
        ),
    ],
)
def test_credential_validation_distinguishes_account_discovery_failures(
    discovery_responses: list, expected_error: str
) -> None:
    """Do not mistake connection errors or invalid API responses for no accounts."""

    async def exercise() -> None:
        login_response = {
            "data": {
                "obtainKrakenToken": {
                    "token": "example-token",
                    "payload": {
                        "exp": (datetime.now(UTC) + timedelta(hours=2)).timestamp()
                    },
                }
            }
        }
        client = Mock(
            execute_async=AsyncMock(side_effect=[login_response, *discovery_responses])
        )
        with patch(
            "custom_components.octopus_germany.octopus_germany.GraphqlClient",
            return_value=client,
        ):
            assert await validate_credentials(
                Mock(), "test@example.com", "test-password"
            ) == (False, expected_error, None)

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("accounts", "expected"),
    [
        (
            [{"number": "A-CLOSED", "status": "DORMANT"}],
            (False, "no_active_accounts", None),
        ),
        (
            [{"number": "A-CLOSED", "status": "VOID"}],
            (False, "no_active_accounts", None),
        ),
        (
            [
                {"number": "A-CLOSED", "status": "WITHDRAWN"},
                {"number": "A-ACTIVE", "status": "ACTIVE"},
            ],
            (True, None, {"number": "A-ACTIVE", "status": "ACTIVE"}),
        ),
        (
            [{"number": "A-LEGACY"}],
            (True, None, {"number": "A-LEGACY"}),
        ),
    ],
)
def test_credentials_require_an_account_usable_for_setup(
    accounts: list[dict], expected: tuple
) -> None:
    """Apply setup's account status filtering while retaining legacy responses."""

    async def exercise() -> None:
        api = Mock(
            login=AsyncMock(return_value=True),
            fetch_accounts_with_initial_data=AsyncMock(return_value=accounts),
        )
        with patch(
            "custom_components.octopus_germany.config_flow.OctopusGermany",
            return_value=api,
        ):
            assert (
                await validate_credentials(Mock(), "test@example.com", "sample")
                == expected
            )

    asyncio.run(exercise())


def test_user_flow_recovers_when_an_account_becomes_active(tmp_path: Path) -> None:
    """A real credential check prevents setup until a usable account appears."""

    async def exercise() -> None:
        api = Mock(
            login=AsyncMock(return_value=True),
            fetch_accounts_with_initial_data=AsyncMock(
                side_effect=[
                    [{"number": "A-EXAMPLE", "status": "DORMANT"}],
                    [{"number": "A-EXAMPLE", "status": "ACTIVE"}],
                ]
            ),
        )
        credentials = {"email": "test@example.com", "password": "sample"}
        with patch(
            "custom_components.octopus_germany.config_flow.OctopusGermany",
            return_value=api,
        ):
            async with config_flow_hass(tmp_path) as hass:
                flows = hass.config_entries.flow
                form = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
                result = await flows.async_configure(form["flow_id"], dict(credentials))
                assert result.get("type") is FlowResultType.FORM
                assert result.get("errors") == {"base": "no_active_accounts"}
                assert not hass.config_entries.async_entries(DOMAIN)
                result = await flows.async_configure(form["flow_id"], dict(credentials))
                assert result.get("type") is FlowResultType.CREATE_ENTRY
                entry = result.get("result")
                assert entry is not None
                assert entry.unique_id == credentials["email"]
                assert entry.data["account_data"]["status"] == "ACTIVE"

    asyncio.run(exercise())


def test_unexpected_credential_failure_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Unexpected failures must be logged and shown as an unknown error."""

    async def exercise() -> None:
        api = Mock(login=AsyncMock(side_effect=ValueError("unexpected failure")))
        with patch(
            "custom_components.octopus_germany.config_flow.OctopusGermany",
            return_value=api,
        ):
            assert await validate_credentials(Mock(), "test@example.com", "sample") == (
                False,
                "unknown",
                None,
            )
            assert "Unexpected error while validating credentials" in caplog.text

    asyncio.run(exercise())


def test_credential_failure_messages_are_available_in_both_flows() -> None:
    """All validation errors are translated for setup and options."""
    root = Path(__file__).resolve().parents[1] / "custom_components/octopus_germany"
    for path in (
        root / "strings.json",
        root / "translations/en.json",
        root / "translations/de.json",
    ):
        translations = json.loads(path.read_text(encoding="utf-8"))
        for flow in ("config", "options"):
            assert {
                "already_configured",
                "cannot_connect",
                "login_failed",
                "no_accounts",
                "no_active_accounts",
                "unknown",
            } <= set(translations[flow]["error"])


def test_credential_forms_use_email_and_password_selectors() -> None:
    """Setup, reconfiguration, and options retain string inputs and mask passwords."""

    async def exercise() -> None:
        entry = Mock(
            data={"email": "test@example.com"},
            options={},
            entry_id="test-entry",
        )
        hass = Mock()
        hass.config_entries.async_get_entry.return_value = entry
        hass.config_entries.async_get_known_entry.return_value = entry
        flow = OctopusGermanyConfigFlow()
        flow.hass = hass
        flow.context = {"source": "user"}
        flow.flow_id = "test-flow"
        user = await flow.async_step_user()
        flow.context = {"source": "reconfigure", "entry_id": "test-entry"}
        reconfigure = await flow.async_step_reconfigure()

        options_flow = OctopusGermanyOptionsFlow()
        options_flow.hass = hass
        options_flow.handler = "test-entry"
        options_flow.flow_id = "options-flow"
        options = await options_flow.async_step_init()

        for result in (user, reconfigure, options):
            schema = result.get("data_schema")
            assert schema is not None
            fields = {key.schema: value for key, value in schema.schema.items()}
            assert isinstance(fields["email"], TextSelector)
            assert fields["email"].config["type"] == "email"
            assert isinstance(fields["password"], TextSelector)
            assert fields["password"].config["type"] == "password"
            credentials = {"email": "test@example.com", "password": "sample"}
            assert schema(credentials)["password"] == credentials["password"]

    asyncio.run(exercise())


def test_flow_fields_have_translated_descriptions() -> None:
    """Each setup and options field has guidance in all supported languages."""
    root = Path(__file__).resolve().parents[1] / "custom_components/octopus_germany"
    for path in (
        root / "strings.json",
        root / "translations/en.json",
        root / "translations/de.json",
    ):
        translations = json.loads(path.read_text(encoding="utf-8"))
        for flow, step in (
            ("config", "user"),
            ("config", "reconfigure"),
            ("options", "init"),
        ):
            content = translations[flow]["step"][step]
            assert set(content["data"]) == set(content["data_description"])
            assert all(content["data_description"].values())


def test_options_device_check_links_use_description_placeholders() -> None:
    """Keep translated links valid without embedding URLs in translations."""

    async def exercise() -> dict[str, str]:
        entry = Mock(
            data={"email": "test@example.com"},
            options={},
            entry_id="test-entry",
        )
        hass = Mock()
        hass.config_entries.async_get_known_entry.return_value = entry
        flow = OctopusGermanyOptionsFlow()
        flow.hass = hass
        flow.handler = "test-entry"
        flow.flow_id = "options-flow"
        result = await flow.async_step_init()
        placeholders = result["description_placeholders"]
        assert placeholders is not None
        return placeholders

    placeholders = asyncio.run(exercise())
    assert placeholders == {
        "device_issue_url": (
            "https://github.com/thecem/octopus_germany/issues/new"
            "?template=device_capabilities.yml"
        ),
        "device_docs_url": "https://github.com/thecem/octopus_germany#readme",
    }

    root = Path(__file__).resolve().parents[1] / "custom_components/octopus_germany"
    for path in (
        root / "strings.json",
        root / "translations/en.json",
        root / "translations/de.json",
    ):
        translations = json.loads(path.read_text(encoding="utf-8"))
        description = translations["options"]["step"]["init"]["description"]
        assert "https://" not in description
        assert "http://" not in description
        assert "]({device_issue_url})" in description
        assert "]({device_docs_url})" in description
        rendered = description.format(**placeholders)
        for url in placeholders.values():
            assert f"]({url})" in rendered


@pytest.mark.parametrize(
    "error",
    ["cannot_connect", "login_failed", "no_accounts", "no_active_accounts", "unknown"],
)
@pytest.mark.parametrize("flow_kind", ["user", "reconfigure", "options"])
def test_real_flow_recovers_from_credential_errors(  # noqa: PLR0915
    tmp_path: Path, flow_kind: str, error: str
) -> None:
    """A failed credential check can be retried in each Home Assistant flow."""

    async def exercise() -> None:  # noqa: PLR0915
        credentials = {"email": "test@example.com", "password": "sample"}
        new_credentials = {"email": "test@example.com", "password": "new-sample"}
        account = {"number": "A-EXAMPLE"}
        options = {
            "update_interval": 15,
            "intelligent_update_interval": 5,
            "export_download_link_validity_hours": 48,
        }
        with patch(
            "custom_components.octopus_germany.config_flow.validate_credentials",
            new=AsyncMock(return_value=(True, None, account)),
        ) as validate:
            async with config_flow_hass(tmp_path) as hass:
                manager = hass.config_entries.flow
                entry = None
                if flow_kind != "user":
                    initial = await manager.async_init(
                        DOMAIN, context={"source": SOURCE_USER}
                    )
                    created = await manager.async_configure(
                        initial["flow_id"], dict(credentials)
                    )
                    entry = created.get("result")
                    assert entry is not None
                    assert entry.unique_id == credentials["email"]
                    original_data = dict(entry.data)

                if flow_kind == "user":
                    result = await manager.async_init(
                        DOMAIN, context={"source": SOURCE_USER}
                    )
                    submitted = dict(new_credentials)
                elif flow_kind == "reconfigure":
                    assert entry is not None
                    result = await manager.async_init(
                        DOMAIN,
                        context={
                            "source": SOURCE_RECONFIGURE,
                            "entry_id": entry.entry_id,
                        },
                    )
                    submitted = dict(new_credentials)
                else:
                    assert entry is not None
                    manager = hass.config_entries.options
                    result = await manager.async_init(entry.entry_id)
                    submitted = new_credentials | options

                assert result.get("type") is FlowResultType.FORM
                flow_id = result["flow_id"]
                validate.return_value = (False, error, None)
                failed = await manager.async_configure(flow_id, submitted)
                assert failed.get("type") is FlowResultType.FORM
                assert failed.get("errors") == {"base": error}
                if entry is not None:
                    assert dict(entry.data) == original_data
                    assert not entry.options

                updated_account = {"number": "A-UPDATED"}
                validate.return_value = (True, None, updated_account)
                result = await manager.async_configure(flow_id, submitted)
                if flow_kind == "user":
                    assert result.get("type") is FlowResultType.CREATE_ENTRY
                    entry = result.get("result")
                elif flow_kind == "reconfigure":
                    assert result.get("type") is FlowResultType.ABORT
                    assert result.get("reason") == "reconfigure_successful"
                else:
                    assert result.get("type") is FlowResultType.CREATE_ENTRY

                assert entry is not None
                assert entry.unique_id == credentials["email"]
                assert entry.data["account_data"] == updated_account
                assert entry.data["password"] == submitted["password"]
                if flow_kind == "options":
                    assert dict(entry.options) == options

    asyncio.run(exercise())


def test_real_user_flow_rejects_duplicate_entry(tmp_path: Path) -> None:
    """A duplicate setup never replaces the existing entry."""

    async def exercise() -> None:
        credentials = {"email": "test@example.com", "password": "sample"}
        with patch(
            "custom_components.octopus_germany.config_flow.validate_credentials",
            new=AsyncMock(return_value=(True, None, {"number": "A-EXAMPLE"})),
        ):
            async with config_flow_hass(tmp_path) as hass:
                manager = hass.config_entries.flow
                initial = await manager.async_init(
                    DOMAIN, context={"source": SOURCE_USER}
                )
                created = await manager.async_configure(
                    initial["flow_id"], dict(credentials)
                )
                entry = created.get("result")
                assert entry is not None
                assert entry.unique_id == credentials["email"]

                duplicate = await manager.async_init(
                    DOMAIN, context={"source": SOURCE_USER}
                )
                result = await manager.async_configure(
                    duplicate["flow_id"], credentials
                )
                assert result.get("type") is FlowResultType.ABORT
                assert result.get("reason") == "already_configured"
                assert hass.config_entries.async_entries(DOMAIN) == [entry]

    asyncio.run(exercise())


@pytest.mark.parametrize("entry_id", [None, "missing-entry"])
def test_reconfigure_without_matching_entry_aborts(entry_id: str | None) -> None:
    """Do not show credentials or modify an entry when none can be resolved."""

    async def exercise() -> None:
        hass = Mock()
        hass.config_entries.async_entries.return_value = []
        hass.config_entries.async_get_entry.return_value = None
        flow = OctopusGermanyConfigFlow()
        flow.hass = hass
        flow.flow_id = "reconfigure-test"
        flow.context = {"source": SOURCE_RECONFIGURE}
        if entry_id is not None:
            flow.context["entry_id"] = entry_id
        result = await flow.async_step_reconfigure()
        assert result.get("type") is FlowResultType.ABORT
        assert result.get("reason") == "reconfigure_failed"

    asyncio.run(exercise())


def test_reconfigure_legacy_context_uses_existing_entry() -> None:
    """Retain the legacy fallback when the context omits the entry ID."""

    async def exercise() -> None:
        hass = Mock()
        hass.config_entries.async_entries.return_value = [
            Mock(data={"email": "test@example.com"})
        ]
        flow = OctopusGermanyConfigFlow()
        flow.hass = hass
        flow.flow_id = "reconfigure-test"
        flow.context = {"source": SOURCE_RECONFIGURE}
        result = await flow.async_step_reconfigure()
        assert result.get("type") is FlowResultType.FORM
        assert result.get("description_placeholders") == {
            "current_email": "test@example.com"
        }

    asyncio.run(exercise())


@pytest.mark.parametrize("flow_kind", ["reconfigure", "options"])
@pytest.mark.parametrize("conflict", ["current_email", "original_unique_id"])
def test_credential_change_rejects_another_entry(
    tmp_path: Path, flow_kind: str, conflict: str
) -> None:
    """Keep both entries unchanged on a conflict, then allow a retry."""

    async def exercise() -> None:
        account = {"number": "A-EXAMPLE"}
        first_credentials = {"email": "first@example.com", "password": "sample"}
        second_credentials = {"email": "second@example.com", "password": "sample"}
        new_email = "changed@example.com"
        options = {
            "update_interval": 15,
            "intelligent_update_interval": 5,
            "export_download_link_validity_hours": 48,
        }
        with patch(
            "custom_components.octopus_germany.config_flow.validate_credentials",
            new=AsyncMock(return_value=(True, None, account)),
        ):
            async with config_flow_hass(tmp_path) as hass:
                flows = hass.config_entries.flow
                entries = []
                for credentials in (first_credentials, second_credentials):
                    form = await flows.async_init(
                        DOMAIN, context={"source": SOURCE_USER}
                    )
                    result = await flows.async_configure(
                        form["flow_id"], dict(credentials)
                    )
                    entry = result.get("result")
                    assert entry is not None
                    entries.append(entry)
                first, second = entries

                form = await flows.async_init(
                    DOMAIN,
                    context={"source": SOURCE_RECONFIGURE, "entry_id": second.entry_id},
                )
                result = await flows.async_configure(
                    form["flow_id"], second_credentials | {"email": new_email}
                )
                assert result.get("reason") == "reconfigure_successful"
                assert second.unique_id == second_credentials["email"]

                if flow_kind == "reconfigure":
                    manager = flows
                    form = await manager.async_init(
                        DOMAIN,
                        context={
                            "source": SOURCE_RECONFIGURE,
                            "entry_id": first.entry_id,
                        },
                    )
                    submitted = dict(first_credentials)
                else:
                    manager = hass.config_entries.options
                    form = await manager.async_init(first.entry_id)
                    submitted = first_credentials | options

                submitted["email"] = (
                    new_email
                    if conflict == "current_email"
                    else second_credentials["email"]
                )
                first_before, second_before = dict(first.data), dict(second.data)
                result = await manager.async_configure(form["flow_id"], submitted)
                assert result.get("type") is FlowResultType.FORM
                assert result.get("errors") == {"email": "already_configured"}
                assert dict(first.data) == first_before
                assert dict(second.data) == second_before
                assert not first.options

                submitted["email"] = first_credentials["email"]
                result = await manager.async_configure(form["flow_id"], submitted)
                expected = (
                    FlowResultType.ABORT
                    if flow_kind == "reconfigure"
                    else FlowResultType.CREATE_ENTRY
                )
                assert result.get("type") is expected
                assert first.unique_id == first_credentials["email"]
                assert second.unique_id == second_credentials["email"]
                if flow_kind == "options":
                    assert dict(first.options) == options

    asyncio.run(exercise())


@pytest.mark.parametrize("flow_kind", ["reconfigure", "options"])
def test_user_flow_rejects_current_email_after_reconfiguration(
    tmp_path: Path, flow_kind: str
) -> None:
    """An entry's changed login remains protected despite its unchanged unique ID."""

    async def exercise() -> None:
        old = {"email": "old@example.com", "password": "sample"}
        changed = {"email": "new@example.com", "password": "sample"}
        with patch(
            "custom_components.octopus_germany.config_flow.validate_credentials",
            new=AsyncMock(return_value=(True, None, {"number": "A-EXAMPLE"})),
        ):
            async with config_flow_hass(tmp_path) as hass:
                flows = hass.config_entries.flow
                form = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
                result = await flows.async_configure(form["flow_id"], dict(old))
                entry = result.get("result")
                assert entry is not None
                if flow_kind == "reconfigure":
                    form = await flows.async_init(
                        DOMAIN,
                        context={
                            "source": SOURCE_RECONFIGURE,
                            "entry_id": entry.entry_id,
                        },
                    )
                    result = await flows.async_configure(form["flow_id"], dict(changed))
                    assert result.get("reason") == "reconfigure_successful"
                else:
                    options = hass.config_entries.options
                    form = await options.async_init(entry.entry_id)
                    result = await options.async_configure(
                        form["flow_id"],
                        changed
                        | {
                            "update_interval": 15,
                            "intelligent_update_interval": 5,
                            "export_download_link_validity_hours": 48,
                        },
                    )
                    assert result.get("type") is FlowResultType.CREATE_ENTRY
                assert entry.unique_id == old["email"]

                form = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
                result = await flows.async_configure(form["flow_id"], dict(changed))
                assert result.get("type") is FlowResultType.ABORT
                assert result.get("reason") == "already_configured"
                assert hass.config_entries.async_entries(DOMAIN) == [entry]

    asyncio.run(exercise())


def test_reconfigure_without_entry_id_rejects_ambiguous_entries() -> None:
    """Never select an arbitrary account when the flow has no entry ID."""

    async def exercise() -> None:
        hass = Mock()
        hass.config_entries.async_entries.return_value = [Mock(), Mock()]
        flow = OctopusGermanyConfigFlow()
        flow.hass = hass
        flow.flow_id = "reconfigure-test"
        flow.context = {"source": SOURCE_RECONFIGURE}
        result = await flow.async_step_reconfigure()
        assert result.get("type") is FlowResultType.ABORT
        assert result.get("reason") == "reconfigure_failed"

    asyncio.run(exercise())


@pytest.mark.parametrize("outcome", ["unavailable", "failed", "cancel", "confirm"])
def test_optional_device_check_flow(tmp_path: Path, outcome: str) -> None:
    """The check is opt-in, reviewable, and does not save before confirmation."""

    async def exercise() -> None:
        credentials = {"email": "test@example.com", "password": "sample"}
        options = {
            "update_interval": 15,
            "intelligent_update_interval": 5,
            "export_download_link_validity_hours": 48,
        }
        source = {
            "successful_accounts": 1,
            "failed_accounts": 0,
            "device_types": {},
            "available_fields": [],
        }
        report = {"version": 1, "kraken": source, "oe_backend": source}
        probe = AsyncMock(
            side_effect=DeviceProbeError() if outcome == "failed" else None,
            return_value=report,
        )
        with (
            patch(
                "custom_components.octopus_germany.config_flow.validate_credentials",
                new=AsyncMock(return_value=(True, None, {"number": "A-EXAMPLE"})),
            ),
            patch(
                "custom_components.octopus_germany.config_flow.async_probe_devices",
                new=probe,
            ),
        ):
            async with config_flow_hass(tmp_path) as hass:
                flows = hass.config_entries.flow
                form = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
                entry = (await flows.async_configure(form["flow_id"], credentials))[
                    "result"
                ]
                if outcome != "unavailable":
                    entry.runtime_data = Mock(api=Mock(), account_numbers=["A-EXAMPLE"])
                manager = hass.config_entries.options
                form = await manager.async_init(entry.entry_id)
                initial_fields = {key.schema for key in form["data_schema"].schema}
                assert DEVICE_PROBE_REQUEST in initial_fields
                assert DEVICE_PROBE_REMOVE not in initial_fields
                result = await manager.async_configure(
                    form["flow_id"],
                    credentials | options | {DEVICE_PROBE_REQUEST: True},
                )
                assert result["type"] is FlowResultType.FORM
                assert not entry.options
                if outcome in {"unavailable", "failed"}:
                    assert result["errors"] == {
                        "base": (
                            "device_check_unavailable"
                            if outcome == "unavailable"
                            else "device_check_failed"
                        )
                    }
                    return

                assert result["step_id"] == "device_report"
                assert (
                    json.loads(result["description_placeholders"]["report"]) == report
                )
                if outcome == "cancel":
                    manager.async_abort(form["flow_id"])
                    assert not entry.options
                    return
                result = await manager.async_configure(form["flow_id"], {})
                assert result["type"] is FlowResultType.CREATE_ENTRY
                assert entry.options[DEVICE_PROBE_OPTION] == report

                form = await manager.async_init(entry.entry_id)
                saved_fields = {key.schema for key in form["data_schema"].schema}
                assert DEVICE_PROBE_REMOVE in saved_fields
                await manager.async_configure(form["flow_id"], credentials | options)
                assert entry.options[DEVICE_PROBE_OPTION] == report
                assert probe.await_count == 1

                form = await manager.async_init(entry.entry_id)
                result = await manager.async_configure(
                    form["flow_id"],
                    credentials
                    | options
                    | {DEVICE_PROBE_REQUEST: True, DEVICE_PROBE_REMOVE: True},
                )
                assert result["errors"] == {"base": "device_check_conflict"}
                assert entry.options[DEVICE_PROBE_OPTION] == report
                result = await manager.async_configure(
                    form["flow_id"],
                    credentials | options | {DEVICE_PROBE_REMOVE: True},
                )
                assert result["type"] is FlowResultType.CREATE_ENTRY
                assert DEVICE_PROBE_OPTION not in entry.options

    asyncio.run(exercise())


@pytest.mark.parametrize("language", ["en", "de"])
def test_device_check_has_localized_labels_and_descriptions(language: str) -> None:
    """Home Assistant can resolve each option label and its helper text."""
    path = (
        Path(__file__).parents[1]
        / "custom_components"
        / DOMAIN
        / "translations"
        / f"{language}.json"
    )
    translations = json.loads(path.read_text(encoding="utf-8"))
    resources = recursive_flatten("", translations["options"]["step"]["init"])
    for key in (DEVICE_PROBE_REQUEST, DEVICE_PROBE_REMOVE):
        assert resources[f"data.{key}"] != key
        assert resources[f"data_description.{key}"]
    assert ("dokumentation" if language == "de" else "documentation") in resources[
        f"data_description.{DEVICE_PROBE_REQUEST}"
    ].lower()
    assert "{device_docs_url}" in resources["description"]
