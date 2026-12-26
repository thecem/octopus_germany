"""Validate and arrange interval measurements for cost report exports."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

_INTERVAL = timedelta(minutes=15)
_ZERO = Decimal(0)
_LOGGER = logging.getLogger(__name__)


def measurement_range_bounds(
    start_date: date, end_date: date, timezone: str
) -> tuple[str, str]:
    """Return an inclusive local-date range as exclusive UTC instants."""
    local_timezone = ZoneInfo(timezone)
    start_at = datetime.combine(start_date, time.min, tzinfo=local_timezone)
    end_at = datetime.combine(
        end_date + timedelta(days=1), time.min, tzinfo=local_timezone
    )
    return start_at.astimezone(UTC).isoformat(), end_at.astimezone(UTC).isoformat()


def group_readings_by_local_date(
    readings: list[dict[str, Any]], timezone: str
) -> dict[str, list[dict[str, Any]]]:
    """Group interval readings by their local start date."""
    local_timezone = ZoneInfo(timezone)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for reading in readings:
        start_time = reading.get("start_time")
        if not start_time:
            continue
        try:
            local_date = (
                datetime.fromisoformat(start_time).astimezone(local_timezone).date()
            )
        except TypeError, ValueError:
            _LOGGER.warning("Ignoring measurement with invalid start time")
            continue
        grouped.setdefault(local_date.isoformat(), []).append(reading)
    return grouped


def summarize_measurement_metadata(readings: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize meter-assignment and quality metadata without altering readings."""

    def distinct_values(field: str) -> list[str]:
        return sorted(
            {str(reading[field]) for reading in readings if reading.get(field)}
        )

    return {
        "measurement_count": len(readings),
        "sources": distinct_values("source"),
        "reading_qualities": distinct_values("reading_quality"),
        "reading_frequencies": distinct_values("reading_frequency"),
        "device_ids": distinct_values("device_id"),
        "register_ids": distinct_values("register_id"),
        "missing_device_id_count": sum(
            not reading.get("device_id") for reading in readings
        ),
        "missing_register_id_count": sum(
            not reading.get("register_id") for reading in readings
        ),
    }


def _parse_reading(
    reading: dict[str, Any], expected: set[datetime]
) -> tuple[datetime, Decimal]:
    """Require an expected UTC slot and a finite nonnegative quarter-hour value."""
    at = datetime.fromisoformat(reading["start_time"])
    at = at.replace(tzinfo=UTC) if at.tzinfo is None else at
    at = at.astimezone(UTC)
    quantity = Decimal(str(reading["value"]))
    if not quantity.is_finite() or quantity < 0 or at not in expected:
        msg = "Invalid quarter-hour measurement"
        raise ValueError(msg)
    if reading.get("end_time"):
        until = datetime.fromisoformat(reading["end_time"])
        until = until.replace(tzinfo=UTC) if until.tzinfo is None else until
        if until.astimezone(UTC) - at != _INTERVAL:
            msg = "Measurement duration is not fifteen minutes"
            raise ValueError(msg)
    return at, quantity


def prepare_package_readings(
    readings_by_date: dict[str, list[dict[str, Any]]],
    start_date: date,
    end_date: date,
    timezone: str,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """Validate coverage against UTC slots, preserving missing values as missing."""
    zone = ZoneInfo(timezone)
    result: dict[str, list[dict[str, Any]]] = {}
    issues: dict[str, str] = {}
    day = start_date
    while day <= end_date:
        key = day.isoformat()
        start = datetime.combine(day, time.min, zone).astimezone(UTC)
        end = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(UTC)
        expected = []
        instant = start
        while instant < end:
            expected.append(instant)
            instant += _INTERVAL
        indexed: dict[datetime, dict[str, Any]] = {}
        errors = []
        expected_set = set(expected)
        for reading in readings_by_date.get(key, []):
            try:
                at, quantity = _parse_reading(reading, expected_set)
            except KeyError, TypeError, ValueError, InvalidOperation:
                errors.append("invalid reading")
                continue
            if at in indexed:
                errors.append("duplicate reading")
                continue
            indexed[at] = {**reading, "value": quantity}
        missing = len(expected) - len(indexed)
        if missing:
            errors.append(f"{missing} of {len(expected)} intervals missing")
        if errors:
            issues[key] = "; ".join(sorted(set(errors)))
        result[key] = [
            {
                **indexed.get(at, {}),
                "start_time": at.isoformat(),
                # Select prices for missing slots without exporting a zero measurement.
                "value": indexed[at]["value"] if at in indexed else _ZERO,
                "reading_status": "OK" if at in indexed else "MISSING",
            }
            for at in expected
        ]
        day += timedelta(days=1)
    return result, issues


def measurement_columns(
    readings: list[dict[str, Any]], timezone: str
) -> list[tuple[str, dict[str, Any]]]:
    """Map repeated local times to explicit second-occurrence columns."""
    zone = ZoneInfo(timezone)
    seen: set[str] = set()
    result = []
    for reading in readings:
        local = datetime.fromisoformat(reading["start_time"]).astimezone(zone)
        label = local.strftime("%H:%M")
        if label in seen:
            label += " (2)"
        seen.add(local.strftime("%H:%M"))
        result.append((label, reading))
    return result
