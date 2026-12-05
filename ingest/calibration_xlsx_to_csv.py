"""Convert the calibration workbook (Banque de France payment-delay report) into CSV files.

Input : data/calibration/raw/donnees_calibrage_factur_ahead.xlsx
Output: data/calibration/csv/<table>.csv, one file per data table, ready to be
        loaded manually into ClickHouse.

Why a config-driven script:
    Each sheet holds a title, a source line, a header row, the data, and then
    free-text notes (and sometimes a second sub-table). Reading the sheets
    "automatically" would mix notes with data. So every output table is
    described once in TABLES below (sheet name, exact row range, English column
    names). Adding or fixing a table means editing one entry, not the code.

Why CSV in UTF-8 without BOM, comma separator, header line:
    This is what ClickHouse's `CSVWithNames` format expects. A BOM would end up
    in the first column name.

Run from the repository root:
    python ingest/calibration_xlsx_to_csv.py
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import openpyxl

# Paths are built from this file's location so the script works whatever the
# current directory is.
REPO_ROOT = Path(__file__).resolve().parents[1]
XLSX_PATH = REPO_ROOT / "data" / "calibration" / "raw" / "donnees_calibrage_factur_ahead.xlsx"
CSV_DIR = REPO_ROOT / "data" / "calibration" / "csv"

# Excel stores computed values with floating noise (e.g. -0.699999999999999).
# Six decimals keep every real figure of the report intact while removing it.
FLOAT_DECIMALS = 6

# A quarter header is exactly "T<1-4> <year>". A strict pattern is needed:
# a simple startswith("T") would also match the "Taille" header.
QUARTER_PATTERN = re.compile(r"^T[1-4] \d{4}$")

# Description of every output table.
#   csv            : output file name (English, snake_case, no accents)
#   sheet          : sheet name in the workbook (kept in French, as in the file)
#   header_row     : Excel row number of the header line (1-based, as shown in Excel)
#   expected_header: text expected in column A of header_row. The script stops
#                    if it differs, so a modified workbook cannot silently
#                    produce shifted data.
#   first_row/last_row: Excel row numbers of the data (inclusive). Notes below
#                    the data are thereby excluded.
#   columns        : English names given to columns A, B, C... in order.
#   quarterly      : True for "one column per quarter" sheets, which are turned
#                    into long format (one row per entity and quarter). Long
#                    format gives a fixed schema in ClickHouse and makes a new
#                    quarter a simple row insert rather than a new column.
TABLES = [
    {
        "csv": "use_cases.csv",
        "sheet": "Cas d'usage",
        "header_row": 4,
        "expected_header": "Priorité",
        "first_row": 5,
        "last_row": 10,
        "columns": [
            "priority", "use_case", "timestral_series", "real_data_available",
            "calibration_data", "assumptions", "evaluation",
        ],
    },
    {
        "csv": "generator_params.csv",
        "sheet": "Paramètres générateur",
        "header_row": 4,
        "expected_header": "Cas d'usage",
        "first_row": 5,
        # Rows 45-47 are an explanatory sentence and two worked examples, not parameters.
        "last_row": 43,
        "columns": ["use_case", "param_key", "value", "unit", "origin", "comment"],
    },
    {
        # First sub-table of the sheet: raw balance-sheet amounts, in billions of euros.
        "csv": "delays_insee_amounts.csv",
        "sheet": "Délais Insee",
        "header_row": 4,
        "expected_header": "Poste (Md€)",
        "first_row": 5,
        "last_row": 10,
        "columns": ["item", "amount_2023_bn_eur", "amount_2024_bn_eur"],
    },
    {
        # Second sub-table of the same sheet: DSO / DPO and ratios computed from the amounts.
        "csv": "delays_insee_indicators.csv",
        "sheet": "Délais Insee",
        "header_row": 12,
        "expected_header": "Indicateur calculé (jours)",
        "first_row": 13,
        "last_row": 19,
        "columns": ["indicator", "value_2023", "value_2024"],
    },
    {
        "csv": "delays_bdf.csv",
        "sheet": "Délais BdF",
        "header_row": 4,
        "expected_header": "Indicateur",
        "first_row": 5,
        "last_row": 22,
        "columns": ["indicator", "value", "unit", "year", "page", "project_use"],
    },
    {
        # Only the quarterly series is kept: the summary block below it (average
        # and Q4 change) can be recomputed in SQL from this table.
        "csv": "late_by_sector.csv",
        "sheet": "Retards secteur",
        "header_row": 4,
        "expected_header": "Secteur",
        "first_row": 5,
        "last_row": 14,
        "columns": ["sector", "late_days"],
        "quarterly": True,
    },
    {
        "csv": "late_by_size.csv",
        "sheet": "Retards taille",
        "header_row": 4,
        "expected_header": "Taille",
        "first_row": 5,
        "last_row": 11,
        "columns": ["company_size", "late_days"],
        "quarterly": True,
    },
    {
        "csv": "on_time_share.csv",
        "sheet": "Sans retard",
        "header_row": 4,
        "expected_header": "Zone",
        "first_row": 5,
        "last_row": 7,
        "columns": ["zone", "on_time_pct"],
        "quarterly": True,
    },
    {
        # Second sub-table of the "Sans retard" sheet: single late-payment figures.
        "csv": "late_indicators.csv",
        "sheet": "Sans retard",
        "header_row": 9,
        "expected_header": "Autres indicateurs de retard",
        "first_row": 10,
        "last_row": 15,
        "columns": ["indicator", "value", "page"],
    },
    {
        "csv": "late_by_region.csv",
        "sheet": "Régions",
        "header_row": 4,
        "expected_header": "Région",
        "first_row": 5,
        "last_row": 15,
        "columns": ["region", "late_days_q4_2025", "late_days_q4_2024", "change_days"],
    },
    {
        "csv": "public_payers.csv",
        "sheet": "Payeurs publics",
        "header_row": 4,
        "expected_header": "Type de client public",
        "first_row": 5,
        "last_row": 14,
        "columns": [
            "public_client_type", "delay_2024_days", "delay_2025_days",
            "regulatory_delay_days", "page", "overrun_2025_days",
        ],
    },
    {
        "csv": "pitch_figures.csv",
        "sheet": "Chiffres pitch",
        "header_row": 4,
        "expected_header": "Chiffre",
        "first_row": 5,
        "last_row": 20,
        # The "Valeur" column mixes numbers and one text ("février 2026"). It is
        # split in two columns so that `value` stays numeric in ClickHouse.
        "columns": ["figure", "value", "unit", "page", "use_case"],
        "split_text_value": "value",
    },
]


def clean_cell(value):
    """Return a cell value ready to be written in a CSV.

    - None (empty cell) becomes an empty string, which ClickHouse reads as the
      column default or NULL for Nullable columns.
    - Floats are rounded to FLOAT_DECIMALS to remove Excel floating noise, and
      whole floats (50.0) are written as integers (50) for readability.
    - Text is stripped of surrounding spaces.
    """
    if value is None:
        return ""
    if isinstance(value, float):
        value = round(value, FLOAT_DECIMALS)
        return int(value) if value.is_integer() else value
    if isinstance(value, str):
        return value.strip()
    return value


def quarter_to_fields(label: str) -> tuple[str, str]:
    """Convert a French quarter label such as 'T1 2022' into ('2022-Q1', '2022-01-01').

    The label keeps the quarter readable, and the start date gives ClickHouse a
    real Date column to sort, filter and join on.
    """
    quarter, year = label.split()
    number = int(quarter.lstrip("T"))
    start_month = 3 * (number - 1) + 1
    return f"{year}-Q{number}", f"{year}-{start_month:02d}-01"


def read_rows(sheet, first_row: int, last_row: int) -> list[list]:
    """Read the raw cell values of rows first_row..last_row (Excel numbering, inclusive)."""
    return [list(row) for row in sheet.iter_rows(min_row=first_row, max_row=last_row, values_only=True)]


def check_header(sheet, table: dict) -> list:
    """Return the header row and stop if column A does not hold the expected label.

    This guard turns a changed workbook layout into a clear error instead of
    CSVs with shifted or missing rows.
    """
    header = read_rows(sheet, table["header_row"], table["header_row"])[0]
    if header[0] != table["expected_header"]:
        raise SystemExit(
            f"[{table['sheet']}] row {table['header_row']}: expected "
            f"'{table['expected_header']}', found '{header[0]}'. Update TABLES."
        )
    return header


def build_flat_table(sheet, table: dict) -> tuple[list[str], list[list]]:
    """Build a table that keeps the sheet layout: one CSV column per Excel column."""
    check_header(sheet, table)
    columns = list(table["columns"])
    rows = [[clean_cell(v) for v in row[: len(columns)]] for row in read_rows(sheet, table["first_row"], table["last_row"])]

    # Optional split of a mixed number/text column into `<col>` and `<col>_text`.
    text_col = table.get("split_text_value")
    if text_col:
        index = columns.index(text_col)
        columns.insert(index + 1, f"{text_col}_text")
        for row in rows:
            value = row[index]
            is_text = isinstance(value, str) and value != ""
            row[index] = "" if is_text else value
            row.insert(index + 1, value if is_text else "")
    return columns, rows


def build_quarterly_table(sheet, table: dict) -> tuple[list[str], list[list]]:
    """Turn a 'one column per quarter' sheet into long format.

    Output columns: <entity>, quarter (2022-Q1), quarter_start (2022-01-01), <value>.
    """
    header = check_header(sheet, table)
    entity_col, value_col = table["columns"]
    # Keep only header cells that are quarter labels ('T1 2022' ... 'T4 2025').
    quarters = [(i, label) for i, label in enumerate(header) if isinstance(label, str) and QUARTER_PATTERN.match(label)]

    rows = []
    for raw in read_rows(sheet, table["first_row"], table["last_row"]):
        entity = clean_cell(raw[0])
        for i, label in quarters:
            quarter, quarter_start = quarter_to_fields(label)
            rows.append([entity, quarter, quarter_start, clean_cell(raw[i])])
    return [entity_col, "quarter", "quarter_start", value_col], rows


def write_csv(path: Path, columns: list[str], rows: list[list]) -> None:
    """Write a UTF-8 (no BOM) CSV with a header line, as ClickHouse CSVWithNames expects."""
    # newline="" lets the csv module control line endings (avoids blank lines on Windows).
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


def main() -> None:
    """Convert every table declared in TABLES and print a short summary."""
    # data_only=True reads the values computed by Excel, not the formulas.
    workbook = openpyxl.load_workbook(XLSX_PATH, data_only=True)
    CSV_DIR.mkdir(parents=True, exist_ok=True)

    for table in TABLES:
        sheet = workbook[table["sheet"]]
        build = build_quarterly_table if table.get("quarterly") else build_flat_table
        columns, rows = build(sheet, table)
        write_csv(CSV_DIR / table["csv"], columns, rows)
        print(f"{table['csv']:<30} {len(rows):>4} rows  <- sheet '{table['sheet']}'")


if __name__ == "__main__":
    main()
