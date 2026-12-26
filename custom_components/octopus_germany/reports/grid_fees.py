"""Grid-fee data preparation for cost reports."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from ..grid_fee_schedule import contract_start_basis_period, load_grid_fee_schedule
from ..tariff import normalize_variable_grid_fees, parse_product_datetime
from .calculations import agreement_key

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def fetch_grid_fee_schedules(
    client: Any,
    account_number: str,
    grid_operator_code: str | None,
    grid_operator_name: str | None,
    start_date: date,
    end_date: date,
    timezone: str,
) -> dict[str, Any]:
    """Fetch fee schedules for a date range, following API validity changes."""
    fee_data: dict[str, Any] = {
        "module": None,
        "grid_operator_code": grid_operator_code,
        "grid_operator_name": grid_operator_name,
        "rates": [],
    }
    if not grid_operator_code:
        return fee_data

    fee_query_date = start_date
    while fee_query_date <= end_date:
        raw_fees = await client.fetch_variable_grid_fees(
            account_number, grid_operator_code, fee_query_date
        )
        segment = normalize_variable_grid_fees(raw_fees, grid_operator_name)
        if segment is None:
            break
        if not fee_data["rates"]:
            fee_data["module"] = segment.get("module")
        fee_data["rates"].extend(segment.get("rates") or [])
        valid_ends = [
            parse_product_datetime(rate.get("valid_to"))
            for rate in segment.get("rates") or []
        ]
        valid_ends = [
            valid_end
            for valid_end in valid_ends
            if valid_end is not None
            and valid_end.astimezone(ZoneInfo(timezone)).date() > fee_query_date
        ]
        if not valid_ends:
            break
        next_date = min(valid_ends).astimezone(ZoneInfo(timezone)).date()
        if next_date <= fee_query_date or next_date > end_date:
            break
        fee_query_date = next_date
    return fee_data


async def resolve_contract_start_baselines(  # noqa: PLR0913
    hass: HomeAssistant,
    products: list[dict[str, Any]],
    baseline: Decimal | None,
    schedule_path: Path,
    grid_operator_code: str | None,
    timezone: str,
    report_year: int,
    report_schedule: dict[str, Any] | None,
) -> tuple[
    dict[tuple[str, str], Decimal | None],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[str],
]:
    """Resolve each agreement's baseline from its start-year schedule."""
    schedule_by_year: dict[int, dict[str, Any] | None] = {report_year: report_schedule}
    contract_baselines: dict[tuple[str, str], Decimal | None] = {}
    details: list[dict[str, Any]] = []
    warnings = []
    if baseline is not None:
        for product in products:
            start = parse_product_datetime(product.get("validFrom"))
            details.append(
                {
                    "agreement": product.get("name")
                    or product.get("code")
                    or "Unknown",
                    "validFrom": product.get("validFrom"),
                    "contract_start_date": (
                        start.astimezone(ZoneInfo(timezone)).date()
                        if start is not None
                        else None
                    ),
                    "value": baseline,
                    "source": "service input",
                }
            )
    else:
        for product in products:
            key = agreement_key(product)
            start = parse_product_datetime(product.get("validFrom"))
            detail: dict[str, Any] = {
                "agreement": product.get("name") or product.get("code") or "Unknown",
                "validFrom": product.get("validFrom"),
                "contract_start_date": None,
                "value": None,
                "source": "missing",
            }
            if start is not None:
                contract_start_date = start.astimezone(ZoneInfo(timezone)).date()
                contract_year = contract_start_date.year
                detail["contract_start_date"] = contract_start_date
                schedule = schedule_by_year.get(contract_year)
                if contract_year not in schedule_by_year:
                    schedule = None
                    if await hass.async_add_executor_job(schedule_path.is_file):
                        try:
                            schedule = await hass.async_add_executor_job(
                                load_grid_fee_schedule,
                                schedule_path,
                                grid_operator_code,
                                contract_year,
                                timezone,
                            )
                        except (OSError, json.JSONDecodeError, ValueError) as err:
                            warnings.append(
                                "The contract-start grid-fee schedule for "
                                f"{contract_year} could not be used: {err}. "
                                "Enter contract_start_network_charge_ct_kwh manually "
                                "or correct "
                                "/config/octopus_germany/grid_fee_schedules.json."
                            )
                    schedule_by_year[contract_year] = schedule
                detail["schedule_year"] = contract_year
                if schedule is not None:
                    try:
                        period_data = contract_start_basis_period(
                            schedule, contract_start_date
                        )
                    except ValueError as err:
                        period_data = None
                        warnings.append(
                            f"Contract-start net fee for {detail['agreement']} is not "
                            f"unique: {err}. Enter "
                            "contract_start_network_charge_ct_kwh manually."
                        )
                    if period_data is not None:
                        value = period_data["basis_rate_net_ct_per_kwh"]
                        contract_baselines[key] = value
                        detail.update(
                            {
                                "value": value,
                                "source": str(schedule_path),
                                "valid_from": period_data.get("valid_from"),
                                "valid_to": period_data.get("valid_to"),
                            }
                        )
            if key not in contract_baselines:
                contract_baselines[key] = None
                if detail["source"] == "missing":
                    contract_start_label = (
                        detail["contract_start_date"] or "unknown contract start"
                    )
                    warnings.append(
                        "No unique contract-start basis net fee was found for "
                        f"{detail['agreement']} at {contract_start_label} "
                        "in /config/octopus_germany/grid_fee_schedules.json. "
                        "Enter contract_start_network_charge_ct_kwh manually; "
                        "affected calculations will be incomplete."
                    )
            details.append(detail)

    schedule_period_rows = [
        {
            "year": schedule_year,
            "valid_from": period.get("valid_from"),
            "valid_to": period.get("valid_to"),
            "basis_rate_net_ct_per_kwh": period.get("basis_rate_net_ct_per_kwh"),
        }
        for schedule_year, schedule in sorted(schedule_by_year.items())
        if schedule is not None
        for period in schedule.get("schedules", [])
    ]
    return contract_baselines, details, schedule_period_rows, warnings
