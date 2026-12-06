"""Runtime data belonging to an Octopus Germany config entry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry

if TYPE_CHECKING:
    from .coordinator import OctopusDataCoordinator
    from .models import TariffCapabilities
    from .octopus_germany import OctopusGermany
    from .statistics import StatisticsReconciler


@dataclass(slots=True)
class OctopusRuntimeData:
    """Keep clients and coordinators scoped to their config entry."""

    api: OctopusGermany
    coordinator: OctopusDataCoordinator
    intelligent_coordinator: OctopusDataCoordinator | None
    statistics_reconciler: StatisticsReconciler
    account_number: str | None
    account_numbers: list[str]
    capabilities_by_account: dict[str, TariffCapabilities]


type OctopusConfigEntry = ConfigEntry[OctopusRuntimeData]
