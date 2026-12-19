import json
from pathlib import Path

from openpyxl import Workbook

from nhs_public_data import nof_batch_finance as bf


def test_parse_intermediate_table10_ratio_fixture(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Table 10"
    for _ in range(4):
        sheet.append([None])
    sheet.append([None, None, None, None, __import__("datetime").datetime(2026, 4, 1), None, None, __import__("datetime").datetime(2026, 4, 2)])
    sheet.append([None, "Notes"] + [None] * 15)
    for _ in range(9):
        sheet.append([None])
    sheet.append(["Region", "Code", "Name"])
    sheet.append([None, "North West", "RXL", "Trust", 10, 100, 0.1, 20, 100, 0.2])
    path = tmp_path / "ic.xlsx"
    workbook.save(path)
    totals = bf.parse_intermediate_table10(path)
    assert totals["RXL"]["numerator"] == 30.0
    assert totals["RXL"]["denominator"] == 200.0
    assert totals["RXL"]["days"] == 2.0


def test_parse_financial_workbook_var_percent_fixture(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "2. North West"
    sheet.append(["Provider and ICB financial position"])
    sheet.append([None, None, "Provider / ICB Name", "YTD Plan Inc DSF £m", "YTD Actual Inc DSF £m", "YTD Var £m", "Var % of turnover", "Allocation", "YTD Turnover/Allocation"])
    sheet.append([None, "RXL", "Trust", -4.0, -9.0, -5.0, -0.01, "-", 500.0])
    path = tmp_path / "fin.xlsx"
    workbook.save(path)
    records = bf.parse_financial_workbook(path)
    assert records["RXL"]["var_pct"] == -1.0
    assert records["RXL"]["turnover"] == 500.0


def test_finance_batch_definitions_and_unresolved():
    assert set(bf.BATCH_DEFINITIONS) == {"OF0077", "OF0081"}
    assert "OF0079" in bf.BATCH_UNRESOLVED
    raw = Path("data/raw/nof-inputs/batch-finance")
    if raw.exists():
        for name in bf.INTERMEDIATE_FILES["2026-27 Q1"] + bf.INTERMEDIATE_FILES["2026-27 Q2"]:
            source = raw / "intermediate-care" / (name + ".source.json")
            assert source.exists()
            meta = json.loads(source.read_text())
            assert meta["sha256"]
        for name, _ in bf.FINANCE_FILES.values():
            source = raw / "financial-performance" / (name + ".source.json")
            assert source.exists()
            meta = json.loads(source.read_text())
            assert meta["sha256"]
