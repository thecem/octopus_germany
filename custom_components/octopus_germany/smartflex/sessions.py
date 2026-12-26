"""SmartFlex charging session sensor."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.util.dt import as_utc

from custom_components.octopus_germany.entity import (
    OctopusEntity,
    get_account_device_info,
)

if TYPE_CHECKING:
    from homeassistant.helpers.device_registry import DeviceInfo

    from custom_components.octopus_germany.coordinator import OctopusDataCoordinator


class OctopusSmartChargingSessionsSensor(OctopusEntity, SensorEntity):
    """Sensor exposing historical smart charging sessions for one device."""

    def _get_sessions(self) -> list[dict[str, Any]]:
        """Return the latest sessions for this device from coordinator data."""
        if not self.coordinator or not isinstance(self.coordinator.data, dict):
            return []
        account_data = self.coordinator.data.get(self._account_number, {})
        return [
            session
            for session in account_data.get("charging_sessions", []) or []
            if session.get("device_id") == self._device_id
            or (
                not session.get("device_id")
                and session.get("device_name") == self._device_name
            )
        ]

    @property
    def extra_state_attributes(self) -> dict:
        """Return the attributes for the smart charging sessions sensor."""
        sessions = self._get_sessions()
        current_month = datetime.now(UTC).strftime("%Y-%m")
        smart_sessions_sorted = sorted(
            sessions,
            key=lambda s: s.get("start") or "",
            reverse=True,
        )
        now = datetime.now(UTC)
        min_date = now - timedelta(days=730)
        sessions_list = []
        sessions_by_month = {}
        total_energy = 0.0
        for session in smart_sessions_sorted:
            start_str = session.get("start")
            try:
                start_dt = datetime.fromisoformat(start_str) if start_str else None
                if start_dt and start_dt.tzinfo is None:
                    start_dt = as_utc(start_dt)
            except TypeError, ValueError:
                start_dt = None
            if start_dt and start_dt < min_date:
                continue
            energy = session.get("energyAdded", {}) or {}
            energy_kwh = float(energy.get("value", 0) or 0)
            if energy_kwh == 0.0:
                continue
            cost = session.get("cost") or {}
            sessions_list.append(
                {
                    "start": session.get("start"),
                    "end": session.get("end"),
                    "energy_kwh": energy_kwh,
                    "cost_eur": cost.get("amount", 0) if cost else 0,
                    "device_name": session.get("device_name", "Unknown"),
                    "type": session.get("type", "UNKNOWN"),
                    "is_successful": session.get("is_successful", True),
                    "has_error": session.get("has_error", False),
                    "has_truncation": session.get("has_truncation", False),
                    "has_ended": session.get("has_ended", True),
                    "has_energy": session.get("has_energy", False),
                    "dispatches_utilized": session.get("dispatches_utilized", True),
                    "soc_final": session.get("soc_final"),
                    "error_cause": session.get("error_cause"),
                    "truncation_cause": session.get("truncation_cause"),
                }
            )
            # For monthly stats
            if start_dt:
                month_key = start_dt.strftime("%Y-%m")
                sessions_by_month.setdefault(month_key, []).append(session)
            total_energy += energy_kwh
        # Determine the full range of months from the earliest session to now
        current_month_count = len(sessions_by_month.get(current_month, []))
        current_month_qualified = current_month_count >= 5
        return {
            "smart_sessions_count": len(sessions_list),
            "total_energy_kwh": round(total_energy, 2),
            "current_month_count": current_month_count,
            "current_month_qualified": current_month_qualified,
            "recent_sessions": sessions_list,
        }

    def __init__(
        self,
        account_number: str,
        coordinator: OctopusDataCoordinator,
        device_name: str,
        device_id: str,
        sessions: list[dict[str, Any]],
    ) -> None:
        """Initialize the smart charging sessions sensor for a specific device."""
        super().__init__(coordinator)

        self._account_number = account_number
        self._device_name = device_name
        self._device_id = device_id
        self._attr_name = f"{device_name} Smart Charging Sessions"
        self._attr_unique_id = (
            f"octopus_{account_number}_{device_id}_smart_charging_sessions"
        )
        self._attr_icon = "mdi:ev-station"
        self._attr_state_class = SensorStateClass.MEASUREMENT

        # Keep the initial argument for compatibility.
        # Live session data comes from the coordinator.
        self._sessions = sessions or []

    @property
    def native_value(self) -> int:
        """Return the count of smart charging sessions in the current month."""
        sessions = self._get_sessions()
        current_month = datetime.now(UTC).strftime("%Y-%m")
        # Sort sessions by start date descending (most recent first)
        smart_sessions_sorted = sorted(
            sessions,
            key=lambda s: s.get("start") or "",
            reverse=True,
        )
        smart_sessions_current_month = []
        for session in smart_sessions_sorted:
            start_str = session.get("start")
            try:
                start_dt = datetime.fromisoformat(start_str) if start_str else None
                # Stelle sicher, dass start_dt offset-aware ist
                if start_dt and start_dt.tzinfo is None:
                    start_dt = as_utc(start_dt)
            except TypeError, ValueError:
                start_dt = None
            # min_date is only used in attributes.
            # Skip that filter in native_value.
            energy = session.get("energyAdded", {}) or {}
            energy_kwh = float(energy.get("value", 0) or 0)
            if energy_kwh == 0.0:
                continue
            # Only count sessions in the current month
            if start_dt and start_dt.strftime("%Y-%m") == current_month:
                smart_sessions_current_month.append(session)
        return len(smart_sessions_current_month)

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return (
            self.coordinator is not None
            and self.coordinator.last_update_success
            and isinstance(self.coordinator.data, dict)
            and self._account_number in self.coordinator.data
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return get_account_device_info(self._account_number)
