"""Urgent and emergency care NOF derivations from original public files.

This module owns the batch-urgent derivations:
- OF0004, OF0015, OF0017: NHS England Ambulance Quality Indicators time series.
- OF0013: NHS England monthly/quarterly A&E acute trust footprint workbook.
- OF0014: NHS England ECDS 12-hour performance / supplementary analysis workbooks.
- OF0008: NHS England monthly diagnostic waiting times and activity provider workbook.
- OF0057: NHS England 2-hour Urgent Community Response performance metrics 2025-26.

All inputs are original files saved under ``data/raw/nof-inputs/batch-urgent``
with ``.source.json`` sidecars.  Published NOF values are loaded only for the
same-trust same-period comparison; no value is fitted or calibrated.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .periods import parse_period

BATCH_RAW_DIR = Path("raw") / "nof-inputs" / "batch-urgent"

QUARTER_MONTHS_AMBULANCE = (
    ("2025-26 Q1", "2025-26", ("April", "May", "June")),
    ("2025-26 Q2", "2025-26", ("July", "August", "September")),
    ("2025-26 Q3", "2025-26", ("October", "November", "December")),
    ("2025-26 Q4", "2025-26", ("January", "February", "March")),
    ("2026-27 Q1", "2026-27", ("April", "May", "June")),
    ("2026-27 Q2", "2026-27", ("July", "August", "September")),
)

AE_QUARTERS = {
    "2025-26 Q1": {
        "kind": "months",
        "files": ("AE-month-2025-04.xls", "AE-month-2025-05.xls", "AE-month-2025-06.xls"),
        "months": ("2025-04", "2025-05", "2025-06"),
        "tolerance": 0.05,
        "round_dp": 1,
    },
    "2025-26 Q2": {
        "kind": "quarter",
        "files": ("AE-2025-26-Q2.xls",),
        "tolerance": 0.05,
        "round_dp": 1,
    },
    "2025-26 Q3": {
        "kind": "quarter",
        "files": ("AE-2025-26-Q3.xls",),
        "tolerance": 0.01,
        "round_dp": 2,
    },
    "2025-26 Q4": {
        "kind": "quarter",
        "files": ("AE-2025-26-Q4.xls",),
        "tolerance": 0.01,
        "round_dp": 2,
    },
    "2026-27 Q1": {
        "kind": "quarter",
        "files": ("AE-2026-27-Q1.xls",),
        "tolerance": 0.05,
        "round_dp": 1,
    },
    "2026-27 Q2": {
        "kind": "quarter",
        "files": ("AE-2026-27-Q2.xls",),
        "tolerance": 0.01,
        "round_dp": 2,
    },
}

ECDS_QUARTER_MONTHS = (
    ("2025-26 Q1", ("2025-04", "2025-05", "2025-06"), "old_t12"),
    ("2025-26 Q2", ("2025-07", "2025-08", "2025-09"), "old_t12"),
    ("2025-26 Q3", ("2025-10", "2025-11", "2025-12"), "new_all"),
    ("2025-26 Q4", ("2026-01", "2026-02", "2026-03"), "new_all"),
    ("2026-27 Q1", ("2026-04", "2026-05", "2026-06"), "new_t12"),
    ("2026-27 Q2", ("2026-07", "2026-08", "2026-09"), "new_t12"),
)

DIAGNOSTICS_PERIODS = (
    ("2026-27 Q1", "Diagnostics-Provider-2026-06.xls", "Jun-26"),
    ("2026-27 Q2", "Diagnostics-Provider-2026-09.xls", "Sep-26"),
)

UCR_QUARTER_MONTHS = (
    ("2025-26 Q1", ("Apr-25", "May-25", "Jun-25")),
    ("2025-26 Q2", ("Jul-25", "Aug-25", "Sep-25")),
    ("2025-26 Q3", ("Oct-25", "Nov-25", "Dec-25")),
    ("2025-26 Q4", ("Jan-26", "Feb-26", "Mar-26")),
)


BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF0004": {
        "formula": "sum of total 999 call answer time (seconds) / sum of calls answered * 1",
        "numerator": "Sum of total 999 call answer time for calls answered (A2) over the year-to-date months",
        "denominator": "Sum of calls answered (A1) over the year-to-date months",
        "unit": "seconds",
        "source_dataset": "nof-inputs/batch-urgent/ambulance-quality-indicators",
        "source_dataset_name": "NHS England Ambulance Quality Indicators AmbSYS time series",
        "tolerance": 0.5,
        "tolerance_note": "Published NOF values are rounded to whole seconds (0 decimal places); match tolerance is 0.5 seconds. The latest published AmbSYS time series includes revisions after earlier NOF quarters; differences are kept as findings.",
        "period_mapping": "2026-27 Q1 = April-June 2026 AmbSYS totals; 2026-27 Q2 = April-September 2026 AmbSYS totals (year-to-date basis). Source: AmbSYS time series to November 2026, Raw sheet, columns A1 (calls answered) and A2 (total answer time in seconds).",
    },
    "OF0008": {
        "formula": "Number waiting 6+ weeks / Total waiting list * 100",
        "numerator": "Number waiting 6+ weeks at month end for the provider across the 15 diagnostic tests",
        "denominator": "Total waiting list at month end for the provider across the 15 diagnostic tests",
        "unit": "%",
        "source_dataset": "nof-inputs/batch-urgent/diagnostic-waiting-times",
        "source_dataset_name": "NHS England Monthly Diagnostics Waiting Times and Activity (DM01) provider workbook",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": "2026-27 Q1 = reporting date Jun-26 (June 2026 provider workbook); 2026-27 Q2 = reporting date Sep-26 (September 2026 provider workbook).",
    },
    "OF0013": {
        "formula": "Total A&E attendances within 4 hours / Total A&E attendances * 100 on the acute trust footprint basis",
        "numerator": "Total A&E attendances admitted, transferred or discharged within 4 hours on the acute trust footprint (including apportioned Type 3 activity)",
        "denominator": "Total A&E attendances on the acute trust footprint",
        "unit": "%",
        "source_dataset": "nof-inputs/batch-urgent/ae-waiting-times-and-activity",
        "source_dataset_name": "NHS England A&E Attendances and Emergency Admissions provider/quarterly workbooks, Acute Trust Footprint Data sheet",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places in most quarters and 1 decimal place in Q1/Q2 2025-26 and Q1 2026-27; tolerance is 0.01 or 0.05 respectively. Quarterly source files revised after an earlier NOF publication are kept as source-vintage mismatches, not tuned.",
        "period_mapping": "Quarter values use the Acute Trust Footprint Data sheet. 2025-26 Q1 is summed from the revised monthly April, May and June 2025 provider files (the revised quarterly Q1 XLS workbook has an xlrd shared-string read error); other quarters use the published quarterly provider workbook.",
    },
    "OF0014": {
        "formula": "Attendances spending over 12 hours in the emergency department / Total attendances * 100",
        "numerator": "Number of attendances spending over 12 hours from arrival in the reporting quarter",
        "denominator": "Total attendances in the reporting quarter on the published metric basis",
        "unit": "%",
        "source_dataset": "nof-inputs/batch-urgent/ecds-supplementary-analysis",
        "source_dataset_name": "NHS England ECDS Supplementary Analysis / ECDS Performance 12 Hour Performance workbooks",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points. Published source data suppress small numbers and were revised over time; differences are kept as findings.",
        "period_mapping": "2025-26 Q1-Q2 use the T1&2 supplementary ECDS monthly analysis final files (April-September 2025). 2025-26 Q3-Q4 use the All Type Attendances columns of the new ECDS Performance 12 Hour Performance sheet (October 2025-March 2026), as stated in the 2025/26 annex. 2026-27 Q1-Q2 use the Type 1 & 2 Attendances columns of the same sheet, which match the published 2026-27 basis.",
    },
    "OF0015": {
        "formula": "(Hear & Treat incidents + See & Treat incidents) / All incidents * 100",
        "numerator": "Hear & Treat (A17) plus See & Treat (A55) incident counts over the year-to-date months",
        "denominator": "All incidents (A7) over the year-to-date months",
        "unit": "%",
        "source_dataset": "nof-inputs/batch-urgent/ambulance-quality-indicators",
        "source_dataset_name": "NHS England Ambulance Quality Indicators AmbSYS time series",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points. AmbSYS Hear & Treat revisions published after the NOF quarter are kept as source-vintage findings.",
        "period_mapping": "2026-27 Q1 = April-June 2026 AmbSYS incidents; 2026-27 Q2 = April-September 2026 AmbSYS incidents. Source: AmbSYS time series to November 2026, Raw sheet, columns A7, A17 and A55.",
    },
    "OF0017": {
        "formula": "Total Category 2 response time / Category 2 incident count / 60 (minutes)",
        "numerator": "Total Category 2 response time (A30, seconds) over the year-to-date months",
        "denominator": "Category 2 incident count (A10) over the year-to-date months",
        "unit": "mins",
        "source_dataset": "nof-inputs/batch-urgent/ambulance-quality-indicators",
        "source_dataset_name": "NHS England Ambulance Quality Indicators AmbSYS time series",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 minutes. AmbSYS revisions published after earlier NOF quarters are kept as findings.",
        "period_mapping": "Year-to-date quarters from AmbSYS monthly totals: 2025-26 Q1 Apr-Jun 2025; Q2 Apr-Sep 2025; Q3 Apr-Dec 2025; Q4 Apr 2025-Mar 2026; 2026-27 Q1 Apr-Jun 2026; Q2 Apr-Sep 2026. Source: AmbSYS time series Raw sheet columns A10 and A30.",
    },
    "OF0057": {
        "formula": "Sum over the quarter of (monthly 2-hour UCR % * monthly in-scope referrals) / sum of monthly in-scope referrals * 100",
        "numerator": "Monthly count of 2-hour UCR referrals achieving the 2-hour standard (derived from published monthly percentage and Table 2 in-scope count); weighted quarterly total",
        "denominator": "Monthly count of 2-hour UCR referrals in scope of the 2-hour standard (Table 2), summed over the quarter",
        "unit": "%",
        "source_dataset": "nof-inputs/batch-urgent/2-hour-urgent-community-response",
        "source_dataset_name": "NHS England 2-hour Urgent Community Response Performance Metrics 2025-26 workbook",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points. The public workbook rounds disclosure counts to the nearest 5 and monthly percentages are rounded; the underlying CSDS data used by NOF are not published in the workbook, so differences are kept as findings.",
        "period_mapping": "2025-26 Q1 = Apr-May-Jun 2025; Q2 = Jul-Aug-Sep 2025; Q3 = Oct-Nov-Dec 2025; Q4 = Jan-Feb-Mar 2026. Source: Table 1 (% achieving 2-hour standard) and Table 2 (in-scope count), provider rows.",
    },
}


def _raw_dir(out_dir: Path) -> Path:
    return Path(out_dir) / BATCH_RAW_DIR


def _source_meta(path: Path) -> dict[str, object]:
    sidecar = path.with_name(path.name + ".source.json")
    meta: dict[str, object] = {}
    if sidecar.exists():
        try:
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    if not meta.get("sha256") and path.exists():
        meta["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    meta.setdefault("url", "")
    meta.setdefault("fetched_at", "")
    meta.setdefault("source_page", "")
    return meta


def _reporting_date(rows: list[dict[str, object]], fallback: str) -> str:
    for row in rows:
        dims = row.get("dims") or {}
        if isinstance(dims, dict) and dims.get("Reporting_date"):
            return str(dims["Reporting_date"])
    return fallback


def _definition_description(definitions: dict[str, dict[str, object]], mid: str) -> str:
    defn = definitions.get(mid) or {}
    return str(defn.get("Description") or defn.get("description") or "")


def _ensure_definitions(out_dir: Path, definitions: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    if all(mid in definitions for mid in BATCH_DEFINITIONS):
        return definitions
    merged = dict(definitions)
    ref = Path(out_dir) / "reference" / "nof_metrics.json"
    if ref.exists():
        try:
            payload = json.loads(ref.read_text(encoding="utf-8"))
            for item in payload.get("metrics") or []:
                mid = str(item.get("Metric_ID") or "")
                if mid in BATCH_DEFINITIONS and mid not in merged:
                    merged[mid] = item
        except (OSError, ValueError):
            pass
    return merged


def _ensure_published(
    out_dir: Path,
    tidy_dir: Path,
    published_rows: list[dict[str, object]],
) -> list[dict[str, object]]:
    if any(str(row.get("metric") or "") in BATCH_DEFINITIONS for row in published_rows):
        return published_rows
    from .nof_derivation import _load_published_nof

    return _load_published_nof(tidy_dir, list(BATCH_DEFINITIONS))


def _make_period_stats(
    quarter_label: str,
    published: list[dict[str, object]],
    comparisons: list[dict[str, object]],
    tolerance: float,
    derived_rows: int,
    missing_codes: list[str],
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    matched = sum(1 for c in comparisons if c.get("matched") is True)
    diffs = [float(c["abs_diff"]) for c in comparisons if c.get("abs_diff") not in (None, "")]
    stats: dict[str, object] = {
        "quarter": quarter_label,
        "published_rows": len(published),
        "derived_rows": derived_rows,
        "compared": len(comparisons),
        "matched": matched,
        "match_rate": (matched / len(comparisons)) if comparisons else None,
        "max_abs_diff": max(diffs) if diffs else None,
        "tolerance": tolerance,
    }
    if missing_codes:
        stats["missing_input_trusts"] = len(missing_codes)
        stats["missing_input_codes"] = sorted(missing_codes)
    if extra:
        stats.update(extra)
    return stats


def _build_rows_and_comparisons(
    *,
    mid: str,
    definition: dict[str, object],
    descriptions: dict[str, str],
    quarter_label: str,
    published: list[dict[str, object]],
    values: dict[str, tuple[float, dict[str, object]]],
    tolerance: float,
    round_dp: int,
    source_meta_list: list[dict[str, object]],
    reporting_date: str,
    input_months: list[str],
    extra_dims: dict[str, object] | None = None,
    missing_codes: list[str] | None = None,
):
    from . import nof_derivation as nd

    urls = [str(m.get("url") or "") for m in source_meta_list if m.get("url")]
    shas = [str(m.get("sha256") or "") for m in source_meta_list if m.get("sha256")]
    fetched = [str(m.get("fetched_at") or "") for m in source_meta_list if m.get("fetched_at")]
    primary_url = urls[0] if urls else ""
    primary_sha = shas[0] if shas else ""
    primary_fetched = fetched[-1] if fetched else ""
    rows: list[dict[str, object]] = []
    comps: list[dict[str, object]] = []
    for pub in published:
        code = str(pub.get("org_code") or "")
        if not code or code not in values:
            continue
        derived_value, details = values[code]
        org_name = str(pub.get("org_name") or "")
        dims = {
            "nof_reporting_date": reporting_date,
            "input_months": input_months,
            "source_urls": urls,
            "source_file_sha256s": shas,
            "source_files": [Path(str(m.get("path") or "")).name for m in source_meta_list],
            "input_basis": "original_publisher_files",
        }
        if extra_dims:
            dims.update(extra_dims)
        dims.update(details.get("dims") or {})
        rows.append(
            nd._nof_derived_row(
                metric_id=mid,
                definition=definition,
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code,
                org_name=org_name,
                value=derived_value,
                dimensions=dims,
                source_url=primary_url,
                sha256=primary_sha,
                fetched_at=primary_fetched,
            )
        )
        pub_value = pub.get("value")
        if pub_value is None:
            continue
        comps.append(
            nd._comparison_row(
                metric_id=mid,
                description=descriptions.get(mid, _definition_description({}, mid)),
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=derived_value,
                tolerance=tolerance,
                source_dataset=str(definition.get("source_dataset") or ""),
                round_dp=round_dp,
            )
        )
    return rows, comps


def _load_ambulance(raw: Path):
    from openpyxl import load_workbook

    path = raw / "ambulance" / "AmbSYS-Time-Series-to-20261130.xlsx"
    meta = _source_meta(path)
    meta["path"] = str(path)
    wb = load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["Raw"].iter_rows(values_only=True))
    wb.close()
    headers = rows[4]
    idx: dict[str, int] = {str(code): j for j, code in enumerate(headers) if code}
    data: dict[tuple[str, str, str], tuple[object, ...]] = {}
    for row in rows[5:]:
        if not row or len(row) < max(idx.get("A55", 0), idx.get("A30", 0)) + 1:
            continue
        year, month, area = row[1], row[2], row[5]
        if year in ("2025-26", "2026-27") and month and area and str(area) != "ENG":
            data[(str(year), str(month), str(area))] = row
    return data, idx, meta


def _derive_ambulance(out_dir: Path, definitions, published_rows):
    raw = _raw_dir(out_dir)
    data, idx, meta = _load_ambulance(raw)
    pub_by = _published_by_metric_period(published_rows, ("OF0004", "OF0015", "OF0017"))
    rows: list[dict[str, object]] = []
    comps: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = defaultdict(dict)
    gaps: list[dict[str, object]] = []

    for mid in ("OF0004", "OF0015", "OF0017"):
        definition = BATCH_DEFINITIONS[mid]
        desc = {mid: _definition_description(definitions, mid)}
        for qlabel, year, months in QUARTER_MONTHS_AMBULANCE:
            pub = pub_by.get((mid, qlabel), [])
            if not pub:
                continue
            areas = sorted({key[2] for key in data if key[0] == year and key[1] in months})
            values: dict[str, tuple[float, dict[str, object]]] = {}
            for area in areas:
                rs = [data.get((year, month, area)) for month in months]
                if any(r is None for r in rs):
                    continue
                assert all(r is not None for r in rs)
                if mid == "OF0004":
                    den = sum(float(r[idx["A1"]] or 0) for r in rs if r is not None)
                    num = sum(float(r[idx["A2"]] or 0) for r in rs if r is not None)
                    if den <= 0:
                        continue
                    value = num / den
                    details = {"dims": {"numerator": round(num, 6), "denominator": round(den, 6), "metric_basis": "Calls sheet A1 calls answered, A2 total answer time (seconds)"}}
                elif mid == "OF0015":
                    den = sum(float(r[idx["A7"]] or 0) for r in rs if r is not None)
                    num = sum(float(r[idx["A17"]] or 0) + float(r[idx["A55"]] or 0) for r in rs if r is not None)
                    if den <= 0:
                        continue
                    value = num / den * 100.0
                    details = {"dims": {"numerator": round(num, 6), "denominator": round(den, 6), "metric_basis": "Raw sheet A17 Hear & Treat + A55 See & Treat over A7 all incidents"}}
                else:
                    den = sum(float(r[idx["A10"]] or 0) for r in rs if r is not None)
                    num = sum(float(r[idx["A30"]] or 0) for r in rs if r is not None)
                    if den <= 0:
                        continue
                    value = num / den / 60.0
                    details = {"dims": {"numerator": round(num, 6), "denominator": round(den, 6), "metric_basis": "Raw sheet A30 total response time (seconds) / A10 category 2 count / 60"}}
                values[area] = (value, details)
            missing = [str(p.get("org_code") or "") for p in pub if str(p.get("org_code") or "") not in values]
            reporting_date = _reporting_date(pub, qlabel)
            # For OF0004 published values are whole seconds; others 2 decimal places.
            round_dp = 0 if mid == "OF0004" else 2
            tolerance = float(definition["tolerance"])
            rws, cps = _build_rows_and_comparisons(
                mid=mid,
                definition=definition,
                descriptions=desc,
                quarter_label=qlabel,
                published=pub,
                values=values,
                tolerance=tolerance,
                round_dp=round_dp,
                source_meta_list=[meta],
                reporting_date=reporting_date,
                input_months=list(months),
                extra_dims={"year": year, "ambulance_areas": areas},
                missing_codes=missing,
            )
            rows.extend(rws)
            comps.extend(cps)
            periods[mid][qlabel] = _make_period_stats(
                qlabel, pub, cps, tolerance, len(rws), missing,
                extra={"rule_not_published_rows": 0, "input_measure": "AmbSYS-Raw"},
            )
    return rows, comps, periods, gaps


def _parse_footprint(path: Path) -> dict[str, tuple[float, float]]:
    import xlrd

    wb = xlrd.open_workbook(str(path))
    sheet = wb.sheet_by_name("Acute Trust Footprint Data")
    headers: list[str] = []
    header_row = -1
    for r in range(min(25, sheet.nrows)):
        vals = [str(sheet.cell_value(r, c)).strip().replace("\n", " ") for c in range(sheet.ncols)]
        if "Code" in vals and any("Total attendances" in v for v in vals):
            headers = vals
            header_row = r
            break
    if header_row < 0:
        raise ValueError(f"No Acute Trust Footprint Data header in {path}")
    c_code = headers.index("Code")
    c_total = headers.index("Total attendances")
    c_under = next(i for i, h in enumerate(headers) if "Total Attendances < 4 hours" in h)
    out: dict[str, tuple[float, float]] = {}
    for r in range(header_row + 1, sheet.nrows):
        code = str(sheet.cell_value(r, c_code)).strip()
        if not code or code == "-":
            continue
        total = sheet.cell_value(r, c_total)
        under = sheet.cell_value(r, c_under)
        if isinstance(total, (int, float)) and isinstance(under, (int, float)) and total > 0:
            out[code] = (float(total), float(under))
    return out


def _derive_ae(out_dir: Path, definitions, published_rows):
    raw = _raw_dir(out_dir) / "ae"
    pub_by = _published_by_metric_period(published_rows, ("OF0013",))
    rows: list[dict[str, object]] = []
    comps: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = defaultdict(dict)
    gaps: list[dict[str, object]] = []
    mid = "OF0013"
    definition = BATCH_DEFINITIONS[mid]
    desc = {mid: _definition_description(definitions, mid)}
    for qlabel, spec in AE_QUARTERS.items():
        pub = pub_by.get((mid, qlabel), [])
        if not pub:
            continue
        files = [raw / name for name in spec["files"]]  # type: ignore[index]
        metas = []
        for p in files:
            m = _source_meta(p)
            m["path"] = str(p)
            metas.append(m)
        totals: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        if spec["kind"] == "months":
            for p in files:
                for code, (total, under) in _parse_footprint(p).items():
                    totals[code][0] += total
                    totals[code][1] += under
            months = list(spec["months"])  # type: ignore[index]
            basis = "sum of monthly acute trust footprint workbooks"
        else:
            for code, (total, under) in _parse_footprint(files[0]).items():
                totals[code][0] = total
                totals[code][1] = under
            months = []
            basis = "quarterly acute trust footprint workbook"
        values: dict[str, tuple[float, dict[str, object]]] = {}
        for code, (total, under) in totals.items():
            if total > 0:
                values[code] = (
                    under / total * 100.0,
                    {"dims": {"numerator": round(under, 6), "denominator": round(total, 6), "metric_basis": basis}},
                )
        missing = [str(p.get("org_code") or "") for p in pub if str(p.get("org_code") or "") not in values]
        reporting_date = _reporting_date(pub, qlabel)
        tolerance = float(spec["tolerance"])  # type: ignore[index]
        round_dp = int(spec["round_dp"])  # type: ignore[index]
        rws, cps = _build_rows_and_comparisons(
            mid=mid,
            definition=definition,
            descriptions=desc,
            quarter_label=qlabel,
            published=pub,
            values=values,
            tolerance=tolerance,
            round_dp=round_dp,
            source_meta_list=metas,
            reporting_date=reporting_date,
            input_months=months,
            extra_dims={"ae_basis": basis},
            missing_codes=missing,
        )
        rows.extend(rws)
        comps.extend(cps)
        periods[mid][qlabel] = _make_period_stats(
            qlabel, pub, cps, tolerance, len(rws), missing,
            extra={"rule_not_published_rows": 0, "input_measure": "Acute Trust Footprint Data"},
        )
    return rows, comps, periods, gaps


def _parse_ecds_old(path: Path) -> dict[str, tuple[float, float]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb["System & Provider Summary - T1"]
    rows = list(ws.iter_rows(values_only=True))
    header_row = -1
    headers: list[str] = []
    for i, row in enumerate(rows[:30]):
        vals = [str(x) if x is not None else "" for x in row]
        if any("12hr %" in v for v in vals) and any("Org Code" in v for v in vals):
            header_row = i
            headers = vals
            break
    if header_row < 0:
        raise ValueError(f"No T1 ECDS header in {path}")
    c_code = next(j for j, h in enumerate(headers) if "Org Code" in h)
    c_num = next(j for j, h in enumerate(headers) if ">12hrs" in h)
    c_den = next(j for j, h in enumerate(headers) if "12hr % Denominator" in h)
    out: dict[str, tuple[float, float]] = {}
    for row in rows[header_row + 1 :]:
        if not row or c_code >= len(row):
            continue
        code = str(row[c_code] or "").strip()
        if not code or code == "-":
            continue
        num = row[c_num]
        den = row[c_den]
        if isinstance(num, (int, float)) and isinstance(den, (int, float)) and den > 0:
            out[code] = (float(num), float(den))
    wb.close()
    return out


def _parse_ecds_new(path: Path, use_all: bool) -> dict[str, tuple[float, float]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    if "12 Hour Performance" not in wb.sheetnames:
        wb.close()
        return {}
    ws = wb["12 Hour Performance"]
    rows = list(ws.iter_rows(values_only=True))
    header_row = -1
    headers: list[str] = []
    data_start = 0
    for i, row in enumerate(rows[:30]):
        vals = [str(x) if x is not None else "" for x in row]
        if any(v.strip() == "Parent Organisation" for v in vals) and any("Organisation Code" in v for v in vals):
            headers = vals
            header_row = i
            data_start = i + 1
            break
        if any(v.strip() == "Parent Organisation" for v in vals):
            # The next row contains the detailed column names.
            if i + 1 < len(rows):
                headers = [str(x) if x is not None else "" for x in rows[i + 1]]
                header_row = i
                data_start = i + 2
                break
    if header_row < 0:
        wb.close()
        return {}
    c_code = next(j for j, h in enumerate(headers) if "Organisation Code" in h)
    c_name = next(j for j, h in enumerate(headers) if h.strip() == "Organisation")
    total_cols = [j for j, h in enumerate(headers) if h.strip() == "Total"]
    over_cols = [j for j, h in enumerate(headers) if h.strip() == "Over 12 Hours"]
    if not total_cols or not over_cols:
        wb.close()
        return {}
    c_total = total_cols[-1 if use_all else 0]
    c_over = over_cols[-1 if use_all else 0]
    out: dict[str, tuple[float, float]] = {}
    for row in rows[data_start:]:
        if not row or c_code >= len(row):
            continue
        name = str(row[c_name] or "").strip() if c_name < len(row) else ""
        code = str(row[c_code] or "").strip()
        if name != "Total" or not code:
            continue
        total = row[c_total]
        over = row[c_over]
        if isinstance(total, (int, float)) and isinstance(over, (int, float)) and total > 0:
            out[code] = (float(over), float(total))
    wb.close()
    return out


def _derive_ecds_12h(out_dir: Path, definitions, published_rows):
    raw = _raw_dir(out_dir) / "ae"
    pub_by = _published_by_metric_period(published_rows, ("OF0014",))
    rows: list[dict[str, object]] = []
    comps: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = defaultdict(dict)
    gaps: list[dict[str, object]] = []
    mid = "OF0014"
    definition = BATCH_DEFINITIONS[mid]
    desc = {mid: _definition_description(definitions, mid)}
    for qlabel, months, mode in ECDS_QUARTER_MONTHS:
        pub = pub_by.get((mid, qlabel), [])
        if not pub:
            continue
        files = [raw / f"ECDS-{month}.xlsx" for month in months]
        metas = []
        for p in files:
            m = _source_meta(p)
            m["path"] = str(p)
            metas.append(m)
        totals: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        month_counts: dict[str, int] = defaultdict(int)
        for month, p in zip(months, files):
            if mode == "old_t12":
                parsed = _parse_ecds_old(p)
            elif mode == "new_all":
                parsed = _parse_ecds_new(p, use_all=True)
            else:
                parsed = _parse_ecds_new(p, use_all=False)
            for code, (num, den) in parsed.items():
                totals[code][0] += num
                totals[code][1] += den
                month_counts[code] += 1
        values: dict[str, tuple[float, dict[str, object]]] = {}
        basis = {"old_t12": "T1&2 supplementary ECDS monthly final files", "new_all": "All Type Attendances columns, ECDS Performance 12 Hour Performance sheet", "new_t12": "Type 1 & 2 Attendances columns, ECDS Performance 12 Hour Performance sheet"}[mode]
        for code, (num, den) in totals.items():
            if den > 0 and month_counts.get(code, 0) == len(months):
                values[code] = (
                    num / den * 100.0,
                    {"dims": {"numerator": round(num, 6), "denominator": round(den, 6), "metric_basis": basis}},
                )
        missing = [str(p.get("org_code") or "") for p in pub if str(p.get("org_code") or "") not in values]
        reporting_date = _reporting_date(pub, qlabel)
        tolerance = float(definition["tolerance"])
        rws, cps = _build_rows_and_comparisons(
            mid=mid,
            definition=definition,
            descriptions=desc,
            quarter_label=qlabel,
            published=pub,
            values=values,
            tolerance=tolerance,
            round_dp=2,
            source_meta_list=metas,
            reporting_date=reporting_date,
            input_months=list(months),
            extra_dims={"ecds_basis": basis, "ecds_mode": mode},
            missing_codes=missing,
        )
        rows.extend(rws)
        comps.extend(cps)
        periods[mid][qlabel] = _make_period_stats(
            qlabel, pub, cps, tolerance, len(rws), missing,
            extra={"rule_not_published_rows": 0, "input_measure": "ECDS 12 Hour Performance", "ecds_basis": basis},
        )
    return rows, comps, periods, gaps


def _parse_diagnostics_provider(path: Path) -> dict[str, tuple[float, float]]:
    import xlrd

    wb = xlrd.open_workbook(str(path))
    sheet = wb.sheet_by_name("Provider")
    header_row = -1
    headers: list[str] = []
    for r in range(min(25, sheet.nrows)):
        vals = [str(sheet.cell_value(r, c)).strip() for c in range(sheet.ncols)]
        if "Provider Code" in vals and "Total Waiting List" in vals:
            headers = vals
            header_row = r
            break
    if header_row < 0:
        raise ValueError(f"No diagnostics provider header in {path}")
    c_code = headers.index("Provider Code")
    c_total = headers.index("Total Waiting List")
    c_six = headers.index("Number waiting 6+ Weeks")
    out: dict[str, tuple[float, float]] = {}
    for r in range(header_row + 1, sheet.nrows):
        code = str(sheet.cell_value(r, c_code)).strip()
        if not code:
            continue
        total = sheet.cell_value(r, c_total)
        six = sheet.cell_value(r, c_six)
        if isinstance(total, (int, float)) and isinstance(six, (int, float)) and total > 0:
            out[code] = (float(six), float(total))
    return out


def _derive_diagnostics(out_dir: Path, definitions, published_rows):
    raw = _raw_dir(out_dir) / "diagnostics"
    pub_by = _published_by_metric_period(published_rows, ("OF0008",))
    rows: list[dict[str, object]] = []
    comps: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = defaultdict(dict)
    gaps: list[dict[str, object]] = []
    mid = "OF0008"
    definition = BATCH_DEFINITIONS[mid]
    desc = {mid: _definition_description(definitions, mid)}
    for qlabel, filename, reporting_date_label in DIAGNOSTICS_PERIODS:
        pub = pub_by.get((mid, qlabel), [])
        if not pub:
            continue
        path = raw / filename
        meta = _source_meta(path)
        meta["path"] = str(path)
        parsed = _parse_diagnostics_provider(path)
        values: dict[str, tuple[float, dict[str, object]]] = {}
        for code, (six, total) in parsed.items():
            if total > 0:
                values[code] = (
                    six / total * 100.0,
                    {"dims": {"numerator": round(six, 6), "denominator": round(total, 6), "metric_basis": "Provider sheet Number waiting 6+ Weeks / Total Waiting List"}},
                )
        missing = [str(p.get("org_code") or "") for p in pub if str(p.get("org_code") or "") not in values]
        reporting_date = _reporting_date(pub, reporting_date_label)
        tolerance = float(definition["tolerance"])
        rws, cps = _build_rows_and_comparisons(
            mid=mid,
            definition=definition,
            descriptions=desc,
            quarter_label=qlabel,
            published=pub,
            values=values,
            tolerance=tolerance,
            round_dp=2,
            source_meta_list=[meta],
            reporting_date=reporting_date,
            input_months=[reporting_date_label],
            extra_dims={"diagnostics_reporting_date": reporting_date_label},
            missing_codes=missing,
        )
        rows.extend(rws)
        comps.extend(cps)
        periods[mid][qlabel] = _make_period_stats(
            qlabel, pub, cps, tolerance, len(rws), missing,
            extra={"rule_not_published_rows": 0, "input_measure": "DM01 Provider waiting list"},
        )
    return rows, comps, periods, gaps


def _load_ucr_table(workbook, sheet_name: str):
    ws = workbook[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    header_row = -1
    headers: list[str] = []
    for i, row in enumerate(rows[:20]):
        vals = [str(x).strip() if x is not None else "" for x in row]
        if any(v == "ODS Code" for v in vals):
            header_row = i
            headers = vals
            break
    if header_row < 0:
        raise ValueError(f"No UCR header in sheet {sheet_name}")
    month_cols = {
        h: j
        for j, h in enumerate(headers)
        if h
        in (
            "Apr-25", "May-25", "Jun-25", "Jul-25", "Aug-25", "Sep-25",
            "Oct-25", "Nov-25", "Dec-25", "Jan-26", "Feb-26", "Mar-26",
        )
    }
    out: dict[str, dict[str, object]] = {}
    for row in rows[header_row + 1 :]:
        if not row:
            continue
        code = str(row[0] or "").strip()
        if not code:
            continue
        out[code] = {month: row[j] for month, j in month_cols.items()}
    return out


def _derive_ucr(out_dir: Path, definitions, published_rows):
    from openpyxl import load_workbook

    raw = _raw_dir(out_dir) / "ucr"
    path = raw / "UCR-2025-26.xlsx"
    meta = _source_meta(path)
    meta["path"] = str(path)
    wb = load_workbook(path, read_only=True, data_only=True)
    table1 = _load_ucr_table(wb, "Table 1")
    table2 = _load_ucr_table(wb, "Table 2")
    wb.close()
    pub_by = _published_by_metric_period(published_rows, ("OF0057",))
    rows: list[dict[str, object]] = []
    comps: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = defaultdict(dict)
    gaps: list[dict[str, object]] = []
    mid = "OF0057"
    definition = BATCH_DEFINITIONS[mid]
    desc = {mid: _definition_description(definitions, mid)}
    for qlabel, months in UCR_QUARTER_MONTHS:
        pub = pub_by.get((mid, qlabel), [])
        if not pub:
            continue
        values: dict[str, tuple[float, dict[str, object]]] = {}
        for code in table1:
            if code not in table2:
                continue
            num_parts: list[float] = []
            den_parts: list[float] = []
            used: list[str] = []
            for month in months:
                pct = table1[code].get(month)
                count = table2[code].get(month)
                if isinstance(pct, (int, float)) and isinstance(count, (int, float)) and count > 0:
                    den_parts.append(float(count))
                    num_parts.append(float(pct) * float(count))
                    used.append(month)
            if den_parts:
                den = sum(den_parts)
                num = sum(num_parts)
                values[code] = (
                    num / den * 100.0,
                    {
                        "dims": {
                            "numerator": round(num, 6),
                            "denominator": round(den, 6),
                            "months_used": used,
                            "metric_basis": "Table 1 monthly percentage weighted by Table 2 monthly in-scope referral count",
                        }
                    },
                )
        missing = [str(p.get("org_code") or "") for p in pub if str(p.get("org_code") or "") not in values]
        reporting_date = _reporting_date(pub, qlabel)
        tolerance = float(definition["tolerance"])
        rws, cps = _build_rows_and_comparisons(
            mid=mid,
            definition=definition,
            descriptions=desc,
            quarter_label=qlabel,
            published=pub,
            values=values,
            tolerance=tolerance,
            round_dp=2,
            source_meta_list=[meta],
            reporting_date=reporting_date,
            input_months=list(months),
            extra_dims={"ucr_tables": ["Table 1", "Table 2"]},
            missing_codes=missing,
        )
        rows.extend(rws)
        comps.extend(cps)
        periods[mid][qlabel] = _make_period_stats(
            qlabel, pub, cps, tolerance, len(rws), missing,
            extra={"rule_not_published_rows": 0, "input_measure": "UCR Table 1 and Table 2"},
        )
    return rows, comps, periods, gaps


def _published_by_metric_period(
    published_rows: list[dict[str, object]], metric_ids: tuple[str, ...]
) -> dict[tuple[str, str], list[dict[str, object]]]:
    out: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    wanted = set(metric_ids)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid in wanted:
            out[(mid, str(row.get("period") or ""))].append(row)
    return out


def derive_batch(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
):
    """Derive the urgent/emergency batch; return rows, comparisons, stats, gaps."""
    del cache_dir
    definitions = _ensure_definitions(Path(out_dir), definitions)
    published_rows = _ensure_published(Path(out_dir), Path(tidy_dir), published_rows)
    all_rows: list[dict[str, object]] = []
    all_comps: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    for fn in (_derive_ambulance, _derive_ae, _derive_ecds_12h, _derive_diagnostics, _derive_ucr):
        rows, comps, periods, batch_gaps = fn(Path(out_dir), definitions, published_rows)
        all_rows.extend(rows)
        all_comps.extend(comps)
        for mid, stats in periods.items():
            metric_periods.setdefault(mid, {}).update(stats)
        gaps.extend(batch_gaps)
    return all_rows, all_comps, metric_periods, gaps
