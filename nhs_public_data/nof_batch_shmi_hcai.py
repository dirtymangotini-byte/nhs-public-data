"""SHMI score and HCAI 2026/27 score-input derivations.

Owned inputs live under ``data/raw/nof-inputs/batch-shmi-hcai`` with
``.source.json`` sidecars recording the original publisher URL, fetch time and
SHA-256.

Derived metrics:
- OF2046 (SHMI score, 2026/27 Q1/Q2): SHMI band translated with the documented
  2025/26 NOF rule (lower than expected -> 1, as expected -> 2, higher than
  expected -> 3).  Because the 2026/27 per-metric scoring rule is not published,
  comparison rows are marked ``rule not published`` and the derived values are
  unverified legacy-rule values.
- Raw NOF inputs OF0048 (E. coli) and OF0088 (C. difficile) for 2026/27 Q1/Q2:
  HOHA + COHA cases from the UKHSA monthly ODS divided by the 2026/27 NHS
  Standard Contract trust thresholds (or actual cases where threshold is 0).
  These raw rows let ``derive_scores`` produce OF2048/OF2088; the 2026/27
  scoring rule is not published, so those score comparisons remain
  ``rule not published`` and unverified.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

from .http import sha256_file, utc_now
from .nof_batch_other import _month_range, _parse_hcai_ods

RAW_SUBDIR = Path("raw") / "nof-inputs" / "batch-shmi-hcai"
TECH_SPEC_2025_26_URL = (
    "https://www.england.nhs.uk/long-read/"
    "nhs-oversight-framework-technical-metric-specification-document-2025-26/"
)

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF2046": {
        "formula": (
            "SHMI trust band translated to the NOF score using the documented "
            "2025/26 technical annex rule: lower than expected (SHMI band 3) -> "
            "1.00; as expected (band 2) -> 2.00; higher than expected (band 1) -> "
            "3.00. No trust is worse than expected in the published NOF score "
            "scale, so band 1 maps to 3.00."
        ),
        "numerator": "SHMI banding: 1 = higher than expected, 2 = as expected, 3 = lower than expected",
        "denominator": "Not applicable (band score)",
        "unit": "score",
        "source_dataset": "nof-inputs/batch-shmi-hcai/nhs-shmi",
        "source_dataset_name": "NHS England Digital Summary Hospital-level Mortality Indicator (SHMI) trust-level data",
        "tolerance": 0.01,
        "tolerance_note": (
            "SHMI band scores are exact values 1-3; tolerance 0.01. The 2025/26 "
            "technical annex documents the band-to-score mapping; the separate "
            "2026/27 per-metric scoring rule is not published, so rows are kept "
            "as rule-not-published legacy-rule values."
        ),
        "period_mapping": (
            "2026-27 Q1 -> Apr 2025-Mar 2026 SHMI trust file; "
            "2026-27 Q2 -> Jul 2025-Jun 2026 SHMI trust file"
        ),
        "rule_source_url": TECH_SPEC_2025_26_URL,
    },
}

SHMI_FILES = {
    "2026-27 Q1": ("shmi/SHMI_Apr25-Mar26.csv", "Apr 25 - Mar 26"),
    "2026-27 Q2": ("shmi/SHMI_Jul25-Jun26.csv", "Jul 25 - Jun 26"),
}

HCAI_WINDOWS = [
    ("2026-27 Q1", "Q1 26/27", "2025-07", "2026-06", "E-coli-monthly-table-2026-june.ods", "CDI-monthly-table-2026-june.ods"),
    ("2026-27 Q2", "Q2 26/27", "2025-10", "2026-09", "E-coli-monthly-table-2026-september.ods", "CDI-monthly-table-2026-september.ods"),
]


def _meta(raw_dir: Path, rel: str) -> dict[str, object]:
    path = raw_dir / rel
    sidecar = raw_dir / (rel + ".source.json")
    payload: dict[str, object] = {}
    if sidecar.exists():
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
    payload["path"] = str(path)
    payload["sha256"] = sha256_file(path) if path.exists() else str(payload.get("sha256") or payload.get("source_file_sha256") or "")
    payload["url"] = str(payload.get("source_url") or payload.get("direct_url") or payload.get("url") or "")
    payload["fetched_at"] = str(payload.get("fetched_at") or utc_now())
    payload["source_page"] = str(payload.get("source_page") or payload.get("page_url") or "")
    return payload


def _load_thresholds(raw_dir: Path) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    path = raw_dir / "hcai/thresholds-2026-27.csv"
    if not path.exists():
        return out
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            code = str(row.get("org_code") or "").strip()
            if not code:
                continue
            out[code] = {
                "CDI": int(float(row.get("cdi_threshold_2026_27") or 0)),
                "E-coli": int(float(row.get("ecoli_threshold_2026_27") or 0)),
            }
    return out


def _derive_of2046(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    raw_dir: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    mid = "OF2046"
    definition = BATCH_DEFINITIONS[mid]
    description = str(definitions.get(mid, {}).get("Description") or "Summary Hospital-level Mortality Indicator")
    pub_by_period: dict[str, dict[str, dict[str, object]]] = defaultdict(dict)
    for row in published_rows:
        if str(row.get("metric") or "") == mid:
            pub_by_period[str(row.get("period") or "")][str(row.get("org_code") or "")] = row
    rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    band_to_score = {3: 1.0, 2: 2.0, 1: 3.0}
    for quarter, (rel, reporting_date) in SHMI_FILES.items():
        path = raw_dir / rel
        meta = _meta(raw_dir, rel)
        pub_group = pub_by_period.get(quarter, {})
        stats: dict[str, object] = {
            "quarter": quarter,
            "reporting_date": reporting_date,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "rule_not_published_rows": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": float(definition["tolerance"]),
            "observed_exact_matches": 0,
        }
        if not path.exists():
            stats["gap"] = f"Input file {rel} is absent."
            gaps.append({"metric_id": mid, **stats})
            periods[quarter] = stats
            continue
        bands: dict[str, int] = {}
        names: dict[str, str] = {}
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for item in csv.DictReader(handle):
                code = str(item.get("PROVIDER_CODE") or "").strip()
                try:
                    band = int(float(item.get("SHMI_BANDING") or ""))
                except (TypeError, ValueError):
                    continue
                if not code:
                    continue
                bands[code] = band
                names[code] = str(item.get("PROVIDER_NAME") or "").strip()
        url = str(meta.get("url") or "")
        sha = str(meta.get("sha256") or "")
        fetched_at = str(meta.get("fetched_at") or "")
        observed_exact = 0
        for code in sorted(set(bands) | set(pub_group)):
            band = bands.get(code)
            if band not in band_to_score:
                continue
            value = band_to_score[band]
            pub_row = pub_group.get(code)
            org_name = str((pub_row or {}).get("org_name") or names.get(code) or "")
            dims = {
                "shmi_banding": band,
                "shmi_banding_meaning": "1 = higher than expected, 2 = as expected, 3 = lower than expected",
                "score_mapping": "2025/26 technical annex: band 3 -> 1.00; band 2 -> 2.00; band 1 -> 3.00",
                "rule_not_published": True,
                "rule_status": "rule not published",
                "legacy_rule": "2025/26 technical metric specification SHMI band-to-score rule",
                "verified": False,
                "verification_label": "UNVERIFIED LEGACY-RULE VALUE - 2026/27 SCORING RULE NOT PUBLISHED",
                "source_urls": [url] if url else [],
                "source_file_sha256s": [sha] if sha else [],
                "source_page": str(meta.get("source_page") or ""),
            }
            rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": description},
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
            stats["derived_rows"] += 1  # type: ignore[operator]
            if pub_row is not None and pub_row.get("value") is not None:
                pub_value = float(pub_row["value"])  # type: ignore[arg-type]
                comparison = nd._comparison_row(
                    metric_id=mid,
                    description=description,
                    quarter_label=quarter,
                    reporting_date=reporting_date,
                    org_code=code,
                    org_name=org_name,
                    published_value=pub_value,
                    derived_value=value,
                    tolerance=float(definition["tolerance"]),
                    source_dataset=str(definition["source_dataset"]),
                    round_dp=2,
                )
                if comparison.get("exact_match"):
                    observed_exact += 1
                comparison["status"] = "rule not published"
                comparison["matched"] = None
                comparison["exact_match"] = None
                comparisons.append(comparison)
                stats["rule_not_published_rows"] += 1  # type: ignore[operator]
        stats["observed_exact_matches"] = observed_exact
        periods[quarter] = stats
    return rows, comparisons, {mid: periods}, gaps


def _derive_hcai_raw_inputs(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    raw_dir: Path,
) -> tuple[list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_batch_other
    from . import nof_derivation as nd

    rows: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    thresholds = _load_thresholds(raw_dir)
    threshold_meta = _meta(raw_dir, "hcai/thresholds-2026-27.csv")
    threshold_pdf_meta = _meta(raw_dir, "hcai/nhs-standard-contract-202627-hcai-thresholds.pdf")
    if not thresholds:
        return rows, periods, [{"metric_id": "OF0048", "reason": "2026/27 HCAI threshold table is absent."}]
    for metric_id, prefix, file_index in (("OF0048", "E-coli", 4), ("OF0088", "CDI", 5)):
        definition = dict(nof_batch_other.BATCH_DEFINITIONS[metric_id])
        definition.update({
            "formula": (
                f"HOHA + COHA {prefix} cases over the 12 rolling months divided by the "
                "published NHS Standard Contract 2026/27 trust threshold; where the "
                "threshold is 0 the actual case count is shown."
            ),
            "numerator": f"HOHA + COHA {prefix} cases for the NHS acute trust over the NOF 12-month rolling window in the UKHSA monthly table",
            "denominator": "NHS Standard Contract 2026/27 trust threshold (published Table 3); 0 -> show cases",
            "source_dataset": "nof-inputs/batch-shmi-hcai/ukhsa-hcai-and-2026-27-thresholds",
            "source_dataset_name": (
                "UKHSA HCAI monthly tables plus NHS Standard Contract 2026/27 HCAI trust thresholds"
            ),
            "period_mapping": (
                "2026-27 Q1 reporting date Q1 26/27 -> 12 months Jul 2025-Jun 2026; "
                "2026-27 Q2 reporting date Q2 26/27 -> 12 months Oct 2025-Sep 2026"
            ),
        })
        description = str(
            definitions.get(metric_id, {}).get("Description")
            or ("Rate of e-coli" if metric_id == "OF0048" else "Rate of c-difficile")
        )
        for quarter, reporting_date, start, end, ecoli_file, cdi_file in HCAI_WINDOWS:
            filename = ecoli_file if prefix == "E-coli" else cdi_file
            path = raw_dir / "hcai" / filename
            meta = _meta(raw_dir, "hcai/" + filename)
            if not path.exists():
                gaps.append({"metric_id": metric_id, "reason": f"UKHSA input file {filename} is absent."})
                continue
            data, names = _parse_hcai_ods(path, prefix)
            months = _month_range(start, end)
            source_urls = [str(meta.get("url") or ""), str(threshold_pdf_meta.get("url") or "")]
            source_shas = [str(meta.get("sha256") or ""), str(threshold_pdf_meta.get("sha256") or "")]
            derived_count = 0
            for code, month_counts in sorted(data.items()):
                if code not in thresholds:
                    continue
                threshold = thresholds[code][prefix]
                cases = sum(month_counts.get(month, 0.0) for month in months)
                value = cases / threshold if threshold > 0 else cases
                dims = {
                    "nof_reporting_date": reporting_date,
                    "input_months": months,
                    "input_window": f"{months[0]} to {months[-1]}",
                    "numerator": cases,
                    "denominator": threshold,
                    "threshold_2026_27": threshold,
                    "threshold_zero_actual_cases_shown": threshold == 0,
                    "threshold_source_url": str(threshold_pdf_meta.get("url") or ""),
                    "threshold_source_sha256": str(threshold_pdf_meta.get("sha256") or ""),
                    "threshold_extracted_csv": "hcai/thresholds-2026-27.csv",
                    "threshold_extracted_csv_sha256": str(threshold_meta.get("sha256") or ""),
                    "source_urls": [u for u in source_urls if u],
                    "source_file_sha256s": [s for s in source_shas if s],
                    "purpose": f"Derived raw input for 2026/27 score metric {'OF2048' if metric_id == 'OF0048' else 'OF2088'}; raw {metric_id} is not published in the 2026/27 NOF tables.",
                }
                rows.append(
                    nd._nof_derived_row(
                        metric_id=metric_id,
                        definition={**definition, "Description": description},
                        quarter={"period": quarter, "reporting_date": reporting_date},
                        org_code=code,
                        org_name=names.get(code) or "",
                        value=value,
                        dimensions=dims,
                        source_url=str(meta.get("url") or ""),
                        sha256=str(meta.get("sha256") or ""),
                        fetched_at=str(meta.get("fetched_at") or ""),
                    )
                )
                derived_count += 1
            periods.setdefault(metric_id, {})[quarter] = {
                "quarter": quarter,
                "reporting_date": reporting_date,
                "published_rows": 0,
                "derived_rows": derived_count,
                "compared": 0,
                "matched": 0,
                "match_rate": None,
                "max_abs_diff": None,
                "tolerance": float(definition["tolerance"]),
                "note": (
                    f"Raw {metric_id} is not published in the 2026/27 NOF tables; these derived "
                    f"rows supply the scoring input for {'OF2048' if metric_id == 'OF0048' else 'OF2088'}."
                ),
            }
    return rows, periods, gaps


def derive_batch(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    del tidy_dir, cache_dir
    raw_dir = Path(out_dir) / RAW_SUBDIR
    rows, comparisons, metric_periods, gaps = _derive_of2046(out_dir, definitions, published_rows, raw_dir)
    raw_rows, raw_periods, raw_gaps = _derive_hcai_raw_inputs(out_dir, definitions, raw_dir)
    rows.extend(raw_rows)
    gaps.extend(raw_gaps)
    for mid, stats in raw_periods.items():
        metric_periods.setdefault(mid, {}).update(stats)
    return rows, comparisons, metric_periods, gaps
