import json

from nhs_public_data.nof_batch_summary import (
    AVERAGE_26_COMPONENTS,
    BATCH_DEFINITIONS,
    DOMAINS_25,
    DOMAINS_26,
    HCAI_25,
    HCAI_26,
    derive_batch,
)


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


def test_summary_2025_26_derives_domain_and_average_and_segments(tmp_path):
    period = "2025-26 Q1"
    date = "Q1 2025/26"
    scores = {"A": (1.0, 2.0), "B": (2.0, 3.0), "C": (3.0, 4.0), "D": (4.0, 1.0)}
    rows = []
    for code, (sickness, engagement) in scores.items():
        rows.append(_row(period, date, "OF1082", code, sickness))
        rows.append(_row(period, date, "OF1084", code, engagement))
    # Published summary rows are loaded only for comparison.
    domain = {"A": 1.5, "B": 2.5, "C": 3.5, "D": 2.5}
    segment = {"A": 1.0, "B": 2.0, "C": 4.0, "D": 2.0}
    for code in scores:
        rows.append(_row(period, date, "OF4004", code, domain[code]))
        rows.append(_row(period, date, "OF4104", code, segment[code]))
        rows.append(_row(period, date, "OF5002", code, domain[code]))
        rows.append(_row(period, date, "OF5003", code, segment[code]))
    definitions = {
        "OF4004": {"Description": "People and workforce domain score"},
        "OF4104": {"Description": "People and workforce domain segment"},
        "OF5002": {"Description": "Average metric score"},
        "OF5003": {"Description": "Unadjusted segment"},
    }
    derived, comparisons, periods, gaps = derive_batch(
        tmp_path, tmp_path / "tidy", definitions, rows
    )
    derived_domain = {
        row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF4004")
    }
    assert derived_domain == {"A": 1.5, "B": 2.5, "C": 3.5, "D": 2.5}
    derived_segment = {
        row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF4104")
    }
    assert derived_segment == segment
    average = {
        row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5002")
    }
    assert average == derived_domain
    average_segment = {
        row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5003")
    }
    assert average_segment == segment
    assert len(comparisons) == 16
    assert all(item["matched"] for item in comparisons)
    dims = json.loads(_by_metric(derived, "OF4004")[0]["dimensions"])
    assert "published NOF individual OF1xxx" in dims["input_basis"]
    assert "OF1082" in dims["component_metrics"]
    gap_ids = {gap["metric_id"] for gap in gaps}
    assert {"OF5004", "OF5007"} <= gap_ids
    assert "OF5000" not in periods


def test_summary_2025_26_combined_hcai_in_patient_safety(tmp_path):
    period = "2025-26 Q1"
    date = "Q1 2025/26"
    rows = []
    # Patient safety: OF1016=1, OF1061=1, OF1067=1, infections all 4.0 -> combined 4.0.
    for metric, value in [
        ("OF1016", 1.0), ("OF1061", 1.0), ("OF1067", 1.0),
        ("OF1020", 4.0), ("OF1048", 4.0), ("OF1088", 4.0),
    ]:
        rows.append(_row(period, date, metric, "A", value))
    rows.append(_row(period, date, "OF4002", "A", 1.75))
    derived, comparisons, _, _ = derive_batch(
        tmp_path,
        tmp_path / "tidy",
        {"OF4002": {"Description": "Patient safety domain score"}},
        rows,
    )
    patient_safety = _by_metric(derived, "OF4002")
    assert len(patient_safety) == 1
    assert round(float(patient_safety[0]["value"]), 2) == 1.75
    assert len(comparisons) == 1 and round(float(comparisons[0]["abs_diff"]), 6) == 0.0
    assert all(mid in BATCH_DEFINITIONS for mid in DOMAINS_25)
    assert HCAI_25 == ("OF1020", "OF1048", "OF1088")


def test_summary_2026_27_derives_domains_average_and_segments(tmp_path):
    period = "2026-27 Q1"
    date = "Q1 26/27"
    rows = []
    component_ids = sorted(set(AVERAGE_26_COMPONENTS) | set(HCAI_26))
    domain_ids = sorted(DOMAINS_26)
    segment_ids = [str(DOMAINS_26[mid]["segment"]) for mid in domain_ids]
    for code, base in {"E": 1.0, "F": 2.0, "G": 3.0, "H": 4.0}.items():
        for mid in component_ids:
            rows.append(_row(period, date, mid, code, base))
        for mid in domain_ids:
            rows.append(_row(period, date, mid, code, base))
        for mid in segment_ids:
            rows.append(_row(period, date, mid, code, base))
        rows.append(_row(period, date, "OF5202", code, base))
        rows.append(_row(period, date, "OF5203", code, {1.0: 1.0, 2.0: 2.0, 3.0: 4.0, 4.0: 4.0}[base]))
    derived, comparisons, periods, gaps = derive_batch(
        tmp_path, tmp_path / "tidy", {}, rows
    )
    for mid in domain_ids:
        assert {
            row["org_code"]: float(row["value"]) for row in _by_metric(derived, mid)
        } == {"E": 1.0, "F": 2.0, "G": 3.0, "H": 4.0}
    average = {
        row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5202")
    }
    assert average == {"E": 1.0, "F": 2.0, "G": 3.0, "H": 4.0}
    unadjusted = {
        row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5203")
    }
    assert unadjusted == {"E": 1.0, "F": 2.0, "G": 4.0, "H": 4.0}
    assert all(item["matched"] for item in comparisons)
    gap_ids = {gap["metric_id"] for gap in gaps}
    assert "OF5204" in gap_ids
    assert "OF5200" not in periods and "OF5204" not in periods


def test_summary_2026_27_infection_weighting(tmp_path):
    period = "2026-27 Q1"
    date = "Q1 26/27"
    rows = []
    # Set all non-infection components to 1 and infection components to 4.
    # Patient safety = mean(three non-infection scores 1, combined infection 4) = 1.75.
    # Average metric score = (39 components at 1 + combined infection 4) / 40 = 1.075.
    for mid in AVERAGE_26_COMPONENTS:
        rows.append(_row(period, date, mid, "A", 1.0))
    for mid in HCAI_26:
        rows.append(_row(period, date, mid, "A", 4.0))
    rows.append(_row(period, date, "OF4202", "A", 1.75))
    rows.append(_row(period, date, "OF5202", "A", 1.075))
    derived, comparisons, _, gaps = derive_batch(tmp_path, tmp_path / "tidy", {}, rows)
    patient_safety = _by_metric(derived, "OF4202")
    average = _by_metric(derived, "OF5202")
    assert len(patient_safety) == 1
    assert round(float(patient_safety[0]["value"]), 2) == 1.75
    assert len(average) == 1
    assert round(float(average[0]["value"]), 3) == 1.075
    assert all(item["matched"] for item in comparisons)
    assert any(gap["metric_id"] == "OF5204" for gap in gaps)


def test_summary_2025_26_uses_published_segment_flags(tmp_path):
    period = "2025-26 Q1"
    date = "Q1 2025/26"
    rows = []
    for code, segment in {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0}.items():
        rows.append(_row(period, date, "OF5003", code, segment))
        rows.append(_row(period, date, "OF5004", code, 1.0 if code in ("A", "C") else 0.0))
        rows.append(_row(period, date, "OF5007", code, 1.0 if code == "B" else 0.0))
    for code, value in {"A": 3.0, "B": 2.0, "C": 3.0, "D": 4.0}.items():
        rows.append(_row(period, date, "OF5000", code, value))
    for code, value in {"A": 3.0, "B": 5.0, "C": 3.0, "D": 4.0}.items():
        rows.append(_row(period, date, "OF5005", code, value))
    derived, comparisons, periods, _ = derive_batch(tmp_path, tmp_path / "tidy", {}, rows)
    adjusted = {row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5000")}
    final = {row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5005")}
    assert adjusted == {"A": 3.0, "B": 2.0, "C": 3.0, "D": 4.0}
    assert final == {"A": 3.0, "B": 5.0, "C": 3.0, "D": 4.0}
    assert all(item["matched"] for item in comparisons)
    assert set(periods["OF5000"]) == {period}
    assert set(periods["OF5005"]) == {period}


def test_summary_2026_27_uses_published_adjustment_flag(tmp_path):
    period = "2026-27 Q1"
    date = "Q1 26/27"
    rows = []
    for code, segment in {"E": 1.0, "F": 2.0, "G": 4.0}.items():
        rows.append(_row(period, date, "OF5203", code, segment))
        rows.append(_row(period, date, "OF5204", code, 1.0 if code in ("E", "G") else 0.0))
    for code, value in {"E": 3.0, "F": 2.0, "G": 4.0}.items():
        rows.append(_row(period, date, "OF5200", code, value))
    derived, comparisons, periods, gaps = derive_batch(tmp_path, tmp_path / "tidy", {}, rows)
    adjusted = {row["org_code"]: float(row["value"]) for row in _by_metric(derived, "OF5200")}
    assert adjusted == {"E": 3.0, "F": 2.0, "G": 4.0}
    assert all(item["matched"] for item in comparisons)
    assert "OF5200" in periods
    assert "OF5204" in {gap["metric_id"] for gap in gaps}
