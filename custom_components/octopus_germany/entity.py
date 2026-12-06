"""Shared entity base for the Octopus Germany integration."""

from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import OctopusDataCoordinator


class OctopusEntity(CoordinatorEntity[OctopusDataCoordinator]):
    """Base entity for coordinator-backed Octopus entities."""

    _attr_has_entity_name = True
