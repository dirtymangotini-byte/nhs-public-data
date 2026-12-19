"""Derive mental health NOF measures from the original MHSDS publications.

The inputs are the monthly Mental Health Services Monthly Statistics (MHSDS)
main data files, the monthly referral-spell (4WW) files and the April 2026 to
June 2026 / 2025-26 time-series files published by NHS England Digital.  Raw
files live under ``data/raw/nof-inputs/batch-mh`` with URL/SHA-256 sidecars.

Public MHSDS provider-level counts are rounded to the nearest 5 in the
published CSV files, while published NOF values can use unrounded source
counts.  Differences are kept as findings and are not tuned.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

BATCH_RAW_SUBDIR = Path("raw") / "nof-inputs" / "batch-mh"

TS_FILE = "MHSDS_Time_Series_data_Apr_2016_Jun_2026_Perf.zip"
MAIN_FILES = {
    "2026-06": "MHSDS_Data_JunPerf_2026.zip",
    "2026-07": "MHSDS_Data_JulPerf_2026.zip",
    "2026-08": "MHSDS_Data_AugPerf_2026.zip",
    "2026-09": "MHSDS_Data_SepPerf_2026.zip",
}
WW_FILES = {
    "2026-06": "MHSDS_Data_4WW_JunPerf_2026.zip",
    "2026-09": "MHSDS_Data_4WW_SepPerf_2026.zip",
}

SOURCE_URLS = {
    TS_FILE: "https://files.digital.nhs.uk/B5/7FC70F/MHSDS%20Time_Series_data_Apr_2016_Jun_2026_Perf.zip",
    "MHSDS_Data_JunPerf_2026.zip": "https://files.digital.nhs.uk/33/4A920C/MHSDS%20Data_JunPerf_2026.zip",
    "MHSDS_Data_JulPerf_2026.zip": "https://files.digital.nhs.uk/75/93C68D/MHSDS%20Data_JulPerf_2026.zip",
    "MHSDS_Data_AugPerf_2026.zip": "https://files.digital.nhs.uk/23/69941D/MHSDS%20Data_AugPerf_2026.zip",
    "MHSDS_Data_SepPerf_2026.zip": "https://files.digital.nhs.uk/6B/328D2A/MHSDS%20Data_SepPerf_2026.zip",
    "MHSDS_Data_4WW_JunPerf_2026.zip": "https://files.digital.nhs.uk/E4/047097/MHSDS%20Data_4WW_JunPerf_2026.zip",
    "MHSDS_Data_4WW_SepPerf_2026.zip": "https://files.digital.nhs.uk/87/1DAA20/MHSDS%20Data_4WW_SepPerf_2026.zip",
}

MAIN_MEASURES = {
    "CCR120": "Provider",
    "CCR73": "Provider",
    "MHS112": "Provider",
    "MHS110": "Provider",
    "MHS161": "Provider",
    "MHS160": "Provider",
    "MHS164": "Provider",
    "MHS163": "Provider",
    "MHS156e": "Provider",
    "MHS156h": "Provider",
    "MHS79": "Provider of Responsibility",
    "MHS78": "Provider of Responsibility",
}
SERIES_MEASURES = {
    "CCR120": "Provider",
    "CCR73": "Provider",
    "MHS112": "Provider",
    "MHS110": "Provider",
    "MHS79": "Provider of Responsibility",
    "MHS78": "Provider of Responsibility",
}
WW_MEASURES = {"MRS09", "MRS09a"}

MHSDS_ROUNDING_NOTE = (
    "Public MHSDS provider-level counts are rounded to the nearest 5 in the "
    "published CSV files; published NOF values may use unrounded source counts, "
    "so small differences are kept as findings, not tuned."
)

BASE_FIELDS = {
    "unit": "%",
    "source_dataset": "nof-inputs/mental-health-services-monthly-statistics",
    "source_dataset_name": "NHS England Mental Health Services Monthly Statistics (MHSDS) monthly publication files",
    "tolerance": 0.01,
    "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
}

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF0016": {
        **BASE_FIELDS,
        "formula": (
            "Sum of CCR120 (new urgent referrals to Crisis Care teams with first face-to-face "
            "contact within 24 hours of referral) over the three months in the quarter / "
            "sum of CCR73 (new urgent referrals to Crisis Care teams with first face-to-face "
            "contact) over the same three months * 100"
        ),
        "numerator": "Quarterly sum of CCR120, provider level, MHSDS monthly files",
        "denominator": "Quarterly sum of CCR73, provider level, MHSDS monthly files",
        "period_mapping": (
            "Q1 2025/26 -> Apr-Jun 2025; Q2 2025/26 -> Jul-Sep 2025; Q3 2025/26 -> Oct-Dec 2025; "
            "Q4 2025/26 -> Jan-Mar 2026 (MHSDS 2025/26 monthly time-series file); "
            "Q1 2026/27 -> Apr-Jun 2026; Q2 2026/27 -> Jul-Sep 2026"
        ),
    },
    "OF0029": {
        **BASE_FIELDS,
        "formula": (
            "Sum over the quarter of MHS112 (closed CYP referrals aged 0-17 with at least 2 contacts "
            "and any perspective paired score) / sum over the quarter of MHS110 (closed CYP referrals "
            "aged 0-17 with at least 2 contacts) * 100"
        ),
        "numerator": "Quarterly sum of MHS112, provider level, MHSDS monthly files",
        "denominator": "Quarterly sum of MHS110, provider level, MHSDS monthly files",
        "period_mapping": "2026-27 Q1 -> Apr-Jun 2026; 2026-27 Q2 -> Jul-Sep 2026",
    },
    "OF0030": {
        **BASE_FIELDS,
        "formula": (
            "MHS161 (closed adult community mental health referrals aged 18+ with at least 2 contacts "
            "and any perspective paired score) / MHS160 (closed adult community mental health referrals "
            "aged 18+ with at least 2 contacts) * 100, latest month of the quarter"
        ),
        "numerator": "MHS161, provider level, latest month of the quarter",
        "denominator": "MHS160, provider level, latest month of the quarter",
        "period_mapping": "2026-27 Q1 -> June 2026; 2026-27 Q2 -> September 2026",
    },
    "OF0036": {
        **BASE_FIELDS,
        "formula": (
            "MRS09a / MRS09 * 100 for CYP referral-spell pathway D (all 'other' referrals not "
            "identified as autism, neurodevelopmental or gender identity), provider level, latest month"
        ),
        "numerator": "MRS09a: CYP referral-spells waiting more than 104 weeks for full clock stop, still open at end RP, pathway D",
        "denominator": "MRS09: CYP referral-spells waiting for full clock stop, still open at end RP, pathway D",
        "period_mapping": "2026-27 Q1 -> June 2026; 2026-27 Q2 -> September 2026",
    },
    "OF0043": {
        **BASE_FIELDS,
        "formula": (
            "MHS164 (hospital spells readmitted within 14 days, adult acute/older adult acute/PICU) / "
            "MHS163 (hospital spells discharged from those beds eligible for readmission) * 100, latest month"
        ),
        "numerator": "MHS164, provider level, latest month of the quarter",
        "denominator": "MHS163, provider level, latest month of the quarter",
        "period_mapping": "2026-27 Q1 -> June 2026; 2026-27 Q2 -> September 2026",
    },
    "OF0093": {
        **BASE_FIELDS,
        "unit": "days",
        "tolerance_note": "Published NOF mean length of stay values are rounded to whole days; match tolerance is 0.01 days.",
        "formula": "MHS156e: mean length of stay in days for discharges from adult acute and PICU beds, latest month",
        "numerator": "MHS156e: mean length of stay for discharges in the RP from adult acute and PICU beds (aged 18+)",
        "denominator": "Published MHS156e mean already divides total bed days by discharges",
        "period_mapping": "2026-27 Q1 -> June 2026; 2026-27 Q2 -> September 2026",
    },
    "OF0095": {
        **BASE_FIELDS,
        "unit": "days",
        "tolerance_note": "Published NOF mean length of stay values are rounded to whole days; match tolerance is 0.01 days.",
        "formula": "MHS156h: mean length of stay in days for discharges from older adult acute beds, latest month",
        "numerator": "MHS156h: mean length of stay for discharges in the RP from older adult acute beds (aged 18+)",
        "denominator": "Published MHS156h mean already divides total bed days by discharges",
        "period_mapping": "2026-27 Q1 -> June 2026; 2026-27 Q2 -> September 2026",
    },
    "OF0113": {
        **BASE_FIELDS,
        "formula": (
            "Sum over the quarter of MHS79 (discharges from adult acute and rehabilitation beds followed "
            "up within 72 hours, provider of responsibility) / sum of MHS78 (eligible discharges) * 100"
        ),
        "numerator": "Quarterly sum of MHS79, Provider of Responsibility, MHSDS monthly files",
        "denominator": "Quarterly sum of MHS78, Provider of Responsibility, MHSDS monthly files",
        "period_mapping": "2026-27 Q1 -> Apr-Jun 2026; 2026-27 Q2 -> Jul-Sep 2026",
    },
}

QUARTER_MONTHS: dict[str, tuple[str, ...]] = {
    "2025-26 Q1": ("2025-04", "2025-05", "2025-06"),
    "2025-26 Q2": ("2025-07", "2025-08", "2025-09"),
    "2025-26 Q3": ("2025-10", "2025-11", "2025-12"),
    "2025-26 Q4": ("2026-01", "2026-02", "2026-03"),
    "2026-27 Q1": ("2026-04", "2026-05", "2026-06"),
    "2026-27 Q2": ("2026-07", "2026-08", "2026-09"),
}
POINT_MONTHS = {
    "2026-27 Q1": "2026-06",
    "2026-27 Q2": "2026-09",
}


def _number(value: object) -> float | None:
    text = str(value or "").strip().replace(",", "")
    if not text or text == "*":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _month_from_source(value: str) -> str | None:
    text = str(value or "").strip()
    parts = text.split("/")
    if len(parts) == 3 and len(parts[2]) == 4:
        return f"{parts[2]}-{int(parts[1]):02d}"
    if len(text) >= 7 and text[4] == "-":
        return text[:7]
    return None


def _source_meta(raw_dir: Path, filename: str) -> dict[str, object]:
    path = raw_dir / filename
    sidecar = raw_dir / f"{filename}.source.json"
    meta: dict[str, object] = {}
    if sidecar.exists():
        try:
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    if not meta.get("url"):
        meta["url"] = SOURCE_URLS.get(filename, "")
    if not meta.get("fetched_at"):
        meta["fetched_at"] = ""
    if not meta.get("sha256") and path.exists():
        meta["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    meta["filename"] = filename
    return meta


def _iter_csv_members(path: Path, member_filter=None):
    with zipfile.ZipFile(path) as archive:
        members = [
            name for name in archive.namelist()
            if name.lower().endswith(".csv") and (member_filter is None or member_filter(name))
        ]
        for member in sorted(members):
            with archive.open(member) as handle:
                reader = csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8-sig", errors="replace"))
                for row in reader:
                    yield row


def _parse_main_zip(path: Path) -> dict[str, dict[str, float]]:
    """Return {measure_id: {provider_code: value}} for the needed main CSV rows."""
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for row in _iter_csv_members(path):
        measure = str(row.get("MEASURE_ID") or "").strip()
        breakdown = MAIN_MEASURES.get(measure)
        if not breakdown or str(row.get("BREAKDOWN") or "").strip() != breakdown:
            continue
        value = _number(row.get("MEASURE_VALUE"))
        code = str(row.get("PRIMARY_LEVEL") or "").strip()
        if value is None or not code:
            continue
        out[measure][code] = value
    return {measure: dict(values) for measure, values in out.items()}


def _parse_series_zip(path: Path) -> dict[str, dict[str, dict[str, float]]]:
    """Return {YYYY-MM: {measure_id: {provider_code: value}}} from the needed time-series CSVs."""
    out: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    for row in _iter_csv_members(
        path,
        lambda name: ("Apr2025_Mar_Perf_2026" in name) or ("Apr_Perf_2026_JunPerf_2026" in name),
    ):
        measure = str(row.get("MEASURE_ID") or "").strip()
        breakdown = SERIES_MEASURES.get(measure)
        if not breakdown or str(row.get("BREAKDOWN") or "").strip() != breakdown:
            continue
        value = _number(row.get("MEASURE_VALUE"))
        code = str(row.get("PRIMARY_LEVEL") or "").strip()
        month = _month_from_source(str(row.get("REPORTING_PERIOD_START") or ""))
        if value is None or not code or not month:
            continue
        out[month][measure][code] = value
    return {month: {m: dict(v) for m, v in measures.items()} for month, measures in out.items()}


def _parse_ww_zip(path: Path) -> dict[str, dict[str, float]]:
    """Return {measure_id: {provider_code: value}} for CYP pathway D rows."""
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for row in _iter_csv_members(path):
        measure = str(row.get("MEASURE_ID") or "").strip()
        if measure not in WW_MEASURES:
            continue
        if str(row.get("BREAKDOWN") or "").strip() != "Provider; Pathway":
            continue
        if str(row.get("SECONDARY_LEVEL") or "").strip() != "d":
            continue
        value = _number(row.get("MEASURE_VALUE"))
        code = str(row.get("PRIMARY_LEVEL") or "").strip()
        if value is None or not code:
            continue
        out[measure][code] = value
    return {measure: dict(values) for measure, values in out.items()}


def _raw_dir(out_dir: Path) -> Path:
    candidate = Path(out_dir) / BATCH_RAW_SUBDIR
    if candidate.exists():
        return candidate
    return Path("data") / BATCH_RAW_SUBDIR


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
    del tidy_dir, cache_dir  # raw files are held in nof-inputs; no network fetch here
    from .nof_derivation import _comparison_row, _nof_derived_row

    raw_dir = _raw_dir(out_dir)
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []

    wanted_ids = list(BATCH_DEFINITIONS)
    groups: dict[str, dict[tuple[str, str], list[dict[str, object]]]] = defaultdict(lambda: defaultdict(list))
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in BATCH_DEFINITIONS:
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[mid][(str(row.get("period") or ""), reporting_date)].append(row)

    required_files = [TS_FILE, *MAIN_FILES.values(), *WW_FILES.values()]
    missing_files = [name for name in required_files if not (raw_dir / name).exists()]
    if missing_files:
        for mid in wanted_ids:
            gaps.append(
                {
                    "metric_ids": [mid],
                    "reason": "MHSDS batch raw files missing: " + ", ".join(missing_files),
                }
            )
        return derived_rows, comparisons, metric_periods, gaps

    series = _parse_series_zip(raw_dir / TS_FILE)
    main_data = {month: _parse_main_zip(raw_dir / filename) for month, filename in MAIN_FILES.items()}
    ww_data = {month: _parse_ww_zip(raw_dir / filename) for month, filename in WW_FILES.items()}
    meta = {name: _source_meta(raw_dir, name) for name in required_files}

    def series_for_month(month: str, measure: str) -> dict[str, float]:
        if month in series:
            return series[month].get(measure, {})
        # 2025/26 and Apr-Jun 2026 are in the time-series archive; Jul-Sep 2026 in monthly files.
        if month in main_data:
            return main_data[month].get(measure, {})
        return {}

    month_file = {month: TS_FILE for month in series}
    for month, filename in MAIN_FILES.items():
        month_file[month] = filename

    def ratio_quarter(metric_id: str, num: str, den: str, months: tuple[str, ...]) -> dict[str, dict[str, object]]:
        out: dict[str, dict[str, object]] = {}
        codes: set[str] = set()
        for month in months:
            codes.update(series_for_month(month, num))
            codes.update(series_for_month(month, den))
        for code in sorted(codes):
            num_sum = 0.0
            den_sum = 0.0
            ok = True
            num_values: dict[str, float] = {}
            den_values: dict[str, float] = {}
            for month in months:
                nval = series_for_month(month, num).get(code)
                dval = series_for_month(month, den).get(code)
                if nval is None or dval is None:
                    ok = False
                    break
                num_sum += nval
                den_sum += dval
                num_values[month] = nval
                den_values[month] = dval
            if not ok or den_sum <= 0:
                continue
            out[code] = {
                "value": num_sum / den_sum * 100.0,
                "numerator": round(num_sum, 4),
                "denominator": round(den_sum, 4),
                "num_values": num_values,
                "den_values": den_values,
                "source_files": sorted({month_file[month] for month in months}),
            }
        return out

    def ratio_point(metric_id: str, num: str, den: str, month: str, source: str, pathway: bool = False) -> dict[str, dict[str, object]]:
        del metric_id
        source_data = ww_data if pathway else main_data
        out: dict[str, dict[str, object]] = {}
        if month not in source_data:
            return out
        num_values = source_data[month].get(num, {})
        den_values = source_data[month].get(den, {})
        for code in sorted(set(num_values) & set(den_values)):
            nval = num_values.get(code)
            dval = den_values.get(code)
            if nval is None or dval is None or dval <= 0:
                continue
            out[code] = {
                "value": nval / dval * 100.0,
                "numerator": round(nval, 4),
                "denominator": round(dval, 4),
                "num_values": {month: nval},
                "den_values": {month: dval},
                "source_files": [source],
            }
        return out

    def value_point(measure: str, month: str, source: str) -> dict[str, dict[str, object]]:
        out: dict[str, dict[str, object]] = {}
        values = main_data.get(month, {}).get(measure, {})
        for code, val in values.items():
            out[code] = {
                "value": val,
                "measure_value": val,
                "source_files": [source],
            }
        return out

    computed: dict[tuple[str, str], dict[str, dict[str, object]]] = {}
    for mid, published in groups.items():
        definition = {**BATCH_DEFINITIONS[mid], **{k: v for k, v in definitions.get(mid, {}).items() if k in ("Description",)}}
        for (quarter_label, reporting_date), pub_group in sorted(published.items()):
            description = str(definition.get("Description") or (pub_group[0].get("dims") or {}).get("Metric_description") or "")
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
                "input_measures": [],
                "input_months": [],
            }
            quarter_months = QUARTER_MONTHS.get(quarter_label)
            point_month = POINT_MONTHS.get(quarter_label)
            key = (mid, quarter_label)
            if key not in computed:
                if mid == "OF0016":
                    if not quarter_months:
                        computed[key] = {}
                    else:
                        computed[key] = ratio_quarter(mid, "CCR120", "CCR73", quarter_months)
                        stats["input_measures"] = ["CCR120", "CCR73"]
                        stats["input_months"] = list(quarter_months)
                elif mid == "OF0029":
                    if not quarter_months:
                        computed[key] = {}
                    else:
                        computed[key] = ratio_quarter(mid, "MHS112", "MHS110", quarter_months)
                        stats["input_measures"] = ["MHS112", "MHS110"]
                        stats["input_months"] = list(quarter_months)
                elif mid == "OF0030":
                    if point_month:
                        computed[key] = ratio_point(mid, "MHS161", "MHS160", point_month, MAIN_FILES.get(point_month, ""))
                        stats["input_measures"] = ["MHS161", "MHS160"]
                        stats["input_months"] = [point_month]
                    else:
                        computed[key] = {}
                elif mid == "OF0036":
                    if point_month:
                        computed[key] = ratio_point(
                            mid, "MRS09a", "MRS09", point_month, WW_FILES.get(point_month, ""), pathway=True
                        )
                        stats["input_measures"] = ["MRS09a", "MRS09"]
                        stats["input_months"] = [point_month]
                        stats["input_breakdown"] = "Provider; Pathway (secondary level d)"
                    else:
                        computed[key] = {}
                elif mid == "OF0043":
                    if point_month:
                        computed[key] = ratio_point(mid, "MHS164", "MHS163", point_month, MAIN_FILES.get(point_month, ""))
                        stats["input_measures"] = ["MHS164", "MHS163"]
                        stats["input_months"] = [point_month]
                    else:
                        computed[key] = {}
                elif mid == "OF0093":
                    if point_month:
                        computed[key] = value_point("MHS156e", point_month, MAIN_FILES.get(point_month, ""))
                        stats["input_measures"] = ["MHS156e"]
                        stats["input_months"] = [point_month]
                    else:
                        computed[key] = {}
                elif mid == "OF0095":
                    if point_month:
                        computed[key] = value_point("MHS156h", point_month, MAIN_FILES.get(point_month, ""))
                        stats["input_measures"] = ["MHS156h"]
                        stats["input_months"] = [point_month]
                    else:
                        computed[key] = {}
                elif mid == "OF0113":
                    if not quarter_months:
                        computed[key] = {}
                    else:
                        computed[key] = ratio_quarter(mid, "MHS79", "MHS78", quarter_months)
                        stats["input_measures"] = ["MHS79", "MHS78"]
                        stats["input_months"] = list(quarter_months)
                else:
                    computed[key] = {}
            values = computed[key]
            missing: list[str] = []
            diffs: list[float] = []
            round_dp = 2
            for pub in pub_group:
                code = str(pub.get("org_code") or "")
                pub_value = pub.get("value")
                item = values.get(code)
                if item is None or pub_value is None:
                    missing.append(code)
                    continue
                value = float(item["value"])
                org_name = str(pub.get("org_name") or "")
                dims = {
                    "nof_reporting_date": reporting_date,
                    "input_measures": stats.get("input_measures", []),
                    "input_months": stats.get("input_months", []),
                    "input_breakdown": stats.get("input_breakdown", MAIN_MEASURES.get(str((stats.get("input_measures") or [""])[0]), "")),
                    "input_basis": "MHSDS published provider rows",
                    "mhsds_provider_counts_rounded_to_5": True,
                    "mhsds_rounding_note": MHSDS_ROUNDING_NOTE,
                    "source_files": item.get("source_files", []),
                    "source_urls": [str(meta.get(f, {}).get("url") or "") for f in item.get("source_files", []) if meta.get(f, {}).get("url")],
                    "source_file_sha256s": [str(meta.get(f, {}).get("sha256") or "") for f in item.get("source_files", []) if meta.get(f, {}).get("sha256")],
                    "source_file_metadata": [
                        {
                            "filename": f,
                            "url": meta.get(f, {}).get("url", ""),
                            "sha256": meta.get(f, {}).get("sha256", ""),
                            "fetched_at": meta.get(f, {}).get("fetched_at", ""),
                        }
                        for f in item.get("source_files", [])
                    ],
                }
                if "numerator" in item:
                    dims["numerator_value"] = item["numerator"]
                    dims["denominator_value"] = item["denominator"]
                    dims["numerator_by_month"] = item.get("num_values", {})
                    dims["denominator_by_month"] = item.get("den_values", {})
                if "measure_value" in item:
                    dims["measure_value"] = item["measure_value"]
                primary_file = str((item.get("source_files") or [""])[0])
                primary_meta = meta.get(primary_file, {})
                derived_rows.append(
                    _nof_derived_row(
                        metric_id=mid,
                        definition={**definition, "Description": description},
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
                    metric_id=mid,
                    description=description,
                    quarter_label=quarter_label,
                    reporting_date=reporting_date,
                    org_code=code,
                    org_name=org_name,
                    published_value=float(pub_value),  # type: ignore[arg-type]
                    derived_value=value,
                    tolerance=float(definition["tolerance"]),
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
            if missing:
                stats["missing_input_trusts"] = len(missing)
                stats["missing_input_codes"] = sorted(missing)
            if not values:
                stats["gap"] = (
                    f"no MHSDS input rows for {mid} in {quarter_label} "
                    f"(reporting date {reporting_date or 'unknown'})"
                )
                gaps.append({"metric_id": mid, **stats})
            metric_periods.setdefault(mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps
