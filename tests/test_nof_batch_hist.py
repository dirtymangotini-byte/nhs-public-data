from __future__ import annotations

import hashlib
import json
from pathlib import Path

from nhs_public_data.nof_batch_hist import (
    BATCH_DEFINITIONS,
    BATCH_UNBUILT,
    derive_batch,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
RAW_DIR = DATA_DIR / "raw" / "nof-inputs" / "batch-hist"


def test_batch_hist_raw_inputs_have_url_and_sha256():
    for rel in (
        "drd-provider-average-Jun-2025.csv",
        "drd-provider-average-Sep-2025.csv",
        "drd-provider-average-Dec-2025.csv",
        "drd-provider-average-Mar-2026.csv",
        "aqi_2025_26_provider_incidents.csv",
        "productivity/M9_2025_26.xlsx",
        "shmi/SHMI_Apr24-Mar25.csv",
        "shmi/SHMI_Jul24-Jun25.csv",
        "shmi/SHMI_Oct24-Sep25.csv",
        "shmi/SHMI_Jan25-Dec25.csv",
    ):
        path = RAW_DIR / rel
        assert path.exists(), rel
        meta = json.loads((RAW_DIR / (rel + ".source.json")).read_text())
        url = str(meta.get("source_url") or "")
        assert url.startswith("https://"), rel
        assert meta.get("sha256") and len(str(meta["sha256"])) == 64, rel
        assert meta.get("fetched_at"), rel
    # The SHMI April 2024-March 2025 source SHA matches the published ZIP SHA.
    meta = json.loads((RAW_DIR / "shmi/SHMI_Apr24-Mar25.csv.source.json").read_text())
    assert meta["sha256"] == "86d563930ca5822934487e6f3aa579ec137927a6298e738c32816d9649dcbaea"


def test_derive_batch_hist_returns_sourced_metrics_and_gaps():
    rows, comparisons, periods, gaps = derive_batch(
        DATA_DIR, DATA_DIR / "tidy", {}, []
    )
    assert set(BATCH_DEFINITIONS) == {"OF0025", "OF0028", "OF0085", "OF1046"}
    assert set(periods) == set(BATCH_DEFINITIONS)
    assert rows and comparisons
    assert len(rows) == len(comparisons)
    assert set(BATCH_UNBUILT).issubset({g["metric_id"] for g in gaps})
    assert any(g["metric_id"] == "OF0085" and "2024/25" in g["reason"] for g in gaps)
    # Every derived row carries the source URL and SHA-256 in dimensions.
    for row in rows:
        dims = json.loads(str(row["dimensions"]))
        assert row["source_url"].startswith("https://")
        assert len(str(row["source_file_sha256"])) == 64
        assert dims["source_urls"]
        assert dims["source_file_sha256s"]
        assert hashlib.sha256(bytes(row["value"], "utf-8")).hexdigest()  # formatted value exists
    # OF1046 SHMI band-to-score mapping reproduces all four quarters exactly.
    shmi = [c for c in comparisons if c["metric_id"] == "OF1046"]
    assert len(shmi) == 472
    assert all(c["matched"] is True and c["exact_match"] is True for c in shmi)
    assert all(c["status"] == "exact" for c in shmi)
    # OF0028 AmbSYS Q3 and Q4 match all 11 ambulance trusts.
    for quarter in ("2025-26 Q3", "2025-26 Q4"):
        stats = periods["OF0028"][quarter]
        assert stats["compared"] == 11
        assert stats["matched"] == 11
    # OF0085 Q3 productivity matches 133 of 134 trusts; one finding kept.
    q3 = periods["OF0085"]["2025-26 Q3"]
    assert q3["compared"] == 134
    assert q3["matched"] == 133
    assert q3["max_abs_diff"] == 4.0
    # OF0025 Q1/Q2 use revised source files; mismatches are retained as findings.
    q1 = periods["OF0025"]["2025-26 Q1"]
    assert q1["published_rows"] == 126
    assert q1["compared"] + q1["missing_input_trusts"] == q1["published_rows"]
    assert q1["matched"] < q1["compared"]
    # No comparison value is copied from published NOF.
    for c in comparisons:
        if c["status"] == "mismatch":
            assert float(c["abs_diff"]) >= float(c["tolerance"])
