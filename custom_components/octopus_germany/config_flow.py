"""Config flow for Octopus Germany integration."""

import json
import logging
from typing import TYPE_CHECKING

import probatio as vol
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api.accounts import AccountDiscoveryError
from .api.device_probe import (
    DEVICE_PROBE_OPTION,
    DEVICE_PROBE_REMOVE,
    DEVICE_PROBE_REQUEST,
    DeviceProbeError,
    async_probe_devices,
)
from .const import (
    CONF_EMAIL,
    CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS,
    CONF_INTELLIGENT_UPDATE_INTERVAL,
    CONF_PASSWORD,
    CONF_UPDATE_INTERVAL,
    DEFAULT_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
    DOMAIN,
    INTELLIGENT_UPDATE_INTERVAL,
    MAX_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
    MIN_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
    UPDATE_INTERVAL,
)
from .models import filter_active_accounts
from .octopus_germany import OctopusGermany

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry, ConfigFlowResult
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

_EMAIL_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL))
_PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _email_used_by_other_entry(
    hass: HomeAssistant, email: str, current_entry_id: str | None = None
) -> bool:
    """Check current emails and reserved unique IDs without changing existing IDs."""
    return any(
        entry.entry_id != current_entry_id
        and (entry.data.get(CONF_EMAIL) == email or entry.unique_id == email)
        for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False)
    )


def build_options_schema(
    current_email: str,
    current_interval: object,
    current_intelligent_interval: object,
    current_download_token_ttl_hours: object = DEFAULT_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
    *,
    has_device_report: bool = False,
) -> vol.Schema:
    """Build the options schema with backwards-compatible defaults."""
    fields = {
        vol.Required(CONF_EMAIL, default=current_email): _EMAIL_SELECTOR,
        vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
        vol.Required(
            CONF_UPDATE_INTERVAL,
            default=current_interval,
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
        vol.Required(
            CONF_INTELLIGENT_UPDATE_INTERVAL,
            default=current_intelligent_interval,
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
        vol.Required(
            CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS,
            default=current_download_token_ttl_hours,
        ): vol.All(
            vol.Coerce(int),
            vol.Range(
                min=MIN_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
                max=MAX_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
            ),
        ),
        vol.Optional(DEVICE_PROBE_REQUEST, default=False): bool,
    }
    if has_device_report:
        fields[vol.Optional(DEVICE_PROBE_REMOVE, default=False)] = bool
    return vol.Schema(fields)


async def validate_credentials(
    hass: HomeAssistant,  # noqa: ARG001
    email: str,
    password: str,
) -> tuple[bool, str | None, dict | None]:
    """Validate the user credentials by attempting API login."""
    octopus_api = OctopusGermany(email, password, temporary=True)
    try:
        login_success = await octopus_api.login()

        if not login_success:
            return False, octopus_api.last_login_error or "login_failed", None

        accounts = await octopus_api.fetch_accounts_with_initial_data()
        active_accounts = filter_active_accounts(accounts)

    except ClientError, TimeoutError:
        _LOGGER.warning("Unable to connect while validating credentials")
        return False, "cannot_connect", None
    except AccountDiscoveryError as err:
        _LOGGER.warning("Unable to discover accounts: %s", err)
        return False, "unknown", None
    except Exception:
        _LOGGER.exception("Unexpected error while validating credentials")
        return False, "unknown", None

    if not active_accounts:
        return False, "no_active_accounts" if accounts else "no_accounts", None
    return True, None, dict(active_accounts[0])


class OctopusGermanyConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Octopus Germany."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(
        config_entry: ConfigEntry,  # noqa: ARG004
    ) -> OctopusGermanyOptionsFlow:
        """Get the options flow for this handler."""
        return OctopusGermanyOptionsFlow()

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]

            valid, error, account_data = await validate_credentials(
                self.hass, email, password
            )

            if valid:
                await self.async_set_unique_id(email)
                self._abort_if_unique_id_configured()
                if _email_used_by_other_entry(self.hass, email):
                    return self.async_abort(reason="already_configured")

                # Store the complete account data in user_input
                user_input["account_data"] = account_data
                return self.async_create_entry(
                    title=f"Octopus Germany ({email})", data=user_input
                )

            if error:
                errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL): _EMAIL_SELECTOR,
                    vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of the integration."""
        errors = {}

        # Get the entry from the context
        entry_id = self.context.get("entry_id")
        if not entry_id:
            # Only the sole entry can be resolved without an entry ID.
            entries = self.hass.config_entries.async_entries(DOMAIN)
            if len(entries) != 1:
                return self.async_abort(reason="reconfigure_failed")
            reconfigure_entry = entries[0]
        else:
            reconfigure_entry = self.hass.config_entries.async_get_entry(entry_id)
            if reconfigure_entry is None:
                return self.async_abort(reason="reconfigure_failed")

        if user_input is not None:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]

            # Validate the new credentials
            valid, error, account_data = await validate_credentials(
                self.hass, email, password
            )

            if valid and _email_used_by_other_entry(
                self.hass, email, reconfigure_entry.entry_id
            ):
                errors[CONF_EMAIL] = "already_configured"
            elif valid:
                # Update the config entry with new credentials
                new_data = {
                    **reconfigure_entry.data,
                    CONF_EMAIL: email,
                    CONF_PASSWORD: password,
                }
                if account_data:
                    new_data["account_data"] = account_data

                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data=new_data,
                    title=f"Octopus Germany ({email})",
                    reason="reconfigure_successful",
                )

            elif error:
                errors["base"] = error

        # Pre-populate with current credentials
        current_email = reconfigure_entry.data.get(CONF_EMAIL, "")

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL, default=current_email): _EMAIL_SELECTOR,
                    vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
            description_placeholders={
                "current_email": current_email,
            },
        )


class OctopusGermanyOptionsFlow(config_entries.OptionsFlow):
    """Handle an options flow for Octopus Germany."""

    _pending_entry_data: dict
    _pending_options: dict
    _pending_title: str

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Manage the options."""
        errors = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]

            # Validate the new credentials
            valid, error, account_data = await validate_credentials(
                self.hass, email, password
            )

            if valid and _email_used_by_other_entry(
                self.hass, email, self.config_entry.entry_id
            ):
                errors[CONF_EMAIL] = "already_configured"
            elif valid:
                # Update the config entry with new credentials
                new_data = {
                    **self.config_entry.data,
                    CONF_EMAIL: email,
                    CONF_PASSWORD: password,
                }
                if account_data:
                    new_data["account_data"] = account_data

                options = {
                    CONF_UPDATE_INTERVAL: user_input[CONF_UPDATE_INTERVAL],
                    CONF_INTELLIGENT_UPDATE_INTERVAL: user_input[
                        CONF_INTELLIGENT_UPDATE_INTERVAL
                    ],
                    CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS: user_input[
                        CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS
                    ],
                }
                remove_report = user_input.get(DEVICE_PROBE_REMOVE, False)
                check_devices = user_input.get(DEVICE_PROBE_REQUEST, False)
                if (
                    DEVICE_PROBE_OPTION in self.config_entry.options
                    and not remove_report
                ):
                    options[DEVICE_PROBE_OPTION] = self.config_entry.options[
                        DEVICE_PROBE_OPTION
                    ]
                if remove_report and check_devices:
                    errors["base"] = "device_check_conflict"
                elif check_devices:
                    check_error = await self._async_prepare_device_report(
                        new_data, options, email
                    )
                    if check_error:
                        errors["base"] = check_error
                    else:
                        return await self.async_step_device_report()
                else:
                    self.hass.config_entries.async_update_entry(
                        self.config_entry,
                        data=new_data,
                        title=f"Octopus Germany ({email})",
                    )
                    return self.async_create_entry(title="", data=options)

            elif error:
                errors["base"] = error

        # Pre-populate with current credentials
        current_email = self.config_entry.data.get(CONF_EMAIL, "")
        current_interval = self.config_entry.options.get(
            CONF_UPDATE_INTERVAL,
            self.config_entry.data.get(CONF_UPDATE_INTERVAL, UPDATE_INTERVAL),
        )
        current_intelligent_interval = self.config_entry.options.get(
            CONF_INTELLIGENT_UPDATE_INTERVAL,
            self.config_entry.data.get(
                CONF_INTELLIGENT_UPDATE_INTERVAL, INTELLIGENT_UPDATE_INTERVAL
            ),
        )
        current_download_token_ttl_hours = self.config_entry.options.get(
            CONF_EXPORT_DOWNLOAD_LINK_VALIDITY_HOURS,
            DEFAULT_EXPORT_DOWNLOAD_TOKEN_TTL_HOURS,
        )

        return self.async_show_form(
            step_id="init",
            data_schema=build_options_schema(
                current_email,
                current_interval,
                current_intelligent_interval,
                current_download_token_ttl_hours,
                has_device_report=DEVICE_PROBE_OPTION in self.config_entry.options,
            ),
            errors=errors,
            description_placeholders={
                "device_issue_url": (
                    "https://github.com/thecem/octopus_germany/issues/new"
                    "?template=device_capabilities.yml"
                ),
                "device_docs_url": "https://github.com/thecem/octopus_germany#readme",
            },
        )

    async def _async_prepare_device_report(
        self, new_data: dict, options: dict, email: str
    ) -> str | None:
        """Check the loaded accounts without saving options before confirmation."""
        runtime = getattr(self.config_entry, "runtime_data", None)
        if runtime is None:
            return "device_check_unavailable"
        try:
            report = await async_probe_devices(runtime.api, runtime.account_numbers)
        except DeviceProbeError:
            return "device_check_failed"
        self._pending_entry_data = new_data
        self._pending_title = f"Octopus Germany ({email})"
        self._pending_options = {**options, DEVICE_PROBE_OPTION: report}
        return None

    async def async_step_device_report(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        """Show the anonymous report and save it only after confirmation."""
        if user_input is not None:
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data=self._pending_entry_data,
                title=self._pending_title,
            )
            return self.async_create_entry(title="", data=self._pending_options)
        return self.async_show_form(
            step_id="device_report",
            data_schema=vol.Schema({}),
            description_placeholders={
                "report": json.dumps(
                    self._pending_options[DEVICE_PROBE_OPTION],
                    indent=2,
                    sort_keys=True,
                )
            },
        )
