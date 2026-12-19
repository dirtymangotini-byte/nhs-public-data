import json
from pathlib import Path

from nhs_public_data.nof_batch_urgent import (
    BATCH_DEFINITIONS,
    derive_batch,
)
from nhs_public_data.nof_derivation import _load_published_nof


def _load_inputs():
    metrics = json.loads(Path("data/reference/nof_metrics.json").read_text(encoding="utf-8"))
    definitions = {item["Metric_ID"]: item for item in metrics["metrics"]}
    published = _load_published_nof(Path("data/tidy"), list(BATCH_DEFINITIONS))
    return definitions, published


def _run():
    definitions, published = _load_inputs()
    return derive_batch(Path("data"), Path("data/tidy"), definitions, published)


def test_batch_urgent_definitions_complete():
    required = {"OF0004", "OF0008", "OF0013", "OF0014", "OF0015", "OF0017", "OF0057"}
    assert set(BATCH_DEFINITIONS) == required
    for definition in BATCH_DEFINITIONS.values():
        for key in (
            "formula",
            "numerator",
            "denominator",
            "unit",
            "source_dataset",
            "source_dataset_name",
            "tolerance",
            "tolerance_note",
            "period_mapping",
        ):
            assert definition.get(key)


def test_batch_urgent_all_seven_metrics_build_and_match_known_quarters():
    rows, comparisons, periods, gaps = _run()
    assert not gaps
    assert set(periods) == set(BATCH_DEFINITIONS)
    assert len(rows) == len(comparisons) == 2172
    assert len(rows) == sum(int(stats.get("derived_rows") or 0) for ps in periods.values() for stats in ps.values())

    # OF0008 is complete for both published periods.
    assert periods["OF0008"]["2026-27 Q1"]["compared"] == 131
    assert periods["OF0008"]["2026-27 Q1"]["matched"] == 131
    assert periods["OF0008"]["2026-27 Q2"]["compared"] == 130
    assert periods["OF0008"]["2026-27 Q2"]["matched"] == 130

    # OF0004 Q1 2026/27 matches all 11 ambulance trusts at whole-second precision.
    assert periods["OF0004"]["2026-27 Q1"]["matched"] == 11
    assert periods["OF0004"]["2026-27 Q1"]["tolerance"] == 0.5

    # OF0013 quarterly acute trust footprint: Q2 2025/26 and Q2 2026/27 match all trusts.
    assert periods["OF0013"]["2025-26 Q2"]["matched"] == 123
    assert periods["OF0013"]["2026-27 Q2"]["matched"] == 122
    assert periods["OF0013"]["2025-26 Q1"]["derived_rows"] == 123

    # OF0014 old T1&2 and new all-type/type-1-2 bases both construct complete rows.
    assert periods["OF0014"]["2025-26 Q2"]["matched"] == 118
    assert periods["OF0014"]["2025-26 Q3"]["matched"] == 119
    assert periods["OF0014"]["2026-27 Q1"]["tolerance"] == 0.01

    # OF0017 and OF0015 have all six and two periods respectively.
    assert len(periods["OF0017"]) == 6
    assert len(periods["OF0015"]) == 2
    assert periods["OF0017"]["2026-27 Q1"]["matched"] >= 7
    assert periods["OF0015"]["2026-27 Q1"]["matched"] == 6

    # OF0057 has all four 2025/26 quarters; differences from rounded UCR workbook are findings.
    assert set(periods["OF0057"]) == {"2025-26 Q1", "2025-26 Q2", "2025-26 Q3", "2025-26 Q4"}
    assert periods["OF0057"]["2025-26 Q1"]["derived_rows"] == 87


def test_batch_urgent_rows_record_sources_and_findings():
    rows, comparisons, periods, _ = _run()
    for row in rows:
        dims = json.loads(row["dimensions"])
        assert dims["source_urls"]
        assert dims["source_file_sha256s"]
        assert row["source_url"]
        assert row["source_file_sha256"]
        assert row["source"] == "nhs-oversight-framework-derived"
    mismatches = [c for c in comparisons if c["matched"] is False]
    assert mismatches
    # Largest OF0014 Q1 2025/26 difference is a withheld/suppressed partial month family,
    # and it is retained as a finding rather than tuned.
    assert any(c["metric_id"] == "OF0014" and c["quarter"] == "2025-26 Q1" and c["matched"] is False for c in comparisons)
    assert any(c["metric_id"] == "OF0015" and c["quarter"] == "2026-27 Q2" and c["matched"] is False for c in comparisons)
    assert any(c["metric_id"] == "OF0057" and c["matched"] is False for c in comparisons)
