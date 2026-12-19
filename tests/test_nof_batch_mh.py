import zipfile
from pathlib import Path

from nhs_public_data.nof_batch_mh import (
    BATCH_DEFINITIONS,
    _month_from_source,
    _parse_main_zip,
    _parse_series_zip,
    _parse_ww_zip,
    derive_batch,
)

HEADER = (
    "REPORTING_PERIOD_START,REPORTING_PERIOD_END,STATUS,BREAKDOWN,PRIMARY_LEVEL,"
    "PRIMARY_LEVEL_DESCRIPTION,SECONDARY_LEVEL,SECONDARY_LEVEL_DESCRIPTION,"
    "MEASURE_ID,MEASURE_NAME,MEASURE_VALUE\n"
)


def _zip_csv(path: Path, filename: str, rows: str) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(filename, HEADER + rows)
    return path


def test_batch_definitions_cover_all_assigned_metrics():
    assert set(BATCH_DEFINITIONS) == {
        "OF0016", "OF0029", "OF0030", "OF0036", "OF0043", "OF0093", "OF0095", "OF0113"
    }
    for definition in BATCH_DEFINITIONS.values():
        assert definition["formula"]
        assert definition["numerator"]
        assert definition["denominator"]
        assert definition["tolerance"] == 0.01


def test_month_from_source_accepts_mhsds_formats():
    assert _month_from_source("01/06/2026") == "2026-06"
    assert _month_from_source("2026-09-01") == "2026-09"
    assert _month_from_source("") is None


def test_parse_main_zip_reads_needed_provider_measures(tmp_path):
    path = _zip_csv(
        tmp_path / "main.zip",
        "nested/data.csv",
        '01/06/2026,30/06/2026,Performance,Provider,R0A,TRUST A,NONE,NONE,MHS161,paired,220\n'
        '01/06/2026,30/06/2026,Performance,Provider,R0A,TRUST A,NONE,NONE,MHS160,cohort,2110\n'
        '01/06/2026,30/06/2026,Performance,Provider,R0A,TRUST A,NONE,NONE,MHS112,paired,*\n'
        '01/06/2026,30/06/2026,Performance,ICB of GP Practice or Residence,72Q,ICB,NONE,NONE,MHS161,paired,999\n',
    )
    parsed = _parse_main_zip(path)
    assert parsed["MHS161"] == {"R0A": 220.0}
    assert parsed["MHS160"] == {"R0A": 2110.0}
    assert "MHS112" not in parsed


def test_parse_series_zip_uses_required_members_only(tmp_path):
    path = _zip_csv(
        tmp_path / "series.zip",
        "MHSDS Time_Series_data_Apr_Perf_2026_JunPerf_2026.csv",
        '01/06/2026,30/06/2026,Performance,Provider,R0A,TRUST A,NONE,NONE,CCR120,urgent,330\n'
        '01/06/2026,30/06/2026,Performance,Provider,R0A,TRUST A,NONE,NONE,CCR73,cohort,375\n',
    )
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(
            "MHSDS Time_Series_data_Apr_2016_MarPrf_2023.csv",
            HEADER
            + '01/06/2023,30/06/2023,Performance,Provider,R0A,TRUST A,NONE,NONE,CCR120,urgent,1\n',
        )
    parsed = _parse_series_zip(path)
    assert parsed["2026-06"]["CCR120"] == {"R0A": 330.0}
    assert parsed["2026-06"]["CCR73"] == {"R0A": 375.0}
    assert "2023-06" not in parsed


def test_parse_ww_zip_uses_pathway_d_only(tmp_path):
    path = _zip_csv(
        tmp_path / "ww.zip",
        "data.csv",
        '01/06/2026,30/06/2026,Performance,Provider; Pathway,R0A,TRUST A,d,other,MRS09,wait,100\n'
        '01/06/2026,30/06/2026,Performance,Provider; Pathway,R0A,TRUST A,d,other,MRS09a,long,25\n'
        '01/06/2026,30/06/2026,Performance,Provider; Pathway,R0A,TRUST A,b,neuro,MRS09,wait,900\n',
    )
    parsed = _parse_ww_zip(path)
    assert parsed["MRS09"] == {"R0A": 100.0}
    assert parsed["MRS09a"] == {"R0A": 25.0}


def test_derive_batch_reports_missing_raw_files(tmp_path):
    (tmp_path / "raw" / "nof-inputs" / "batch-mh").mkdir(parents=True)
    rows, comparisons, periods, gaps = derive_batch(tmp_path, tmp_path, {}, [])
    assert rows == []
    assert comparisons == []
    assert periods == {}
    assert gaps
    assert {g["metric_ids"][0] for g in gaps} == set(BATCH_DEFINITIONS)
