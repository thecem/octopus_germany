"""Shared entity base for the Octopus Germany integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import OctopusDataCoordinator


def get_account_device_info(account_number: str) -> DeviceInfo:
    """Return the service device shared by an account's entities."""
    return DeviceInfo(
        identifiers={(DOMAIN, account_number)},
        name=f"Octopus Energy Germany ({account_number})",
        manufacturer="Octopus Energy Germany",
        configuration_url="https://my.octopusenergy.de/",
        entry_type=DeviceEntryType.SERVICE,
    )


class OctopusEntity(CoordinatorEntity[OctopusDataCoordinator]):
    """Base entity for coordinator-backed Octopus entities."""

    _attr_has_entity_name = True
