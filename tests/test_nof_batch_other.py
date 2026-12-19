import csv
import zipfile
from pathlib import Path

from openpyxl import Workbook

from nhs_public_data.nof_batch_other import (
    BATCH_DEFINITIONS,
    UNRESOLVED_METRICS,
    _month_range,
    _load_thresholds,
    _parse_flu_workbook,
    _parse_hcai_ods,
    _parse_induction_csv,
    _threshold_2025_26,
)


def _tiny_ods(path: Path, sheet_name: str, rows: list[list[str]]):
    def cell(value: str) -> str:
        return f"<table:table-cell><text:p>{value}</text:p></table:table-cell>"

    row_xml = "".join(
        "<table:table-row>" + "".join(cell(value) for value in row) + "</table:table-row>"
        for row in rows
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        "<office:body><office:spreadsheet>"
        f'<table:table table:name="{sheet_name}">'
        + row_xml
        + "</table:table></office:spreadsheet></office:body></office:document-content>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", content)


def test_other_hcai_parser_sums_healthcare_associated_only(tmp_path):
    header = [
        "Collection", "Organisation type", "Organisation code", "Organisation name",
        "Year", "Month", "Metric", "Figure",
    ]
    rows = [
        header,
        ["MRSA", "NHS acute trust", "R0A", "Trust Alpha", "2026", "9", "Hospital-onset, healthcare-associated", "2"],
        ["MRSA", "NHS acute trust", "R0A", "Trust Alpha", "2026", "9", "Community-onset, healthcare-associated", "3"],
        ["MRSA", "NHS acute trust", "R0A", "Trust Alpha", "2026", "9", "Community-onset, community-associated", "9"],
        ["MRSA", "NHS acute trust", "R0A", "Trust Alpha", "2026", "9", "Total cases", "14"],
        ["MRSA", "Sub-ICB", "00L", "ICB", "2026", "9", "Hospital-onset, healthcare-associated", "8"],
    ]
    recent = tmp_path / "recent.ods"
    _tiny_ods(recent, "Table_2_raw_data", rows)
    data, names = _parse_hcai_ods(recent, "MRSA")
    assert data["R0A"]["2026-09"] == 5.0
    assert names["R0A"] == "Trust Alpha"

    old_rows = [
        header,
        ["E. coli", "NHS acute trust", "R0A", "Trust Alpha", "2024", "1", "Hospital-onset, healthcare associated", "4"],
        ["E. coli", "NHS acute trust", "R0A", "Trust Alpha", "2024", "2", "Community-onset, healthcare associated", "6"],
    ]
    old = tmp_path / "old.ods"
    _tiny_ods(old, "data", old_rows)
    old_data, _ = _parse_hcai_ods(old, "E-coli")
    assert old_data["R0A"]["2024-01"] == 4.0
    assert _threshold_2025_26(298, 314) == 282
    assert _threshold_2025_26(266, 294) == 264


def test_other_flu_parser_reads_trust_rows_and_percent(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Flu AW25 FHCW by Trust"
    sheet.append(["Organisation code³", "Organisation name³", "", "Organisation type³", "Number of frontline healthcare workers", "Number of frontline healthcare workers who had a flu vaccination", "Percentage of frontline healthcare workers who had a flu vaccination"])
    sheet.append(["X24", "England", "", "National", "100", "50", "0.5"])
    sheet.append(["R0A", "Trust Alpha", "", "Trust", "200", "94", "0.47"])
    path = tmp_path / "flu.xlsx"
    workbook.save(path)
    data = _parse_flu_workbook(path)
    assert set(data) == {"R0A"}
    assert round(data["R0A"]["pct"], 4) == 47.0
    assert data["R0A"]["numerator"] == 94
    assert data["R0A"]["denominator"] == 200


def test_other_threshold_and_induction_csv_parsers(tmp_path):
    threshold_path = tmp_path / "thresholds-2024-25.csv"
    threshold_path.write_text(
        "org_code,cdi_threshold_2024_25,ecoli_threshold_2024_25\nR0A,266,298\n",
        encoding="utf-8",
    )
    thresholds = _load_thresholds(tmp_path)
    assert thresholds["R0A"] == {"CDI": 266, "E-coli": 298}

    induction_path = tmp_path / "induction.csv"
    with induction_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "Org_Code", "Org_Name", "Org_Level", "Measure_Name", "Measure_Description",
            "Reporting_Period_Start", "Reporting_Period_End", "Rate",
        ])
        writer.writerow(["R0A", "Trust Alpha", "Provider", "IOL_rate_quarter", "desc", "01/07/2026", "30/09/2026", "5.2"])
        writer.writerow(["QOP", "ICB", "ICB", "IOL_rate_quarter", "desc", "01/07/2026", "30/09/2026", "9.9"])
        writer.writerow(["R0A", "Trust Alpha", "Provider", "IOL_rate_quarter", "desc", "01/04/2026", "30/06/2026", "2.1"])
    parsed = _parse_induction_csv(induction_path, "01/07/2026", "30/09/2026")
    assert parsed == {"R0A": {"value": 5.2, "name": "Trust Alpha"}}
    assert _month_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_other_batch_definitions_and_unresolved_notes():
    assert set(BATCH_DEFINITIONS) == {"OF0020", "OF0048", "OF0088", "OF0101", "OF0116"}
    assert set(UNRESOLVED_METRICS) == {"OF0060", "OF0102"}
    for item in UNRESOLVED_METRICS.values():
        assert item["publisher_pages_checked"]
        assert item["date_checked"] == "2026-12-19"
        assert item["missing"]
    assert BATCH_DEFINITIONS["OF0020"]["tolerance"] == 0.000001
    assert BATCH_DEFINITIONS["OF0116"]["unit"] == "per 1,000 deliveries"
