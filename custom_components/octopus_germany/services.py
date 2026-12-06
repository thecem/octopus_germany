"""Service handlers for the Octopus Germany integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register actions independently of individual config entries."""
    from .service_handlers import (  # noqa: PLC0415
        SERVICE_SET_DEVICE_PREFERENCES,
        create_service_handlers,
    )

    for service, handler in create_service_handlers(hass).items():
        if service == SERVICE_SET_DEVICE_PREFERENCES:
            hass.services.async_register(DOMAIN, service, handler)
        else:
            hass.services.async_register(
                DOMAIN, service, handler, supports_response=SupportsResponse.ONLY
            )

    async def handle_refresh(call: ServiceCall) -> None:
        await async_handle_refresh_intelligent_data(hass, call)

    hass.services.async_register(DOMAIN, "refresh_intelligent_data", handle_refresh)


async def async_request_intelligent_refresh(
    hass: HomeAssistant, account_number: str | None = None
) -> int:
    """Refresh Intelligent coordinators, optionally limited to an account."""
    refreshed = 0
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        entry_data = entry.runtime_data
        if account_number and account_number not in entry_data.account_numbers:
            continue
        intelligent = entry_data.intelligent_coordinator
        if intelligent is not None:
            await intelligent.async_request_refresh()
            refreshed += 1
    return refreshed


async def async_handle_refresh_intelligent_data(
    hass: HomeAssistant, _call: Any
) -> None:
    """Request an immediate refresh of available Intelligent data."""
    if not hass.config_entries.async_loaded_entries(DOMAIN):
        msg = "No Octopus Germany entry is loaded"
        raise ServiceValidationError(msg)
    await async_request_intelligent_refresh(hass)
