"""Dynamic tariff forecast pricing and rates-card compatibility."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.util.dt import now as local_now


def get_current_forecast_rate(
    product: dict[str, Any], current_time: datetime | None = None
) -> float | None:
    """Return the current forecast rate in EUR per kWh."""
    if not product:
        return None
    current_time = current_time or local_now()
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    current_time_utc = current_time.astimezone(UTC)

    for forecast in product.get("unitRateForecast", []):
        valid_from = forecast.get("validFrom")
        valid_to = forecast.get("validTo")
        if not valid_from or not valid_to:
            continue
        try:
            start = datetime.fromisoformat(valid_from)
            end = datetime.fromisoformat(valid_to)
            if start.tzinfo is None:
                start = start.replace(tzinfo=UTC)
            if end.tzinfo is None:
                end = end.replace(tzinfo=UTC)
            if not start.astimezone(UTC) <= current_time_utc < end.astimezone(UTC):
                continue
            rate_info = forecast.get("unitRateInformation", {})
            rates = rate_info.get("rates", [])
            rate = (
                rates[0].get("latestGrossUnitRateCentsPerKwh")
                if rates
                else rate_info.get("latestGrossUnitRateCentsPerKwh")
            )
            return float(rate) / 100 if rate is not None else None
        except ValueError, TypeError:
            continue
    return None


def format_uk_rates(product: dict[str, Any]) -> list[dict[str, Any]]:
    """Format German forecast data for octopus-energy-rates-card compatibility."""
    rates = []
    for forecast in product.get("unitRateForecast", []):
        valid_from = forecast.get("validFrom")
        valid_to = forecast.get("validTo")
        if not valid_from or not valid_to:
            continue

        rate_info = forecast.get("unitRateInformation", {})
        rate_values = rate_info.get("rates", [])
        rate_cents = (
            rate_values[0].get("latestGrossUnitRateCentsPerKwh")
            if rate_values
            else rate_info.get("latestGrossUnitRateCentsPerKwh")
        )
        if rate_cents is None:
            continue
        try:
            rates.append(
                {
                    "start": valid_from,
                    "end": valid_to,
                    "value_inc_vat": round(float(rate_cents) / 100, 4),
                }
            )
        except ValueError, TypeError:
            continue
    return sorted(rates, key=lambda rate: rate["start"])
