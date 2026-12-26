"""Write independent input sheets for the offline cost workbook."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from xlsxwriter.utility import xl_col_to_name

from .measurements import measurement_columns

if TYPE_CHECKING:
    from xlsxwriter.format import Format
    from xlsxwriter.worksheet import Worksheet


def write_price_sheets(  # noqa: PLR0913
    sheets: dict[str, Worksheet],
    tariffs: list[tuple[Any, Any, Any, Any]],
    standing_rates: list[tuple[Any, Decimal]],
    networks: list[tuple[Any, Decimal | None, Any]],
    header: Format,
    input_fmt: Format,
    note: Format,
) -> tuple[str, str, int]:
    """Write editable tariff and grid-price tables used by workbook formulas."""
    tariff_sheet = sheets["Tarifpreise"]
    tariff_sheet.write_row(
        0, 0, ["ID", "Vertrag", "Preiszone", "AP brutto EUR/kWh", "USt Anteil"], header
    )
    tariff_sheet.set_row(0, 42)
    for index, (agreement, label, rate, tax) in enumerate(tariffs, 1):
        tariff_sheet.write_row(index, 0, [index, agreement, label])
        tariff_sheet.write_number(index, 3, float(rate), input_fmt)
        tariff_sheet.write_number(index, 4, float(tax), input_fmt)
    tariff_range = f"Tarifpreise!$A$2:$E${max(2, len(tariffs) + 1)}"

    standing_sheet = sheets["Grundpreise"]
    standing_sheet.write_row(0, 0, ["Vertrag", "Grundpreis brutto EUR/Monat"], header)
    standing_sheet.set_row(0, 42)
    standing_sheet.set_column(0, 0, 60)
    for index, (agreement, standing) in enumerate(standing_rates, 1):
        standing_sheet.write(index, 0, agreement)
        standing_sheet.write_number(index, 1, float(standing * 365 / 12), input_fmt)

    network_sheet = sheets["Netzpreise"]
    network_sheet.write_row(0, 0, ["ID", "Netzband", "Netto ct/kWh", "Quelle"], header)
    network_sheet.set_row(0, 42)
    for index, (band, rate, source) in enumerate(networks, 1):
        network_sheet.write_row(index, 0, [index, band])
        if rate is not None:
            network_sheet.write_number(index, 2, float(rate * 100), input_fmt)
        else:
            network_sheet.write_blank(index, 2, None, input_fmt)
        network_sheet.write(index, 3, source, note)
    network_end = max(2, len(networks) + 1)
    return tariff_range, f"Netzpreise!$A$2:$D${network_end}", network_end


def write_measurements_sheet(  # noqa: PLR0913
    sheet: Worksheet,
    readings_by_date: dict[str, list[dict[str, Any]]],
    timezone: str,
    header: Format,
    input_fmt: Format,
    date_fmt: Format,
    absent_fmt: Format,
) -> dict[datetime, str]:
    """Write editable interval readings and return their worksheet references."""
    regular = [f"{slot // 4:02}:{slot % 4 * 15:02}" for slot in range(96)]
    extra = sorted(
        {
            label
            for readings in readings_by_date.values()
            for label, _ in measurement_columns(readings, timezone)
            if label not in regular
        }
    )
    columns = [*regular, *extra]
    sheet.write_row(0, 0, ["Datum", *columns, "Erwartete Intervalle"], header)
    sheet.set_row(0, 42)
    sheet.set_column(1, len(columns), 12, input_fmt)
    cells = {}
    for row, (day, readings) in enumerate(readings_by_date.items(), 1):
        sheet.write_datetime(row, 0, datetime.fromisoformat(day), date_fmt)
        mapped = measurement_columns(readings, timezone)
        available = {label for label, _ in mapped}
        for col, label in enumerate(columns, 1):
            if label not in available:
                sheet.write(row, col, "nicht vorhanden", absent_fmt)
        for label, reading in mapped:
            col = columns.index(label) + 1
            at = datetime.fromisoformat(reading["start_time"])
            cells[at] = f"Messwerte!{xl_col_to_name(col)}{row + 1}"
            if reading["reading_status"] == "OK":
                sheet.write_number(row, col, float(reading["value"]), input_fmt)
            else:
                sheet.write_blank(row, col, None, input_fmt)
            sheet.data_validation(
                row,
                col,
                row,
                col,
                {"validate": "decimal", "criteria": ">=", "value": 0},
            )
        sheet.write(row, len(columns) + 1, len(readings))
    return cells
