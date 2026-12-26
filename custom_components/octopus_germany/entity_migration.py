"""Migrate legacy device entity identities without changing their entity IDs."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .models import CoordinatorData

_LOGGER = logging.getLogger(__name__)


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
def migrate_legacy_device_entity_ids(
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

            # A name-based entry cannot be assigned safely to duplicate names.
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
                    if new_entity_id != legacy_entity.entity_id:
                        _LOGGER.warning(
                            "Keeping both %s and %s because either entity ID may be "
                            "in use; review the duplicate entries manually",
                            legacy_entity.entity_id,
                            new_entity_id,
                        )
                    continue
                entity_registry.async_update_entity(
                    legacy_entity.entity_id, new_unique_id=new_unique_id
                )
                migrated += 1

    if migrated:
        _LOGGER.info("Migrated %d device entity identities to stable UUIDs", migrated)
