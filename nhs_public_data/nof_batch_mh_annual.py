"""Annual MH measures derived from original MHSDS publications (batch mh-annual).

Owned inputs live under ``data/raw/nof-inputs/batch-mh-annual`` with
``.source.json`` sidecars recording the original publisher URL, fetch time and
SHA-256.

Metrics:
- OF0041: annual percentage change in CYP (under 18) supported through
  NHS-funded mental health with at least one contact (MHS95 rolling 12 months,
  current period compared with the same rolling period one year earlier).
- OF0063: percentage of people discharged from adult acute beds aged 18 to 64
  with a length of stay of 60+ days (MHS100 / MHS140 * 100), quarterly.

The current-period values come from the Performance monthly publication files
that were available when the published NOF quarters were produced. Prior-year
rolling 12-month values come from the End of Year Final MHSDS time series.
Public MHSDS provider-level counts are rounded to the nearest 5; differences
from published 2dp NOF values are kept as findings and are not tuned.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path

BATCH_RAW_SUBDIR = Path("raw") / "nof-inputs" / "batch-mh-annual"

TIME_SERIES_FILE = "MHSDS_Time_Series_data_April_2016_Mar_Final_2026.zip"
CURRENT_FILES = {
    "2025-26 Q1": "MHSDS_Data_JunPerf_2025.zip",
    "2025-26 Q2": "MHSDS_Data_SepPerf_2025.zip",
    "2025-26 Q3": "MHSDS_Data_DecPerf_2025.zip",
    "2025-26 Q4": "MHSDS_Data_MarPerf_2026_v2.zip",
}
QUARTER_ENDS = {
    "2025-26 Q1": ("30/06/2025", "30/06/2024"),
    "2025-26 Q2": ("30/09/2025", "30/09/2024"),
    "2025-26 Q3": ("31/12/2025", "31/12/2024"),
    "2025-26 Q4": ("31/03/2026", "31/03/2025"),
}
QUARTER_REPORTING_DATES = {
    "2025-26 Q1": "Jun 24 - Jun 25 vs Jun 23 - Jun 24",
    "2025-26 Q2": "Oct 24 - Sep 25 vs Oct 23 - Sep 24",
    "2025-26 Q3": "Jan 25 - Dec 25 vs Jan 24 - Dec 24",
    "2025-26 Q4": "Apr 25 - Mar 26 vs Apr 24 - Mar 25",
}
QUARTER_ENDS_63 = {
    "2025-26 Q1": "30/06/2025",
    "2025-26 Q2": "30/09/2025",
    "2025-26 Q3": "31/12/2025",
    "2025-26 Q4": "31/03/2026",
}
QUARTER_REPORTING_DATES_63 = {
    "2025-26 Q1": "Q1 2025/26",
    "2025-26 Q2": "Q2 2025/26",
    "2025-26 Q3": "Q3 2025/26",
    "2025-26 Q4": "Q4 2025/26",
}

SOURCE_FILES = {
    TIME_SERIES_FILE: {
        "url": "https://files.digital.nhs.uk/1F/62D27D/MHSDS%20Time_Series_data_April_2016_Mar_Final_2026.zip",
        "sha256": "fc2067ebe1af10f499798662d52c24b86a3d23990ec1e4c4ac1c399c8296c0e4",
        "source_page": "https://digital.nhs.uk/data-and-information/publications/statistical/mental-health-services-monthly-statistics/performance-september-2025",
        "fetched_at": "2026-12-19T21:30:00Z",
    },
    "MHSDS_Data_JunPerf_2025.zip": {
        "url": "https://files.digital.nhs.uk/ED/16C14C/MHSDS%20Data_JunPerf_2025.zip",
        "sha256": "74a485e62406e0883b30f6453b19753b78ffd8843a84328bc1be5af72968bf94",
        "source_page": "https://digital.nhs.uk/data-and-information/publications/statistical/mental-health-services-monthly-statistics/performance-june-2025",
        "fetched_at": "2026-12-19T21:40:00Z",
    },
    "MHSDS_Data_SepPerf_2025.zip": {
        "url": "https://files.digital.nhs.uk/37/F09D35/MHSDS%20Data_SepPerf_2025.zip",
        "sha256": "5f4bfc20fc2fd3243d206808ebefeff017363e91b09831abd190aa1139b34dab",
        "source_page": "https://digital.nhs.uk/data-and-information/publications/statistical/mental-health-services-monthly-statistics/performance-september-2025",
        "fetched_at": "2026-12-19T21:40:00Z",
    },
    "MHSDS_Data_DecPerf_2025.zip": {
        "url": "https://files.digital.nhs.uk/76/581285/MHSDS%20Data_DecPerf_2025.zip",
        "sha256": "a09a7187b5c7112ee4507ea73ea65b0d9495a9a3908e7bdd36f6c1ef19dd0da1",
        "source_page": "https://digital.nhs.uk/data-and-information/publications/statistical/mental-health-services-monthly-statistics/performance-december-2025",
        "fetched_at": "2026-12-19T21:40:00Z",
    },
    "MHSDS_Data_MarPerf_2026_v2.zip": {
        "url": "https://files.digital.nhs.uk/6B/9434E9/MHSDS%20Data_MarPerf_2026_v2.zip",
        "sha256": "a75ef083147a747d0d18902ca8c153c1c34211b14c52e6ab0a42331363fbab78",
        "source_page": "https://digital.nhs.uk/data-and-information/publications/statistical/mental-health-services-monthly-statistics/performance-march-2026",
        "fetched_at": "2026-12-19T21:40:00Z",
    },
}

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF0041": {
        "formula": (
            "(MHS95 CYP under 18 with at least one contact, rolling 12 months ending "
            "in the reporting month - same MHS95 rolling 12 months one year earlier) / "
            "same MHS95 rolling 12 months one year earlier * 100"
        ),
        "numerator": (
            "MHS95 rolling 12-month count of CYP aged under 18 supported through "
            "NHS-funded mental health with at least one contact (current period)"
        ),
        "denominator": (
            "MHS95 same rolling 12-month count for the preceding year"
        ),
        "unit": "percentage points",
        "source_dataset": "nof-inputs/batch-mh-annual/mhsds-mhs95",
        "source_dataset_name": "NHS England Mental Health Services Monthly Statistics (MHSDS) MHS95 provider rows",
        "tolerance": 0.01,
        "tolerance_note": (
            "Published NOF values are rounded to 2 decimal places; match tolerance 0.01 "
            "percentage points. MHSDS provider counts are rounded to the nearest 5 in the "
            "public files and small cells are suppressed; differences are kept as findings."
        ),
        "period_mapping": (
            "Q1 2025/26 -> MHS95 12 months ending 30 Jun 2025 (JunPerf 2025) vs 30 Jun 2024 "
            "(End of Year Final time series); Q2 -> ending 30 Sep 2025 vs 30 Sep 2024; "
            "Q3 -> ending 31 Dec 2025 vs 31 Dec 2024; Q4 -> ending 31 Mar 2026 vs 31 Mar 2025"
        ),
    },
    "OF0063": {
        "formula": (
            "Published MHS100b proportion of people discharged from adult acute beds aged "
            "18-64 with a length of stay of 60+ days in the quarter. MHS100b is the "
            "publisher's proportion calculated from unrounded MHS100 (60+ day discharges) "
            "and MHS140 (all adult acute discharges) counts: MHS100 / MHS140 * 100."
        ),
        "numerator": "MHS100b / MHS100: adult acute discharges aged 18-64 with LOS 60+ days",
        "denominator": "MHS140: all adult acute discharges aged 18-64",
        "unit": "percent",
        "source_dataset": "nof-inputs/batch-mh-annual/mhsds-mhs100b",
        "source_dataset_name": "NHS England Mental Health Services Monthly Statistics (MHSDS) MHS100b provider rows",
        "tolerance": 0.5,
        "tolerance_note": (
            "The published MHS100b proportion is supplied as a whole percent, so the "
            "display tolerance is 0.5 percentage points. MHS100 and MHS140 counts are "
            "separately rounded to the nearest 5 in the public files; their ratio is kept "
            "as a cross-check only. Differences above 0.5 are not forced to match."
        ),
        "period_mapping": (
            "Q1 2025/26 -> JunPerf 2025 quarter ending 30 Jun 2025; Q2 -> SepPerf 2025 "
            "ending 30 Sep 2025; Q3 -> DecPerf 2025 ending 31 Dec 2025; Q4 -> MarPerf 2026 "
            "v2 ending 31 Mar 2026"
        ),
    },
}


def _norm_end(value: object) -> str:
    """Normalise a reporting-period end date to DD/MM/YYYY."""
    text = str(value or "").strip()
    match = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", text)
    if not match:
        return text
    day, month, year = (int(part) for part in match.groups())
    if day > 31 or month > 12:
        day, month = month, day
    return f"{day:02d}/{month:02d}/{year:04d}"


def _csv_member(archive: zipfile.ZipFile) -> str:
    names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if not names:
        raise FileNotFoundError("No CSV member in MHSDS ZIP")
    return names[0]


def _parse_measure_rows(
    handle: io.TextIOBase,
    measures: set[str],
    end_date: str | None = None,
) -> dict[str, dict[str, float]]:
    """Return {measure_id: {provider_code: value}} for Provider breakdown rows."""
    out: dict[str, dict[str, float]] = {measure: {} for measure in measures}
    reader = csv.DictReader(handle)
    for row in reader:
        measure = str(row.get("MEASURE_ID") or "").strip()
        if measure not in measures:
            continue
        if str(row.get("BREAKDOWN") or "").strip() != "Provider":
            continue
        if end_date is not None and _norm_end(row.get("REPORTING_PERIOD_END")) != _norm_end(end_date):
            continue
        code = str(row.get("PRIMARY_LEVEL") or "").strip()
        text = str(row.get("MEASURE_VALUE") or "").strip()
        if not code or text in ("", "*", "-", "N/A"):
            continue
        try:
            value = float(text)
        except ValueError:
            continue
        out[measure][code] = value
    return out


def _load_provider_measure(path: Path, measures: set[str], end_date: str | None = None) -> dict[str, dict[str, float]]:
    with zipfile.ZipFile(path) as archive:
        member = _csv_member(archive)
        with archive.open(member) as handle:
            return _parse_measure_rows(
                io.TextIOWrapper(handle, encoding="utf-8-sig", errors="replace"),
                measures,
                end_date=end_date,
            )


def _load_time_series_mhs95(path: Path, end_dates: set[str]) -> dict[str, dict[str, float]]:
    """Load MHS95 Provider rows for the requested end dates from time series ZIP."""
    wanted = {_norm_end(value) for value in end_dates}
    out: dict[str, dict[str, float]] = {value: {} for value in wanted}
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            if not member.lower().endswith(".csv"):
                continue
            with archive.open(member) as handle:
                reader = csv.DictReader(
                    io.TextIOWrapper(handle, encoding="utf-8-sig", errors="replace")
                )
                for row in reader:
                    if str(row.get("MEASURE_ID") or "").strip() != "MHS95":
                        continue
                    if str(row.get("BREAKDOWN") or "").strip() != "Provider":
                        continue
                    end = _norm_end(row.get("REPORTING_PERIOD_END"))
                    if end not in wanted:
                        continue
                    code = str(row.get("PRIMARY_LEVEL") or "").strip()
                    text = str(row.get("MEASURE_VALUE") or "").strip()
                    if not code or text in ("", "*", "-", "N/A"):
                        continue
                    try:
                        out[end][code] = float(text)
                    except ValueError:
                        continue
    return out


def _annual_percent_change(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return (current - previous) / previous * 100.0


def _proportion_percent(numerator: float, denominator: float) -> float | None:
    if denominator <= 0:
        return None
    return numerator / denominator * 100.0


def _file_metadata(raw_dir: Path, filename: str) -> dict[str, object]:
    defaults = dict(SOURCE_FILES.get(filename, {}))
    sidecar = raw_dir / (filename + ".source.json")
    if sidecar.exists():
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
            for key in ("url", "sha256", "fetched_at", "source_page"):
                if payload.get(key):
                    defaults[key] = payload[key]
        except (OSError, ValueError):
            pass
    defaults.setdefault("filename", filename)
    return defaults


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
    """Derive OF0041 and OF0063 from original MHSDS files."""
    from .nof_derivation import _comparison_row, _nof_derived_row

    raw_dir = Path(out_dir) / BATCH_RAW_SUBDIR
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []

    groups: dict[str, dict[str, list[dict[str, object]]]] = {}
    for metric_id in ("OF0041", "OF0063"):
        by_period: dict[str, list[dict[str, object]]] = {}
        for row in published_rows:
            if str(row.get("metric") or "") == metric_id:
                by_period.setdefault(str(row.get("period") or ""), []).append(row)
        groups[metric_id] = by_period

    if not any(groups.values()):
        return derived_rows, comparisons, metric_periods, gaps

    # Load all current-period files once.
    current_data: dict[str, dict[str, dict[str, float]]] = {}
    for quarter, filename in CURRENT_FILES.items():
        path = raw_dir / filename
        if not path.exists():
            continue
        if quarter in groups["OF0041"]:
            current_data[f"OF0041:{quarter}:MHS95"] = _load_provider_measure(
                path, {"MHS95"}, end_date=QUARTER_ENDS[quarter][0]
            )
        if quarter in groups["OF0063"]:
            current_data[f"OF0063:{quarter}"] = _load_provider_measure(
                path, {"MHS100", "MHS100b", "MHS140"}, end_date=QUARTER_ENDS_63[quarter]
            )

    prior_end_dates = {QUARTER_ENDS[quarter][1] for quarter in groups["OF0041"] if quarter in QUARTER_ENDS}
    prior_data: dict[str, dict[str, float]] = {}
    time_series_path = raw_dir / TIME_SERIES_FILE
    if TIME_SERIES_FILE in SOURCE_FILES and time_series_path.exists() and prior_end_dates:
        prior_data = _load_time_series_mhs95(time_series_path, prior_end_dates)

    meta = {
        TIME_SERIES_FILE: _file_metadata(raw_dir, TIME_SERIES_FILE),
        **{filename: _file_metadata(raw_dir, filename) for filename in CURRENT_FILES.values()},
    }

    for metric_id in ("OF0041", "OF0063"):
        base_definition = BATCH_DEFINITIONS[metric_id]
        for quarter_label, pub_group in sorted(groups[metric_id].items()):
            reporting_date = (
                QUARTER_REPORTING_DATES.get(quarter_label, "")
                if metric_id == "OF0041"
                else QUARTER_REPORTING_DATES_63.get(quarter_label, "")
            )
            description = str(
                definitions.get(metric_id, {}).get("Description")
                or (pub_group[0].get("dims") or {}).get("Metric_description")
                or ""
            )
            definition = {**base_definition, "Description": description}
            stats: dict[str, object] = {
                "quarter": quarter_label,
                "reporting_date": reporting_date,
                "published_rows": len(pub_group),
                "derived_rows": 0,
                "compared": 0,
                "matched": 0,
                "match_rate": None,
                "max_abs_diff": None,
                "tolerance": definition["tolerance"],
            }
            values: dict[str, dict[str, object]] = {}
            if metric_id == "OF0041":
                filename = CURRENT_FILES.get(quarter_label)
                ends = QUARTER_ENDS.get(quarter_label)
                current = current_data.get(f"OF0041:{quarter_label}:MHS95", {}).get("MHS95", {})
                prior = prior_data.get(_norm_end(ends[1]) if ends else "", {}) if ends else {}
                stats["current_file"] = filename or ""
                stats["current_end"] = ends[0] if ends else ""
                stats["prior_end"] = ends[1] if ends else ""
                stats["current_provider_count"] = len(current)
                stats["prior_provider_count"] = len(prior)
                stats["input_measures"] = ["MHS95"]
                for code, current_value in current.items():
                    previous_value = prior.get(code)
                    if previous_value is None:
                        continue
                    value = _annual_percent_change(current_value, previous_value)
                    if value is None:
                        continue
                    files = [filename, TIME_SERIES_FILE] if filename else [TIME_SERIES_FILE]
                    values[code] = {
                        "value": value,
                        "current_value": current_value,
                        "previous_value": previous_value,
                        "files": files,
                    }
                if not current or not prior:
                    gap_reason = (
                        f"Missing MHSDS MHS95 input rows for {quarter_label} "
                        f"(current end {ends[0] if ends else 'unknown'}, prior end {ends[1] if ends else 'unknown'})."
                    )
                    stats["gap"] = gap_reason
                    gaps.append({"metric_id": metric_id, **stats})
                    metric_periods.setdefault(metric_id, {})[quarter_label] = stats
                    continue
            else:
                filename = CURRENT_FILES.get(quarter_label)
                end_date = QUARTER_ENDS_63.get(quarter_label)
                loaded = current_data.get(f"OF0063:{quarter_label}", {})
                numerator = loaded.get("MHS100", {})
                denominator = loaded.get("MHS140", {})
                proportion = loaded.get("MHS100b", {})
                stats["current_file"] = filename or ""
                stats["current_end"] = end_date or ""
                stats["input_measures"] = ["MHS100b", "MHS100", "MHS140"]
                stats["proportion_provider_count"] = len(proportion)
                stats["numerator_provider_count"] = len(numerator)
                stats["denominator_provider_count"] = len(denominator)
                for code, prop_value in proportion.items():
                    values[code] = {
                        "value": prop_value,
                        "proportion": prop_value,
                        "numerator": numerator.get(code),
                        "denominator": denominator.get(code),
                        "files": [filename] if filename else [],
                    }
                if not proportion:
                    gap_reason = (
                        f"Missing MHSDS MHS100b input rows for {quarter_label} "
                        f"(end {end_date or 'unknown'})."
                    )
                    stats["gap"] = gap_reason
                    gaps.append({"metric_id": metric_id, **stats})
                    metric_periods.setdefault(metric_id, {})[quarter_label] = stats
                    continue

            diffs: list[float] = []
            missing: list[str] = []
            for pub in pub_group:
                code = str(pub.get("org_code") or "")
                pub_value = pub.get("value")
                item = values.get(code)
                if item is None or pub_value is None:
                    missing.append(code)
                    continue
                value = float(item["value"])
                org_name = str(pub.get("org_name") or "")
                files = list(item.get("files") or [])
                source_metas = [meta.get(str(f), {}) for f in files]
                dims: dict[str, object] = {
                    "nof_reporting_date": reporting_date,
                    "input_measures": stats.get("input_measures", []),
                    "input_basis": "MHSDS published provider rows (Performance monthly files; prior year from End of Year Final time series)",
                    "mhsds_provider_counts_rounded_to_5": True,
                    "source_files": files,
                    "source_urls": [str(m.get("url") or "") for m in source_metas if m.get("url")],
                    "source_file_sha256s": [str(m.get("sha256") or "") for m in source_metas if m.get("sha256")],
                    "source_file_metadata": [
                        {
                            "filename": f,
                            "url": m.get("url", ""),
                            "sha256": m.get("sha256", ""),
                            "fetched_at": m.get("fetched_at", ""),
                            "source_page": m.get("source_page", ""),
                        }
                        for f, m in zip(files, source_metas)
                    ],
                }
                if metric_id == "OF0041":
                    dims["current_mhs95_value"] = item["current_value"]
                    dims["prior_year_mhs95_value"] = item["previous_value"]
                    dims["current_period_end"] = stats.get("current_end", "")
                    dims["prior_period_end"] = stats.get("prior_end", "")
                else:
                    dims["mhs100b_value"] = item["proportion"]
                    dims["mhs100_value"] = item.get("numerator")
                    dims["mhs140_value"] = item.get("denominator")
                    dims["current_period_end"] = stats.get("current_end", "")
                primary_meta = source_metas[0] if source_metas else {}
                derived_rows.append(
                    _nof_derived_row(
                        metric_id=metric_id,
                        definition=definition,
                        quarter={"period": quarter_label, "reporting_date": reporting_date},
                        org_code=code,
                        org_name=org_name,
                        value=value,
                        dimensions=dims,
                        source_url=str(primary_meta.get("url") or ""),
                        sha256=str(primary_meta.get("sha256") or ""),
                        fetched_at=str(primary_meta.get("fetched_at") or ""),
                    )
                )
                comparison = _comparison_row(
                    metric_id=metric_id,
                    description=description,
                    quarter_label=quarter_label,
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
            if missing:
                stats["missing_input_trusts"] = len(missing)
                stats["missing_input_codes"] = sorted(missing)
            metric_periods.setdefault(metric_id, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps
