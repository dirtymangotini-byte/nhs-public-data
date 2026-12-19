from __future__ import annotations

from pathlib import Path

from nhs_public_data import nof_batch_shmi_hcai as batch
from nhs_public_data.nof_batch_other import _parse_hcai_ods
from nhs_public_data.nof_derivation import _load_definitions, _load_published_nof


def test_shmi_2026_27_legacy_band_mapping_is_rule_not_published(tmp_path):
    raw_dir = Path("data/raw/nof-inputs/batch-shmi-hcai")
    published_rows = [
        {
            "metric": "OF2046",
            "period": "2026-27 Q1",
            "org_code": "R0A",
            "org_name": "Manchester University NHS Foundation Trust",
            "value": "2",
            "dims": {"Reporting_date": "Apr 25 - Mar 26"},
        },
        {
            "metric": "OF2046",
            "period": "2026-27 Q2",
            "org_code": "R0A",
            "org_name": "Manchester University NHS Foundation Trust",
            "value": "2",
            "dims": {"Reporting_date": "July 2025 - June 2026"},
        },
    ]
    definitions = {"OF2046": {"Description": "Summary Hospital-level Mortality Indicator"}}
    rows, comparisons, periods, gaps = batch._derive_of2046(
        tmp_path, definitions, published_rows, raw_dir
    )
    assert gaps == []
    assert len(rows) == 235
    assert len(comparisons) == 2
    assert all(item["status"] == "rule not published" for item in comparisons)
    assert all(item["matched"] is None for item in comparisons)
    assert all(item["abs_diff"] == "0.000000" for item in comparisons)
    assert periods["OF2046"]["2026-27 Q1"]["observed_exact_matches"] == 1
    assert periods["OF2046"]["2026-27 Q2"]["observed_exact_matches"] == 1
    r0a = [row for row in rows if row["org_code"] == "R0A" and row["period"] == "2026-27 Q1"]
    assert len(r0a) == 1
    assert float(r0a[0]["value"]) == 2.0


def test_hcai_2026_27_raw_ratios_use_published_threshold_table():
    raw_dir = Path("data/raw/nof-inputs/batch-shmi-hcai")
    rows, periods, gaps = batch._derive_hcai_raw_inputs(Path("data"), {}, raw_dir)
    assert gaps == []
    assert periods["OF0048"]["2026-27 Q1"]["derived_rows"] == 134
    assert periods["OF0088"]["2026-27 Q1"]["derived_rows"] == 134
    assert periods["OF0048"]["2026-27 Q2"]["derived_rows"] == 133
    assert len(rows) == 534
    thresholds = batch._load_thresholds(raw_dir)
    celli, _ = _parse_hcai_ods(raw_dir / "hcai/E-coli-monthly-table-2026-june.ods", "E-coli")
    months = [f"2025-{month:02d}" for month in range(7, 13)] + [f"2026-{month:02d}" for month in range(1, 7)]
    code = "R0A"
    expected = sum(celli[code].get(month, 0.0) for month in months) / thresholds[code]["E-coli"]
    row = next(
        item for item in rows
        if item["metric"] == "OF0048" and item["period"] == "2026-27 Q1" and item["org_code"] == code
    )
    assert abs(float(row["value"]) - expected) < 1e-6


def test_derive_batch_with_missing_raw_directory_returns_gaps(tmp_path):
    definitions = _load_definitions(Path("data"), Path("data/tidy"))
    published_rows = _load_published_nof(Path("data/tidy"), ["OF2046"])
    rows, comparisons, periods, gaps = batch.derive_batch(
        tmp_path, tmp_path / "tidy", definitions, published_rows
    )
    assert rows == []
    assert comparisons == []
    assert all(
        stats.get("derived_rows", 0) == 0
        for by_period in periods.values()
        for stats in by_period.values()
    )
    assert gaps
