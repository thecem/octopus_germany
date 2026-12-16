"""Public lifecycle facade for the Octopus Germany integration."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .file_exports import async_register_export_download_view
from .lifecycle import (
    _async_fetch_account_data,
    _async_update_options,
    async_remove_config_entry_device,
    async_setup_entry,
    async_unload_entry,
)
from .services import async_setup_services

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:  # noqa: ARG001
    """Register actions and restore export download links."""
    async_setup_services(hass)
    await async_register_export_download_view(hass)
    return True


__all__ = [
    "_async_fetch_account_data",
    "_async_update_options",
    "async_remove_config_entry_device",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
]
