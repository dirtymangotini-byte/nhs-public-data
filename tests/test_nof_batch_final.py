from nhs_public_data.nof_batch_final import (
    BAND_TO_SCORE,
    COMBINED_FINANCE_GRID,
    derive_batch,
)
import json


def _row(period, reporting_date, metric, code, value):
    return {
        "period": period,
        "metric": metric,
        "org_code": code,
        "org_name": f"Trust {code}",
        "value": value,
        "dimensions": json.dumps({"Reporting_date": reporting_date, "Metric_ID": metric}),
        "source_url": "https://example.test/nof.csv",
        "source_file_sha256": "abc",
        "fetched_at": "2026-12-19T00:00:00Z",
    }


def _by_metric(rows, metric):
    return [row for row in rows if row["metric"] == metric]


def test_cqc_band_to_nof_mapping_and_combined_finance_grid():
    assert BAND_TO_SCORE == {1: 4.0, 2: 4.0, 3: 3.0, 4: 2.0, 5: 2.0, 6: 1.0, 7: 1.0}
    assert COMBINED_FINANCE_GRID[0] == (1, 2, 2, 2)
    assert COMBINED_FINANCE_GRID[-1] == (3, 4, 4, 4)


def test_of1080_combined_finance_from_published_component_scores(tmp_path):
    period = "2025-26 Q1"
    date = "Q1 2025/26"
    rows = []
    # A: OF1079=4, OF1081=1 -> grid row 1, col 4 = 2.
    # B: OF1079=2, OF1081=3 -> grid row 3, col 2 = 3.
    for code, planned, variance, expected in [
        ("A", 4.0, 1.0, 2.0),
        ("B", 2.0, 3.0, 3.0),
    ]:
        rows.append(_row(period, date, "OF1079", code, planned))
        rows.append(_row(period, date, "OF1081", code, variance))
        rows.append(_row(period, date, "OF1080", code, expected))
    derived, comparisons, periods, gaps = derive_batch(
        tmp_path, tmp_path / "tidy", {}, rows
    )
    values = {row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF1080")}
    assert values == {"A": 2.0, "B": 3.0}
    assert all(item["matched"] for item in comparisons)
    assert set(periods["OF1080"]) == {period}
    assert not gaps
