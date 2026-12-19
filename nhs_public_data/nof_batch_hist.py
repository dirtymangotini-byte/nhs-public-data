"""Historical and legacy NOF derivations (batch hist).

Owned inputs live under ``data/raw/nof-inputs/batch-hist`` with ``.source.json``
sidecars recording the original publisher URL, fetch time and SHA-256.

Derived metrics in this module:
- OF0025: average days from discharge ready date to discharge (NHS England
  Discharge Ready Date monthly revised extracts).
- OF0028: percentage of ambulance incidents conveyed to emergency departments
  (NHS England AmbSYS time series, indicators A53 / A7).
- OF0085: implied productivity level (NHS England Productivity Growth
  Estimates, December 2025 publication, trust Table 1a).
- OF1046: Summary Hospital-level Mortality Indicator band score (NHS England
  Digital SHMI trust-level files).

Metrics whose public inputs or scoring rules are not reproducible stay in
``BATCH_UNBUILT`` with the publisher page checked and the exact missing item.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

BATCH_DIR = Path("nof-inputs/batch-hist")

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF0025": {
        "formula": (
            "Published provider average days from Discharge Ready Date to date of "
            "discharge (including zero-day delays). The technical specification defines "
            "it as total aggregate days from discharge ready date to date of discharge "
            "for patients discharged in the period divided by the total number of "
            "patients discharged; where a provider reports all discharges on the ready "
            "date the denominator is the total count of discharges."
        ),
        "numerator": "Total aggregate days from discharge ready date to actual discharge",
        "denominator": "Total patients discharged in the month (or total discharges where the reported denominator is zero)",
        "unit": "days",
        "source_dataset": "nof-inputs/nhs-discharge-ready-date",
        "source_dataset_name": "NHS England Discharge Ready Date monthly revised provider extracts",
        "tolerance": 0.05,
        "tolerance_note": (
            "Published NOF values are rounded to 1 decimal place in Q1/Q2 2025-26 and "
            "2 decimal places in Q3/Q4. Match tolerance is 0.05 days for Q1/Q2 and "
            "0.01 days for Q3/Q4. The source files are the July 2026 revised monthly "
            "CSVs; differences from the published NOF are kept as revision findings."
        ),
        "period_mapping": (
            "Published reporting date Jun-25 -> June 2025 revised monthly CSV; "
            "Sep-25 -> September 2025 revised monthly CSV; Dec-25 -> December 2025 "
            "revised monthly CSV; Mar-26 -> March 2026 revised monthly CSV"
        ),
    },
    "OF0028": {
        "formula": (
            "Sum of AmbSYS A53 (ambulance incidents conveyed to an emergency department) "
            "over the year-to-date months divided by sum of AmbSYS A7 (all ambulance "
            "incidents) over the same months * 100"
        ),
        "numerator": "AmbSYS indicator A53: count of incidents resulting in conveyance to an emergency department",
        "denominator": "AmbSYS indicator A7: total count of incidents",
        "unit": "percent",
        "source_dataset": "nof-inputs/nhs-ambulance-quality-indicators",
        "source_dataset_name": "NHS England Ambulance Systems Indicators (AmbSYS) time series",
        "tolerance": 0.05,
        "tolerance_note": (
            "Published NOF values are rounded to 1 decimal place; tolerance 0.05 "
            "percentage points covers display rounding. Differences above 0.05 are kept "
            "as real source/revision findings."
        ),
        "period_mapping": (
            "Year to date 25/26 -> April-June 2025; Year to date 2025/26 -> April-September "
            "2025; To Dec 2025 -> April-December 2025; 2025/26 -> April 2025-March 2026"
        ),
    },
    "OF0085": {
        "formula": (
            "NHS Productivity Growth Estimate for the trust: cost-weighted activity "
            "growth divided by real-terms resource growth, expressed as the percentage "
            "change against the same year-to-date period one year earlier (Table 1a "
            "productivity growth estimate, converted from fraction to percent)"
        ),
        "numerator": "Cost-weighted activity growth estimate (Table 1b numerator)",
        "denominator": "Real-terms resource (spending) growth estimate (Table 1c denominator)",
        "unit": "percent",
        "source_dataset": "nof-inputs/nhs-productivity-growth-estimates",
        "source_dataset_name": "NHS England NHS Productivity Growth Estimates trust tables",
        "tolerance": 0.01,
        "tolerance_note": (
            "Published NOF values are rounded to 2 decimal places; tolerance 0.01 "
            "percentage points. The source workbook publishes trust estimates rounded "
            "to 3 decimal places as fractions (0.1 percentage point); differences "
            "above 0.01 are kept as source-vintage/rounding findings."
        ),
        "period_mapping": (
            "2025-26 Q2 -> Jun-25 year-to-date column (M3 2025/26); 2025-26 Q3 -> "
            "Sep-25 year-to-date column (M6 2025/26); 2025-26 Q4 -> Dec-25 year-to-date "
            "column (M9 2025/26), all from the December 2025 publication workbook. "
            "2025-26 Q1 (To M12 2024/25 vs 2023/24) has no public trust-level M12 "
            "2024/25 table found and is not built."
        ),
    },
    "OF1046": {
        "formula": (
            "SHMI trust band translated to the NOF score: lower than expected (SHMI "
            "band 3) -> 1.00; as expected (band 2) -> 2.00; higher than expected "
            "(band 1) -> 3.00. No trust is worse than expected in the published NOF "
            "score scale, so band 1 maps to 3.00."
        ),
        "numerator": "SHMI banding: 1 = higher than expected, 2 = as expected, 3 = lower than expected",
        "denominator": "Not applicable (band score)",
        "unit": "score",
        "source_dataset": "nof-inputs/nhs-shmi",
        "source_dataset_name": "NHS England Digital Summary Hospital-level Mortality Indicator (SHMI) trust-level data",
        "tolerance": 0.01,
        "tolerance_note": "SHMI band scores are exact integers 1-3; tolerance 0.01.",
        "period_mapping": (
            "2025-26 Q1 -> Apr 2024-Mar 2025 SHMI trust file; 2025-26 Q2 -> Jul 2024-Jun "
            "2025; 2025-26 Q3 -> Oct 2024-Sep 2025; 2025-26 Q4 -> Jan 2025-Dec 2025 "
            "(published reporting-date label says 'Jan 24 - Dec 25'; the matching "
            "published SHMI rolling 12-month file is Jan 2025-Dec 2025)"
        ),
    },
}

BATCH_UNBUILT: dict[str, str] = {
    "OF0041": (
        "Checked NHS England Digital Mental Health Services Monthly Statistics (MHSDS) "
        "performance June 2026 page and data file on 2026-12-19: the provider-level "
        "MHS95 rolling 12-month measure is public in the MHSDS monthly data ZIPs (the "
        "June 2026 main CSV is 173 MB uncompressed). It was not rebuilt in this batch "
        "because eight monthly publication cuts (current and prior year for Jun-26, "
        "Sep-26, Dec-25 and Mar-26) plus the exact eligible-contact exclusion coding "
        "would be needed to reconstruct each annual comparison; no value is substituted "
        "from published NOF rows."
    ),
    "OF0063": (
        "Checked NHS England Digital Mental Health Services Monthly Statistics (MHSDS) "
        "performance June 2026 page and data file on 2026-12-19: metrics MHS140, MHS100 "
        "and MHS100b are public in the MHSDS monthly main CSV (173 MB uncompressed in "
        "June 2026). This batch did not rebuild the monthly adult acute discharge "
        "cohort for all twelve months of 2025/26 and the exact 18-64 bed-type filters; "
        "no value is substituted from published NOF rows."
    ),
    "OF0106": (
        "Checked the NHS oversight framework technical metric specification 2025/26 on "
        "2026-12-19 (https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/): "
        "the published source says 'NHS England does not currently publish operational "
        "plan data, this metric is based on internal management information and "
        "published 18 week performance'. The planned 18-week performance denominator "
        "is not public, so OF0106 cannot be built."
    ),
    "OF1035": (
        "Checked the CQC community mental health survey 2025 publication page and "
        "trust-level benchmark ODS on 2026-12-19; technical specification says the "
        "section 12 overall-experience band uses proprietary CQC methodology. The "
        "public CQC benchmark ODS section-12/question-40 bands do not reproduce the "
        "published NOF scores (for example, trusts published as 1.0 and 4.0 both have "
        "public band 4), so no exact documented scoring mapping is public and the "
        "metric is not built rather than guessed."
    ),
    "OF1067": (
        "Checked the CQC 'Using CQC data' page on 2026-12-19 and the technical "
        "specification: OF1067 applies the latest CQC safe-domain rating awarded in "
        "the previous 24 months, with a different historical award cut-off for each "
        "quarter. CQC publishes current ratings, not the dated quarterly historical "
        "snapshot of safe-domain ratings and award date needed to reconstruct the "
        "2025/26 Q1-Q4 cohorts; not built."
    ),
    "OF1069": (
        "Checked the CQC adult inpatient survey 2024 page and trust-level benchmark "
        "ODS on 2026-12-19; technical specification says the section 11 band uses "
        "proprietary CQC methodology. The public ODS bands and question scores do not "
        "reproduce the published NOF score mapping exactly, so no exact documented "
        "rule is public and the metric is not built rather than guessed."
    ),
    "OF1080": (
        "Checked the NHS oversight framework technical metric specification 2025/26 on "
        "2026-12-19: OF1080 combines the planned surplus/deficit score and the "
        "variance-to-plan score, and the specification states both are based on annual "
        "and monthly financial returns that are 'not currently published'. Without "
        "those two underlying scores the sixteen-box combined finance score cannot be "
        "built."
    ),
}


def _raw_dir(out_dir: Path) -> Path:
    return Path(out_dir) / "raw" / BATCH_DIR


def _meta(raw_dir: Path, relpath: str) -> dict[str, object]:
    source_path = raw_dir / (relpath + ".source.json")
    if source_path.exists():
        try:
            return json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {}


def _number(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "[z]", "[x]", "NA", "N/A", "*"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _published_by_metric(
    published_rows: list[dict[str, object]],
    tidy_dir: Path | None,
    out_dir: Path,
) -> dict[str, dict[str, dict[str, dict[str, object]]]]:
    rows = list(published_rows or [])
    if tidy_dir and not any(
        str(row.get("metric") or "") in BATCH_DEFINITIONS for row in rows
    ):
        try:
            from .nof_derivation import _load_published_nof

            rows = _load_published_nof(tidy_dir, list(BATCH_DEFINITIONS))
        except Exception:  # noqa: BLE001 - callers can pass published_rows directly
            pass
    grouped: dict[str, dict[str, dict[str, dict[str, object]]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for row in rows:
        mid = str(row.get("metric") or "")
        if mid not in BATCH_DEFINITIONS:
            continue
        code = str(row.get("org_code") or "")
        if code:
            grouped[mid][str(row.get("period") or "")][code] = row
    return grouped


def _derive_discharge_ready(
    out_dir: Path,
    pub: dict[str, dict[str, dict[str, object]]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    raw_dir = _raw_dir(out_dir)
    mid = "OF0025"
    definition = BATCH_DEFINITIONS[mid]
    specs = {
        "2025-26 Q1": ("drd-provider-average-Jun-2025.csv", "Jun-25", 1, 0.05),
        "2025-26 Q2": ("drd-provider-average-Sep-2025.csv", "Sep-25", 1, 0.05),
        "2025-26 Q3": ("drd-provider-average-Dec-2025.csv", "Dec-25", 2, 0.01),
        "2025-26 Q4": ("drd-provider-average-Mar-2026.csv", "Mar-26", 2, 0.01),
    }
    rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    pred = nd._load_definitions(out_dir, out_dir / "tidy")
    for quarter, (filename, reporting_date, round_dp, tolerance) in specs.items():
        path = raw_dir / filename
        if not path.exists():
            gaps.append({"metric_id": mid, "reason": f"Input file {filename} is absent from {raw_dir}."})
            continue
        meta = _meta(raw_dir, filename)
        url = str(meta.get("source_url") or "")
        sha = str(meta.get("sha256") or "")
        fetched_at = str(meta.get("fetched_at") or utc_now())
        inputs: dict[str, tuple[float, str]] = {}
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for item in csv.DictReader(handle):
                code = str(item.get("code") or "").strip()
                value = _number(item.get("value"))
                if code and value is not None:
                    inputs[code] = (value, str(item.get("org_name") or "").strip())
        pub_group = pub.get(mid, {}).get(quarter, {})
        stats: dict[str, object] = {
            "quarter": quarter,
            "reporting_date": reporting_date,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": tolerance,
            "round_dp": round_dp,
            "missing_input_trusts": 0,
            "missing_input_codes": [],
        }
        diffs: list[float] = []
        for code, pub_row in sorted(pub_group.items()):
            pub_value = pub_row.get("value")
            if code not in inputs or pub_value is None:
                stats["missing_input_trusts"] += 1
                stats["missing_input_codes"].append(code)  # type: ignore[union-attr]
                continue
            value, input_name = inputs[code]
            org_name = str(pub_row.get("org_name") or input_name)
            dims = {
                "reporting_date_publication": reporting_date,
                "input_measure": "Average days from Discharge Ready Date to date of discharge (inc 0 day delays)",
                "input_basis": "provider_level_published_average",
                "source_urls": [url] if url else [],
                "source_file_sha256s": [sha] if sha else [],
                "source_page": "https://www.england.nhs.uk/statistics/statistical-work-areas/discharge-delays/discharge-ready-date/",
            }
            rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": str(pred.get(mid, {}).get("Description") or "")},
                    quarter={"period": quarter, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=value,
                    dimensions=dims,
                    source_url=url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = nd._comparison_row(
                metric_id=mid,
                description=str(pred.get(mid, {}).get("Description") or ""),
                quarter_label=quarter,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value,
                tolerance=tolerance,
                source_dataset=str(definition["source_dataset"]),
                round_dp=round_dp,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        periods[quarter] = stats
    return rows, comparisons, {mid: periods}, gaps


def _derive_ambulance_conveyance(
    out_dir: Path,
    pub: dict[str, dict[str, dict[str, object]]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    raw_dir = _raw_dir(out_dir)
    mid = "OF0028"
    definition = BATCH_DEFINITIONS[mid]
    filename = "aqi_2025_26_provider_incidents.csv"
    path = raw_dir / filename
    rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    if not path.exists():
        return rows, comparisons, {mid: periods}, [{"metric_id": mid, "reason": f"Input file {filename} is absent."}]
    meta = _meta(raw_dir, filename)
    url = str(meta.get("source_url") or "")
    sha = str(meta.get("sha256") or "")
    fetched_at = str(meta.get("fetched_at") or utc_now())
    pred = nd._load_definitions(out_dir, out_dir / "tidy")
    by_trust: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    names: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for item in csv.DictReader(handle):
            code = str(item.get("trust_code") or "").strip()
            month = int(float(item.get("month_index") or 0))
            a7 = _number(item.get("all_incidents_A7"))
            a53 = _number(item.get("convey_to_ed_A53"))
            if not code or not month or a7 is None or a53 is None:
                continue
            names[code] = str(item.get("trust_name") or "").strip()
            by_trust[code][month][0] += a53
            by_trust[code][month][1] += a7
    specs = {
        "2025-26 Q1": ("Year to date 25/26", 3),
        "2025-26 Q2": ("Year to date 2025/26", 6),
        "2025-26 Q3": ("To Dec 2025", 9),
        "2025-26 Q4": ("2025/26", 12),
    }
    for quarter, (reporting_date, end_month) in specs.items():
        pub_group = pub.get(mid, {}).get(quarter, {})
        stats: dict[str, object] = {
            "quarter": quarter,
            "reporting_date": reporting_date,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": float(definition["tolerance"]),
            "round_dp": 1,
            "missing_input_trusts": 0,
            "missing_input_codes": [],
        }
        diffs: list[float] = []
        for code, pub_row in sorted(pub_group.items()):
            pub_value = pub_row.get("value")
            month_values = by_trust.get(code)
            if not month_values or pub_value is None:
                stats["missing_input_trusts"] += 1
                stats["missing_input_codes"].append(code)  # type: ignore[union-attr]
                continue
            numerator = sum(month_values[i][0] for i in range(1, end_month + 1))
            denominator = sum(month_values[i][1] for i in range(1, end_month + 1))
            if denominator <= 0:
                stats["missing_input_trusts"] += 1
                stats["missing_input_codes"].append(code)  # type: ignore[union-attr]
                continue
            value = numerator / denominator * 100.0
            org_name = str(pub_row.get("org_name") or names.get(code) or "")
            dims = {
                "input_measure": "AmbSYS A53 (convey to ED) / AmbSYS A7 (all incidents) * 100",
                "numerator_A53": round(numerator, 4),
                "denominator_A7": round(denominator, 4),
                "ytd_end_month": end_month,
                "source_urls": [url] if url else [],
                "source_file_sha256s": [sha] if sha else [],
                "source_sheet": "Raw",
            }
            rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": str(pred.get(mid, {}).get("Description") or "")},
                    quarter={"period": quarter, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=value,
                    dimensions=dims,
                    source_url=url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = nd._comparison_row(
                metric_id=mid,
                description=str(pred.get(mid, {}).get("Description") or ""),
                quarter_label=quarter,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
                round_dp=1,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        periods[quarter] = stats
    return rows, comparisons, {mid: periods}, gaps


def _derive_productivity(
    out_dir: Path,
    pub: dict[str, dict[str, dict[str, object]]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    raw_dir = _raw_dir(out_dir)
    mid = "OF0085"
    definition = BATCH_DEFINITIONS[mid]
    rel = "productivity/M9_2025_26.xlsx"
    path = raw_dir / rel
    rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = [
        {
            "metric_id": mid,
            "reason": (
                "2025-26 Q1 (reporting date To M12 2024/25 vs 2023/24) is not built: "
                "no public trust-level M12 2024/25 NHS Productivity Growth Estimates "
                "table was found. NHS England's monthly trust productivity publication "
                "starts at M7 YTD 2025/26 (12 February 2026); the published Q1 2025-26 "
                "NOF values therefore have no matching public source table in this batch."
            ),
        }
    ]
    if not path.exists():
        return rows, comparisons, {mid: periods}, gaps
    meta = _meta(raw_dir, rel)
    url = str(meta.get("source_url") or "")
    sha = str(meta.get("sha256") or "")
    fetched_at = str(meta.get("fetched_at") or utc_now())
    pred = nd._load_definitions(out_dir, out_dir / "tidy")
    try:
        import openpyxl

        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheet = workbook["Table 1a"]
        all_rows = list(sheet.iter_rows(values_only=True))
        workbook.close()
    except Exception as exc:  # noqa: BLE001
        return rows, comparisons, {mid: periods}, gaps + [
            {"metric_id": mid, "reason": f"Could not read {rel}: {exc}"}
        ]
    header_index = next(
        (i for i, row in enumerate(all_rows) if row and row[0] == "ODS Code"),
        None,
    )
    if header_index is None:
        return rows, comparisons, {mid: periods}, gaps + [
            {"metric_id": mid, "reason": f"No 'ODS Code' header found in {rel}."}
        ]
    header = all_rows[header_index]
    column_map: dict[str, int] = {}
    for header_label, column in [("Jun-25", "2025-26 Q2"), ("Sep-25", "2025-26 Q3"), ("Dec-25", "2025-26 Q4")]:
        idx = next((i for i, value in enumerate(header) if value and str(value).startswith(header_label)), None)
        if idx is not None:
            column_map[column] = idx
    values_by_period: dict[str, dict[str, float]] = {p: {} for p in column_map}
    names: dict[str, str] = {}
    for row in all_rows[header_index + 1 :]:
        if not row or not row[0] or len(row) < 3:
            continue
        code = str(row[0]).strip()
        org_type = str(row[2] or "")
        if not code or org_type in ("National", "Region"):
            continue
        names[code] = str(row[1] or "").strip()
        for quarter, idx in column_map.items():
            value = row[idx] if idx < len(row) else None
            if isinstance(value, (int, float)):
                values_by_period[quarter][code] = float(value) * 100.0
    reporting_by_quarter = {
        "2025-26 Q2": "Q1 2025/26 vs Q1 2024/25",
        "2025-26 Q3": "Q2 2025/26 vs Q2 2024/25",
        "2025-26 Q4": "Q3 2025/26 vs Q3 2024/25",
    }
    for quarter in ("2025-26 Q2", "2025-26 Q3", "2025-26 Q4"):
        if quarter not in column_map:
            continue
        pub_group = pub.get(mid, {}).get(quarter, {})
        reporting_date = reporting_by_quarter[quarter]
        stats: dict[str, object] = {
            "quarter": quarter,
            "reporting_date": reporting_date,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": float(definition["tolerance"]),
            "round_dp": 2,
            "missing_input_trusts": 0,
            "missing_input_codes": [],
        }
        diffs: list[float] = []
        for code, pub_row in sorted(pub_group.items()):
            pub_value = pub_row.get("value")
            value = values_by_period.get(quarter, {}).get(code)
            if value is None or pub_value is None:
                stats["missing_input_trusts"] += 1
                stats["missing_input_codes"].append(code)  # type: ignore[union-attr]
                continue
            org_name = str(pub_row.get("org_name") or names.get(code) or "")
            dims = {
                "input_measure": "NHS Productivity Growth Estimate (Table 1a productivity growth estimate)",
                "workbook_column": {"2025-26 Q2": "Jun-25", "2025-26 Q3": "Sep-25", "2025-26 Q4": "Dec-25"}[quarter],
                "input_basis": "trust_level_productivity_growth_fraction_times_100",
                "source_urls": [url] if url else [],
                "source_file_sha256s": [sha] if sha else [],
                "source_page": meta.get("source_page", ""),
            }
            rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": str(pred.get(mid, {}).get("Description") or "")},
                    quarter={"period": quarter, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=value,
                    dimensions=dims,
                    source_url=url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = nd._comparison_row(
                metric_id=mid,
                description=str(pred.get(mid, {}).get("Description") or ""),
                quarter_label=quarter,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
                round_dp=2,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        periods[quarter] = stats
    return rows, comparisons, {mid: periods}, gaps


def _derive_shmi(
    out_dir: Path,
    pub: dict[str, dict[str, dict[str, object]]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    raw_dir = _raw_dir(out_dir)
    mid = "OF1046"
    definition = BATCH_DEFINITIONS[mid]
    specs = {
        "2025-26 Q1": ("shmi/SHMI_Apr24-Mar25.csv", "Apr 24 - Mar 25"),
        "2025-26 Q2": ("shmi/SHMI_Jul24-Jun25.csv", "Jul 24 - Jun 25"),
        "2025-26 Q3": ("shmi/SHMI_Oct24-Sep25.csv", "Oct 24 - Sep 25"),
        "2025-26 Q4": ("shmi/SHMI_Jan25-Dec25.csv", "Jan 25 - Dec 25"),
    }
    rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    pred = nd._load_definitions(out_dir, out_dir / "tidy")
    band_to_score = {3: 1.0, 2: 2.0, 1: 3.0}
    for quarter, (rel, reporting_date) in specs.items():
        path = raw_dir / rel
        if not path.exists():
            gaps.append({"metric_id": mid, "reason": f"Input file {rel} is absent."})
            continue
        meta = _meta(raw_dir, rel)
        url = str(meta.get("source_url") or "")
        sha = str(meta.get("sha256") or "")
        fetched_at = str(meta.get("fetched_at") or utc_now())
        bands: dict[str, int] = {}
        names: dict[str, str] = {}
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for item in csv.DictReader(handle):
                code = str(item.get("PROVIDER_CODE") or "").strip()
                band_value = _number(item.get("SHMI_BANDING"))
                if not code or band_value is None:
                    continue
                bands[code] = int(round(band_value))
                names[code] = str(item.get("PROVIDER_NAME") or "").strip()
        pub_group = pub.get(mid, {}).get(quarter, {})
        stats: dict[str, object] = {
            "quarter": quarter,
            "reporting_date": reporting_date,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": float(definition["tolerance"]),
            "round_dp": 2,
            "missing_input_trusts": 0,
            "missing_input_codes": [],
        }
        diffs: list[float] = []
        for code, pub_row in sorted(pub_group.items()):
            pub_value = pub_row.get("value")
            band = bands.get(code)
            if band is None or band not in band_to_score or pub_value is None:
                stats["missing_input_trusts"] += 1
                stats["missing_input_codes"].append(code)  # type: ignore[union-attr]
                continue
            value = band_to_score[band]
            org_name = str(pub_row.get("org_name") or names.get(code) or "")
            dims = {
                "shmi_banding": band,
                "shmi_banding_meaning": "1 = higher than expected, 2 = as expected, 3 = lower than expected",
                "score_mapping": "SHMI band 3 -> 1.00; band 2 -> 2.00; band 1 -> 3.00",
                "source_urls": [url] if url else [],
                "source_file_sha256s": [sha] if sha else [],
                "source_page": meta.get("source_page", ""),
            }
            rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": str(pred.get(mid, {}).get("Description") or "")},
                    quarter={"period": quarter, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=value,
                    dimensions=dims,
                    source_url=url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = nd._comparison_row(
                metric_id=mid,
                description=str(pred.get(mid, {}).get("Description") or ""),
                quarter_label=quarter,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
                round_dp=2,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        periods[quarter] = stats
    return rows, comparisons, {mid: periods}, gaps


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def derive_batch(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[
    list[dict[str, object]],
    list[dict[str, object]],
    dict[str, dict[str, object]],
    list[dict[str, object]],
]:
    """Derive historical/legacy NOF metrics in this batch.

    Returns ``(derived_rows, comparisons, metric_periods, gaps)`` in the same
    shape as the other NOF derivation functions.
    """
    out_dir = Path(out_dir)
    tidy_dir = Path(tidy_dir)
    pub = _published_by_metric(published_rows, tidy_dir, out_dir)
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    for fn in (
        _derive_discharge_ready,
        _derive_ambulance_conveyance,
        _derive_productivity,
        _derive_shmi,
    ):
        rows, comps, periods, fn_gaps = fn(out_dir, pub)
        derived_rows.extend(rows)
        comparisons.extend(comps)
        for metric_id, stats in periods.items():
            metric_periods.setdefault(metric_id, {}).update(stats)
        gaps.extend(fn_gaps)
    for metric_id, reason in BATCH_UNBUILT.items():
        gaps.append({"metric_id": metric_id, "reason": reason})
    return derived_rows, comparisons, metric_periods, gaps
