"""Write interval measurement CSV files for cost report packages."""

from __future__ import annotations

import csv
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from .calculations import cost_report_headers, format_cost_report_value
from .measurements import measurement_columns

if TYPE_CHECKING:
    from pathlib import Path


def write_cost_report_csv(
    target: Path,
    csv_rows: list[dict[str, Any]],
    basis_rows: list[dict[str, Any]],
    report_rows: list[dict[str, Any]],
) -> None:
    """Write daily, monthly, total and basis rows to a cost report CSV."""
    headers = cost_report_headers([*csv_rows, *basis_rows])
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(
            csvfile, fieldnames=headers, delimiter=";", extrasaction="ignore"
        )
        writer.writeheader()
        for row in csv_rows:
            writer.writerow(
                {
                    key: format_cost_report_value(key, value)
                    for key, value in row.items()
                }
            )
        totals: dict[str, Any] = {
            "record_type": "TOTAL",
            "date": "TOTAL",
            "tariff_agreement": "Selected period",
        }
        incomplete_days = sum(row["status"] != "complete" for row in report_rows)
        period_is_complete = incomplete_days == 0
        for key in headers:
            if (key.endswith("_kwh") or key.endswith("_eur")) and not key.endswith(
                "_per_kwh"
            ):
                totals[key] = sum(
                    (row.get(key, Decimal(0)) or Decimal(0) for row in report_rows),
                    Decimal(0),
                )
        totals["monthly_total_gross_eur"] = (
            sum(
                (row["total_after_module1_gross_eur"] for row in report_rows),
                Decimal(0),
            )
            if period_is_complete
            else None
        )
        if not period_is_complete:
            totals["total_before_module1_gross_eur"] = None
            totals["total_after_module1_gross_eur"] = None
        totals["status"] = f"{incomplete_days} incomplete day(s); inspect daily rows"
        writer.writerow(
            {key: format_cost_report_value(key, value) for key, value in totals.items()}
        )
        for row in basis_rows:
            writer.writerow(row)


def write_measurements_csv(
    path: Path,
    readings_by_date: dict[str, list[dict[str, Any]]],
    timezone: str,
    issues: dict[str, str],
) -> None:
    """Write exact quantities, 96 regular slots and explicit autumn extras."""
    regular = [f"{slot // 4:02}:{slot % 4 * 15:02}" for slot in range(96)]
    extra = sorted(
        {
            label
            for readings in readings_by_date.values()
            for label, _reading in measurement_columns(readings, timezone)
            if label not in regular
        }
    )
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["date", *regular, *extra, "expected_intervals", "status"])
        for day, readings in readings_by_date.items():
            values = {
                label: format(reading["value"], "f").replace(".", ",")
                if reading["reading_status"] == "OK"
                else ""
                for label, reading in measurement_columns(readings, timezone)
            }
            writer.writerow(
                [
                    day,
                    *(values.get(label, "") for label in [*regular, *extra]),
                    len(readings),
                    issues.get(day, "complete"),
                ]
            )
