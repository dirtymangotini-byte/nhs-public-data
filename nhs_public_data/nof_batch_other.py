"""Independent NOF derivations for the 'other' source batch.

Metrics in this module are derived only from original public files stored in
``data/raw/nof-inputs/batch-other``.  Each input has a ``.source.json`` sidecar
with the publisher URL and SHA-256.  Values are compared with the published
NOF rows only after the derivation is complete; no value is fitted to NOF.

Built metrics: OF0020 (MRSA 12-month count), OF0048 (E. coli bacteraemia
threshold ratio), OF0088 (C. difficile threshold ratio), OF0101 (frontline
healthcare worker flu vaccination) and OF0116 (delayed induction rate).
OF0060 (in-house tobacco treatment) and OF0102 (NETS overall experience) are
kept unresolved with the checked publisher pages in ``UNRESOLVED_METRICS``.
"""

from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

from .http import sha256_file, utc_now
from .normalize import clean, iter_ods_tables, parse_number

RAW_SUBDIR = Path("raw") / "nof-inputs" / "batch-other"

HA_METRICS = {
    "Hospital-onset, healthcare-associated",
    "Community-onset, healthcare-associated",
    "Hospital-onset, healthcare associated",
    "Community-onset, healthcare associated",
}
HCAI_COLLECTION = {"MRSA": "MRSA", "E-coli": "E. coli", "CDI": "C. difficile"}

# reporting date -> quarter label, start month, end month, source file per organism
HCAI_WINDOWS = [
    ("2025-26 Q1", "Jul 24 - Jun 25", "2024-07", "2025-06"),
    ("2025-26 Q2", "Oct 24 - Sep 25", "2024-10", "2025-09"),
    ("2025-26 Q3", "Jan 25 - Dec 25", "2025-01", "2025-12"),
    ("2025-26 Q4", "Mar-26", "2025-04", "2026-03"),
    ("2026-27 Q1", "12 months to June 2026", "2025-07", "2026-06"),
    ("2026-27 Q2", "12 months to September 2026", "2025-10", "2026-09"),
]

HCAI_FILES = {
    "MRSA": {
        "2025-26 Q1": "MRSA-monthly-table-2025-june.ods",
        "2025-26 Q2": "MRSA-monthly-table-2025-september.ods",
        "2025-26 Q3": "MRSA-monthly-table-2025-december.ods",
        "2025-26 Q4": "MRSA-monthly-table-2026-march.ods",
        "2026-27 Q1": "MRSA-monthly-table-2026-june.ods",
        "2026-27 Q2": "MRSA-monthly-table-2026-september.ods",
    },
    "E-coli": {
        "2025-26 Q1": "E-coli-monthly-table-2025-june.ods",
        "2025-26 Q2": "E-coli-monthly-table-2025-september.ods",
        "2025-26 Q3": "E-coli-monthly-table-2025-december.ods",
        "2025-26 Q4": "E-coli-monthly-table-2026-march.ods",
    },
    "CDI": {
        "2025-26 Q1": "CDI-monthly-table-2025-june.ods",
        "2025-26 Q2": "CDI-monthly-table-2025-september.ods",
        "2025-26 Q3": "CDI-monthly-table-2025-december.ods",
        "2025-26 Q4": "CDI-monthly-table-2026-march.ods",
    },
}

FLU_FILES = {
    "Feb-26": "flu-fhcw-2025-09-to-2026-02-01.xlsx",
    "To 08/11/26": "flu-fhcw-2026-27-to-2026-11-08.xlsx",
}

INDUCTION_FILES = {
    "Q1 26/27": ("delayed-induction-q1-2026-27.csv", "01/04/2026", "30/06/2026"),
    "Q2 26/27": ("delayed-induction-q2-2026-27.csv", "01/07/2026", "30/09/2026"),
}

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF0020": {
        "formula": (
            "Sum of 'Hospital-onset, healthcare-associated' and 'Community-onset, "
            "healthcare-associated' MRSA bacteraemia cases for NHS acute trusts in "
            "the UKHSA monthly table over the 12 months ending with the NOF reporting month"
        ),
        "numerator": (
            "Count of HOHA + COHA MRSA bacteraemia cases by NHS acute trust over "
            "the 12 rolling months"
        ),
        "denominator": "Not applicable (count; NHS Standard Contract threshold is zero)",
        "unit": "count",
        "source_dataset": "nof-inputs/batch-other/ukhsa-hcai-mrsa-monthly",
        "source_dataset_name": "UKHSA HCAI monthly tables (MRSA) held in nof-inputs/batch-other",
        "tolerance": 0.000001,
        "tolerance_note": "Counts are compared exactly (tolerance 1e-6).",
        "period_mapping": (
            "Reporting dates Jul 24 - Jun 25, Oct 24 - Sep 25, Jan 25 - Dec 25, Mar-26 "
            "(Apr 2025-Mar 2026), 12 months to June 2026 and 12 months to September 2026 "
            "map to the 12 whole months ending in June 2025, September 2025, December 2025, "
            "March 2026, June 2026 and September 2026 in the matching UKHSA monthly ODS."
        ),
    },
    "OF0048": {
        "formula": (
            "HOHA + COHA E. coli bacteraemia cases over the 12 rolling months divided by the "
            "NHS Standard Contract 2025/26 trust threshold (lower of the published 2024/25 "
            "threshold and a 10% decrease on 2024 calendar-year cases, rounded down). "
            "If the threshold is 0, the actual case count is shown."
        ),
        "numerator": (
            "HOHA + COHA E. coli bacteraemia cases for the NHS acute trust over the "
            "NOF 12-month rolling window in the UKHSA monthly table"
        ),
        "denominator": (
            "NHS Standard Contract trust threshold: min(2024/25 published threshold, "
            "floor(0.90 * HOHA+COHA E. coli cases in calendar year 2024)); 0 -> show cases"
        ),
        "unit": "rate",
        "source_dataset": "nof-inputs/batch-other/ukhsa-hcai-ecoli-cdi-and-thresholds",
        "source_dataset_name": (
            "UKHSA HCAI monthly E. coli tables plus NHS England 2024/25 HCAI threshold table"
        ),
        "tolerance": 0.01,
        "tolerance_note": (
            "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01. "
            "Threshold ratios use the UKHSA 2024 monthly revisions and the 2024/25 published "
            "threshold table; small differences from threshold re-basing/data revision are "
            "kept as findings, not tuned."
        ),
        "period_mapping": (
            "Reporting dates Jul 24 - Jun 25, Oct 24 - Sep 25, Jan 25 - Dec 25 and Mar-26 "
            "(Apr 2025-Mar 2026) map to 12 whole months ending June 2025, September 2025, "
            "December 2025 and March 2026."
        ),
    },
    "OF0088": {
        "formula": (
            "HOHA + COHA C. difficile infection cases over the 12 rolling months divided by the "
            "NHS Standard Contract 2025/26 trust threshold (lower of the published 2024/25 "
            "threshold and a 10% decrease on 2024 calendar-year cases, rounded down). "
            "If the threshold is 0, the actual case count is shown."
        ),
        "numerator": (
            "HOHA + COHA C. difficile infection cases for the NHS acute trust over the "
            "NOF 12-month rolling window in the UKHSA monthly table"
        ),
        "denominator": (
            "NHS Standard Contract trust threshold: min(2024/25 published threshold, "
            "floor(0.90 * HOHA+COHA C. difficile cases in calendar year 2024)); 0 -> show cases"
        ),
        "unit": "rate",
        "source_dataset": "nof-inputs/batch-other/ukhsa-hcai-ecoli-cdi-and-thresholds",
        "source_dataset_name": (
            "UKHSA HCAI monthly C. difficile tables plus NHS England 2024/25 HCAI threshold table"
        ),
        "tolerance": 0.01,
        "tolerance_note": (
            "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01. "
            "Threshold ratios use the UKHSA 2024 monthly revisions and the 2024/25 published "
            "threshold table; small differences from threshold re-basing/data revision are "
            "kept as findings, not tuned."
        ),
        "period_mapping": (
            "Reporting dates Jul 24 - Jun 25, Oct 24 - Sep 25, Jan 25 - Dec 25 and Mar-26 "
            "(Apr 2025-Mar 2026) map to 12 whole months ending June 2025, September 2025, "
            "December 2025 and March 2026."
        ),
    },
    "OF0101": {
        "formula": (
            "Number of frontline healthcare workers who had a flu vaccination divided by the "
            "number of frontline healthcare workers, times 100, from the NHS England weekly "
            "frontline healthcare worker flu vaccination publication for the reporting date"
        ),
        "numerator": "Number of frontline healthcare workers who had a flu vaccination",
        "denominator": "Number of frontline healthcare workers",
        "unit": "%",
        "source_dataset": "nof-inputs/batch-other/nhs-england-flu-frontline-hcw",
        "source_dataset_name": "NHS England weekly flu vaccinations for frontline healthcare workers",
        "tolerance": 0.051,
        "tolerance_note": (
            "Source workbook reports uptake to one decimal place; published NOF values are "
            "shown to one decimal place. Tolerance 0.051 covers the one-decimal display rounding."
        ),
        "period_mapping": (
            "Reporting date Feb-26 -> NHS England 5 February 2026 publication (campaign "
            "1 September 2025 to 1 February 2026); To 08/11/26 -> NHS England 12 November "
            "2026 publication (campaign 1 September 2026 to 8 November 2026)."
        ),
    },
    "OF0116": {
        "formula": (
            "Quarterly trust-level rate of deliveries with a delayed induction of labour "
            "(wait >6 hours from admission for induction to commencement), as published in "
            "the NHS England 'Rate of delays to induction of labour' trust CSV"
        ),
        "numerator": "Number of women whose induction of labour is delayed more than 6 hours",
        "denominator": (
            "Number of deliveries (historic average from the Maternity Services Data Set); "
            "the published rate is per 1,000 deliveries"
        ),
        "unit": "per 1,000 deliveries",
        "source_dataset": "nof-inputs/batch-other/nhs-england-delayed-induction",
        "source_dataset_name": "NHS England Rate of delays to induction of labour quarterly CSV",
        "tolerance": 0.051,
        "tolerance_note": (
            "The trust CSV publishes the rate to one decimal place; NOF publishes to two "
            "decimals. Tolerance 0.051 covers the one-decimal rounding. Differences larger "
            "than rounding (three trusts in Q2) are kept as findings."
        ),
        "period_mapping": (
            "Reporting date Q1 26/27 -> 1 April 2026 to 30 June 2026; "
            "Q2 26/27 -> 1 July 2026 to 30 September 2026."
        ),
    },
}

UNRESOLVED_METRICS: dict[str, dict[str, object]] = {
    "OF0060": {
        "publisher_pages_checked": [
            "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
            "https://www.england.nhs.uk/statistics/statistical-work-areas/",
            "https://data.england.nhs.uk/nhs-oversight-framework/",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "No public trust-level data file was found for the in-house inpatient tobacco "
            "treatment service numerator (patients referred/seen who make a supported quit "
            "attempt) or denominator. The NOF pages publish the metric value only; the "
            "technical specification cites no public source. Smoking cessation publications "
            "cover a different service and were not substituted."
        ),
    },
    "OF0102": {
        "publisher_pages_checked": [
            "https://www.hee.nhs.uk/our-work/quality/national-education-training-survey-nets/nets-2025-reporting",
            "https://app.powerbi.com/view?r=eyJrIjoiMWZmYjNiYTQtNTQ2OS00YzlhLWIxYWEtOWVkYmY4ZTM3MTM2IiwidCI6IjM3YzM1NGIyLTg1YjAtNDdmNS1iMjIyLTA3YjQ4ZDc3NGVlMyJ9",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "NETS 2025 is published only as an interactive Power BI reporting tool plus a "
            "PPTX user guide. No static trust-level CSV/XLSX download or export URL was "
            "found on the reporting page; the Power BI report does not expose a direct "
            "publisher data file."
        ),
    },
}


def _meta(raw_dir: Path, filename: str) -> dict[str, object]:
    path = raw_dir / filename
    sidecar = raw_dir / (filename + ".source.json")
    payload: dict[str, object] = {}
    if sidecar.exists():
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
    payload["path"] = str(path)
    payload["sha256"] = sha256_file(path) if path.exists() else str(payload.get("sha256") or "")
    payload["url"] = str(payload.get("url") or "")
    payload["fetched_at"] = str(payload.get("fetched_at") or utc_now())
    return payload


def _month_range(start: str, end: str) -> list[str]:
    sy, sm = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out: list[str] = []
    while (sy, sm) <= (ey, em):
        out.append(f"{sy:04d}-{sm:02d}")
        sm += 1
        if sm > 12:
            sm = 1
            sy += 1
    return out


def _parse_hcai_ods(path: Path, prefix: str) -> tuple[dict[str, dict[str, float]], dict[str, str]]:
    """Return healthcare-associated counts by (trust code, month) and trust names."""
    collection = HCAI_COLLECTION[prefix]
    data: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    names: dict[str, str] = {}
    for sheet, rows_iter in iter_ods_tables(path):
        sheet_name = clean(sheet).lower()
        if sheet_name not in ("data", "table_2_raw_data"):
            continue
        header: list[str] | None = None
        index: dict[str, int] = {}
        for raw_row in rows_iter:
            row = [clean(cell) for cell in raw_row]
            if header is None:
                if "Collection" in row and "Metric" in row:
                    header = row
                    index = {name: idx for idx, name in enumerate(header)}
                continue

            def cell(name: str) -> str:
                pos = index.get(name)
                return row[pos] if pos is not None and pos < len(row) else ""

            if cell("Collection") != collection or cell("Organisation type") != "NHS acute trust":
                continue
            code = cell("Organisation code")
            if not code:
                continue
            year = parse_number(cell("Year"))
            month = parse_number(cell("Month"))
            if year is None or month is None:
                continue
            month_label = f"{int(year):04d}-{int(month):02d}"
            if cell("Metric") in HA_METRICS:
                figure = parse_number(cell("Figure"))
                if figure is not None:
                    data[code][month_label] += float(figure)
            if code not in names and cell("Organisation name"):
                names[code] = cell("Organisation name")
        break
    return {code: dict(months) for code, months in data.items()}, names


def _parse_threshold_counts(path: Path, prefix: str) -> dict[str, float]:
    """Sum HOHA + COHA cases in calendar year 2024 by trust from the 2024 annual ODS."""
    data, _ = _parse_hcai_ods(path, prefix)
    return {
        code: sum(months.get(f"2024-{month:02d}", 0.0) for month in range(1, 13))
        for code, months in data.items()
    }


def _threshold_2025_26(threshold_2024_25: int, cases_2024: float) -> int:
    """Official 2025/26 threshold: lower of 2024/25 threshold or 10% reduction on 2024."""
    return min(int(threshold_2024_25), math.floor(float(cases_2024) * 0.9))


def _load_thresholds(raw_dir: Path) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    path = raw_dir / "thresholds-2024-25.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            code = str(row.get("org_code") or "").strip()
            if not code:
                continue
            out[code] = {
                "CDI": int(float(row.get("cdi_threshold_2024_25") or 0)),
                "E-coli": int(float(row.get("ecoli_threshold_2024_25") or 0)),
            }
    return out


def _parse_flu_workbook(path: Path) -> dict[str, dict[str, object]]:
    """Read trust-level frontline healthcare worker flu uptake from an NHS England workbook."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    data: dict[str, dict[str, object]] = {}
    try:
        sheet = None
        for name in workbook.sheetnames:
            if "FHCW by Trust" in name or "FHCW" in name:
                sheet = workbook[name]
                break
        if sheet is None:
            raise ValueError(f"no FHCW by Trust sheet in {path.name}")
        header: list[str] | None = None
        index: dict[str, int] = {}
        for values in sheet.iter_rows(values_only=True):
            row = list(values)
            if header is None:
                if any(isinstance(cell, str) and cell.strip().startswith("Organisation code") for cell in row):
                    header = [str(cell).strip() if cell is not None else "" for cell in row]
                    index = {name: idx for idx, name in enumerate(header) if name}
                continue

            def cell_start(prefix: str, *, exclude: str = "") -> object:
                for name, pos in index.items():
                    if name.startswith(prefix) and (not exclude or exclude not in name):
                        return row[pos] if pos < len(row) else None
                return None

            code = cell_start("Organisation code")
            if not code:
                continue
            if str(cell_start("Organisation type") or "").strip() != "Trust":
                continue
            code_text = str(code).strip()
            pct = parse_number(cell_start("Percentage of frontline"))
            if pct is None:
                continue
            denominator = cell_start("Number of frontline healthcare workers", exclude="who")
            numerator = cell_start("Number of frontline healthcare workers who")
            data[code_text] = {
                "pct": float(pct) * 100.0,
                "numerator": parse_number(numerator),
                "denominator": parse_number(denominator),
                "name": str(cell_start("Organisation name") or "").strip(),
            }
    finally:
        workbook.close()
    return data


def _parse_induction_csv(path: Path, start: str, end: str) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("Org_Level") or "").strip() != "Provider":
                continue
            if str(row.get("Reporting_Period_Start") or "").strip() != start:
                continue
            if str(row.get("Reporting_Period_End") or "").strip() != end:
                continue
            code = str(row.get("Org_Code") or "").strip()
            rate = parse_number(row.get("Rate"))
            if code and rate is not None:
                out[code] = {"value": float(rate), "name": str(row.get("Org_Name") or "").strip()}
    return out


def _emit_metric_period(
    *,
    metric_id: str,
    definition: dict[str, object],
    description: str,
    quarter_label: str,
    reporting_date: str,
    pub_group: list[dict[str, object]],
    computed: dict[str, dict[str, object]],
    names: dict[str, str],
    source_urls: list[str],
    source_shas: list[str],
    fetched_at: str,
    round_dp: int,
    dims_extra: dict[str, object],
    derived_rows: list[dict[str, object]],
    comparisons: list[dict[str, object]],
    metric_periods: dict[str, dict[str, object]],
    gaps: list[dict[str, object]],
) -> None:
    from . import nof_derivation as nd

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
        "source_urls": source_urls,
        "source_file_sha256s": source_shas,
    }
    diffs: list[float] = []
    missing = 0
    missing_codes: list[str] = []
    for pub in pub_group:
        code = str(pub.get("org_code") or "")
        payload = computed.get(code)
        pub_value = pub.get("value")
        if payload is None or pub_value is None:
            missing += 1
            if code:
                missing_codes.append(code)
            continue
        value = float(payload["value"])  # type: ignore[arg-type]
        org_name = str(pub.get("org_name") or names.get(code) or "")
        dims: dict[str, object] = {
            "nof_reporting_date": reporting_date,
            "source_urls": source_urls,
            "source_file_sha256s": source_shas,
        }
        dims.update(dims_extra)
        dims.update(payload.get("dims") or {})  # type: ignore[arg-type]
        derived_rows.append(
            nd._nof_derived_row(
                metric_id=metric_id,
                definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code,
                org_name=org_name,
                value=value,
                dimensions=dims,
                source_url=source_urls[0] if source_urls else "",
                sha256=source_shas[0] if source_shas else "",
                fetched_at=fetched_at,
            )
        )
        comparison = nd._comparison_row(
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
            round_dp=round_dp,
        )
        comparisons.append(comparison)
        diffs.append(float(comparison["abs_diff"]))
        stats["derived_rows"] = int(stats["derived_rows"]) + 1
        stats["compared"] = int(stats["compared"]) + 1
        if comparison["matched"]:
            stats["matched"] = int(stats["matched"]) + 1
    if stats["compared"]:
        stats["match_rate"] = int(stats["matched"]) / int(stats["compared"])
    if diffs:
        stats["max_abs_diff"] = max(diffs)
    if missing:
        stats["missing_input_trusts"] = missing
        stats["missing_input_codes"] = sorted(missing_codes)
    metric_periods.setdefault(metric_id, {})[quarter_label] = stats
    if not stats["derived_rows"]:
        gaps.append(
            {
                "metric_id": metric_id,
                "quarter": quarter_label,
                "reporting_date": reporting_date,
                "reason": "No trust rows could be derived from the held input file.",
            }
        )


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
    """Derive OF0020, OF0048, OF0088, OF0101 and OF0116 from batch-other inputs.

    Returns the same ``(rows, comparisons, metric_periods, gaps)`` tuple as the
    other derivation functions in ``nof_derivation``.
    """
    out_dir = Path(out_dir)
    raw_dir = out_dir / RAW_SUBDIR
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []

    pub_by_metric: dict[str, dict[tuple[str, str], list[dict[str, object]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in BATCH_DEFINITIONS:
            continue
        reporting_date = str((row.get("dims") or {}).get("Reporting_date") or "")
        pub_by_metric[mid][(str(row.get("period") or ""), reporting_date)].append(row)

    hcai_cache: dict[tuple[str, str], tuple[dict[str, dict[str, float]], dict[str, str]]] = {}

    def get_hcai(prefix: str, filename: str):
        key = (prefix, filename)
        if key not in hcai_cache:
            hcai_cache[key] = _parse_hcai_ods(raw_dir / filename, prefix)
        return hcai_cache[key]

    # OF0020: 12-month rolling MRSA count.
    if pub_by_metric.get("OF0020"):
        definition = BATCH_DEFINITIONS["OF0020"]
        window_by_date = {reporting_date: (quarter, start, end) for quarter, reporting_date, start, end in HCAI_WINDOWS}
        for (quarter_label, reporting_date), pub_group in sorted(pub_by_metric["OF0020"].items()):
            window = window_by_date.get(reporting_date)
            filename = HCAI_FILES["MRSA"].get(quarter_label)
            meta = _meta(raw_dir, filename) if filename else {}
            stats = {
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
            if not window or not filename or not Path(str(meta.get("path"))).exists():
                stats["gap"] = (
                    "No UKHSA MRSA monthly ODS is held for reporting date "
                    + (reporting_date or "unknown")
                )
                gaps.append({"metric_id": "OF0020", **stats})
                metric_periods.setdefault("OF0020", {})[quarter_label] = stats
                continue
            _, start, end = window
            months = _month_range(start, end)
            data, names = get_hcai("MRSA", filename)
            computed = {
                code: {
                    "value": sum(month_counts.get(month, 0.0) for month in months),
                    "dims": {
                        "input_months": months,
                        "input_window": f"{months[0]} to {months[-1]}",
                        "numerator": sum(month_counts.get(month, 0.0) for month in months),
                        "denominator": "Not applicable (count)",
                    },
                }
                for code, month_counts in data.items()
            }
            description = str(
                definitions.get("OF0020", {}).get("Description")
                or "Number of cases of MRSA in the last 12 months"
            )
            _emit_metric_period(
                metric_id="OF0020",
                definition={**definition, "Description": description},
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                pub_group=pub_group,
                computed=computed,
                names=names,
                source_urls=[str(meta.get("url") or "")],
                source_shas=[str(meta.get("sha256") or "")],
                fetched_at=str(meta.get("fetched_at") or ""),
                round_dp=0,
                dims_extra={},
                derived_rows=derived_rows,
                comparisons=comparisons,
                metric_periods=metric_periods,
                gaps=gaps,
            )

    # OF0048 and OF0088: 12-month rolling HOHA+COHA count / 2025/26 threshold.
    threshold_meta = _meta(raw_dir, "thresholds-2024-25.csv")
    thresholds_2024 = _load_thresholds(raw_dir)
    for metric_id, prefix, base_file in (
        ("OF0048", "E-coli", "Ecoli-monthly-table-2024-december.ods"),
        ("OF0088", "CDI", "CDI-monthly-table-2024-december.ods"),
    ):
        if not pub_by_metric.get(metric_id):
            continue
        definition = BATCH_DEFINITIONS[metric_id]
        base_meta = _meta(raw_dir, base_file)
        base_counts = _parse_threshold_counts(raw_dir / base_file, prefix) if Path(str(base_meta.get("path"))).exists() else {}
        thresholds: dict[str, int] = {}
        for code, cols in thresholds_2024.items():
            t24 = cols[prefix]
            cases_2024 = base_counts.get(code)
            if cases_2024 is None:
                continue
            thresholds[code] = _threshold_2025_26(t24, cases_2024)
        window_by_date = {
            reporting_date: (quarter, start, end)
            for quarter, reporting_date, start, end in HCAI_WINDOWS
        }
        for (quarter_label, reporting_date), pub_group in sorted(pub_by_metric[metric_id].items()):
            window = window_by_date.get(reporting_date)
            filename = HCAI_FILES[prefix].get(quarter_label)
            meta = _meta(raw_dir, filename) if filename else {}
            stats = {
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
            if not window or not filename or not Path(str(meta.get("path"))).exists():
                stats["gap"] = (
                    "No UKHSA monthly ODS is held for reporting date "
                    + (reporting_date or "unknown")
                )
                gaps.append({"metric_id": metric_id, **stats})
                metric_periods.setdefault(metric_id, {})[quarter_label] = stats
                continue
            _, start, end = window
            months = _month_range(start, end)
            data, names = get_hcai(prefix, filename)
            computed: dict[str, dict[str, object]] = {}
            for code, month_counts in data.items():
                cases = sum(month_counts.get(month, 0.0) for month in months)
                threshold = thresholds.get(code)
                if threshold is None:
                    continue
                value = cases / threshold if threshold > 0 else cases
                computed[code] = {
                    "value": value,
                    "dims": {
                        "input_months": months,
                        "input_window": f"{months[0]} to {months[-1]}",
                        "numerator": cases,
                        "denominator": threshold,
                        "threshold_2024_25": thresholds_2024[code][prefix],
                        "cases_2024_calendar_year": base_counts.get(code),
                        "threshold_2025_26_derived": threshold,
                        "threshold_zero_actual_cases_shown": threshold == 0,
                    },
                }
            description = str(
                definitions.get(metric_id, {}).get("Description")
                or ("Proportion of E. coli bacteraemia" if metric_id == "OF0048" else "Proportion of C. difficile infections")
            )
            _emit_metric_period(
                metric_id=metric_id,
                definition={**definition, "Description": description},
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                pub_group=pub_group,
                computed=computed,
                names=names,
                source_urls=[
                    str(meta.get("url") or ""),
                    str(threshold_meta.get("url") or ""),
                    str(base_meta.get("url") or ""),
                ],
                source_shas=[
                    str(meta.get("sha256") or ""),
                    str(threshold_meta.get("sha256") or ""),
                    str(base_meta.get("sha256") or ""),
                ],
                fetched_at=str(meta.get("fetched_at") or ""),
                round_dp=2,
                dims_extra={
                    "threshold_source_url": str(threshold_meta.get("url") or ""),
                    "threshold_source_sha256": str(threshold_meta.get("sha256") or ""),
                    "threshold_base_2024_source_url": str(base_meta.get("url") or ""),
                    "threshold_base_2024_source_sha256": str(base_meta.get("sha256") or ""),
                },
                derived_rows=derived_rows,
                comparisons=comparisons,
                metric_periods=metric_periods,
                gaps=gaps,
            )

    # OF0101: frontline healthcare worker flu vaccination uptake.
    if pub_by_metric.get("OF0101"):
        definition = BATCH_DEFINITIONS["OF0101"]
        flu_cache: dict[str, dict[str, dict[str, object]]] = {}
        for (quarter_label, reporting_date), pub_group in sorted(pub_by_metric["OF0101"].items()):
            filename = FLU_FILES.get(reporting_date)
            meta = _meta(raw_dir, filename) if filename else {}
            stats = {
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
            if not filename or not Path(str(meta.get("path"))).exists():
                stats["gap"] = (
                    "No NHS England frontline healthcare worker flu workbook is held for reporting date "
                    + (reporting_date or "unknown")
                )
                gaps.append({"metric_id": "OF0101", **stats})
                metric_periods.setdefault("OF0101", {})[quarter_label] = stats
                continue
            if filename not in flu_cache:
                flu_cache[filename] = _parse_flu_workbook(raw_dir / filename)
            data = flu_cache[filename]
            computed = {
                code: {
                    "value": payload["pct"],
                    "dims": {
                        "numerator": payload.get("numerator"),
                        "denominator": payload.get("denominator"),
                        "vaccination_period": (
                            "1 September 2025 to 1 February 2026"
                            if reporting_date == "Feb-26"
                            else "1 September 2026 to 8 November 2026"
                        ),
                    },
                }
                for code, payload in data.items()
            }
            description = str(
                definitions.get("OF0101", {}).get("Description")
                or "Percentage of frontline healthcare workers to receive a flu vaccination"
            )
            _emit_metric_period(
                metric_id="OF0101",
                definition={**definition, "Description": description},
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                pub_group=pub_group,
                computed=computed,
                names={code: str(payload.get("name") or "") for code, payload in data.items()},
                source_urls=[str(meta.get("url") or "")],
                source_shas=[str(meta.get("sha256") or "")],
                fetched_at=str(meta.get("fetched_at") or ""),
                round_dp=1,
                dims_extra={},
                derived_rows=derived_rows,
                comparisons=comparisons,
                metric_periods=metric_periods,
                gaps=gaps,
            )

    # OF0116: quarterly delayed induction rate.
    if pub_by_metric.get("OF0116"):
        definition = BATCH_DEFINITIONS["OF0116"]
        induction_cache: dict[tuple[str, str, str], dict[str, dict[str, object]]] = {}
        for (quarter_label, reporting_date), pub_group in sorted(pub_by_metric["OF0116"].items()):
            mapping = INDUCTION_FILES.get(reporting_date)
            filename = mapping[0] if mapping else ""
            meta = _meta(raw_dir, filename) if filename else {}
            stats = {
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
            if not mapping or not Path(str(meta.get("path"))).exists():
                stats["gap"] = (
                    "No NHS England delayed induction CSV is held for reporting date "
                    + (reporting_date or "unknown")
                )
                gaps.append({"metric_id": "OF0116", **stats})
                metric_periods.setdefault("OF0116", {})[quarter_label] = stats
                continue
            start, end = mapping[1], mapping[2]
            key = (filename, start, end)
            if key not in induction_cache:
                induction_cache[key] = _parse_induction_csv(raw_dir / filename, start, end)
            data = induction_cache[key]
            computed = {
                code: {
                    "value": payload["value"],
                    "dims": {
                        "source_reporting_period_start": start,
                        "source_reporting_period_end": end,
                        "measure_name": "IOL_rate_quarter",
                    },
                }
                for code, payload in data.items()
            }
            description = str(
                definitions.get("OF0116", {}).get("Description") or "Delayed inductions rate"
            )
            _emit_metric_period(
                metric_id="OF0116",
                definition={**definition, "Description": description},
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                pub_group=pub_group,
                computed=computed,
                names={code: str(payload.get("name") or "") for code, payload in data.items()},
                source_urls=[str(meta.get("url") or "")],
                source_shas=[str(meta.get("sha256") or "")],
                fetched_at=str(meta.get("fetched_at") or ""),
                round_dp=2,
                dims_extra={},
                derived_rows=derived_rows,
                comparisons=comparisons,
                metric_periods=metric_periods,
                gaps=gaps,
            )

    return derived_rows, comparisons, metric_periods, gaps
