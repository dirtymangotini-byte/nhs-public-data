"""Independent NOF derivations from NHS England finance and intermediate care files.

Built metrics:
- OF0077 (2026/27 Q1-Q2): percentage of intermediate care beds occupied by
  people who do not meet the criteria to reside, from NHS England Intermediate
  Care monthly Table 10 provider rows.
- OF0081 (2026/27 Q1-Q2): variance to plan year-to-date, from the provider
  positions in the NHS England Financial performance report workbooks.

OF0079 (planned surplus/deficit) is not built: NHS England publishes the
planned surplus/deficit excluding DSF in the 2026/27 finance workbooks, but not
the annual planned turnover/DSF denominator needed by the NOF definition, and
the 2025/26 reports are HTML only and show variance percentages rounded to one
decimal place.  No value is substituted or fitted.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

from .normalize import clean, parse_number

RAW_SUBDIR = Path("raw") / "nof-inputs" / "batch-finance"
INTERMEDIATE_SUBDIR = RAW_SUBDIR / "intermediate-care"
FINANCE_SUBDIR = RAW_SUBDIR / "financial-performance"

INTERMEDIATE_FILES = {
    "2026-27 Q1": [
        "Intermediate-care-monthly-data-April-2026-Revised.xlsx",
        "Intermediate-care-monthly-data-May-2026-Revised.xlsx",
        "Intermediate-care-monthly-data-June-2026-Revised.xlsx",
    ],
    "2026-27 Q2": [
        "Intermediate-care-monthly-data-July-2026-Revised.xlsx",
        "Intermediate-care-monthly-data-August-2026-Revised-v2.xlsx",
        "Intermediate-care-monthly-data-September-2026-Revised.xlsx",
    ],
}

FINANCE_FILES = {
    "2026-27 Q1": (
        "financial-quarterly-report-q1-26-27-v1.1.xlsx",
        "Jun-26",
    ),
    "2026-27 Q2": (
        "nhs-quarterly-report-q2-26-27.xlsx",
        "M6 26/27",
    ),
}

REGIONAL_SHEETS = (
    "2. North West",
    "3. North East",
    "4. Midlands",
    "5. East",
    "6. London",
    "7. South West",
    "8. South East",
)

BATCH_DEFINITIONS = {
    "OF0077": {
        "formula": (
            "Sum over the quarter of the intermediate care daily count of patients "
            "remaining in hospital who do not meet the criteria to reside / sum over "
            "the quarter of intermediate care beds occupied at 23.59 hours * 100. "
            "Provider rows are taken from Table 10 of each monthly Intermediate Care "
            "data collection workbook."
        ),
        "numerator": (
            "Daily number of patients remaining in hospital who did not meet the "
            "requirements to remain in an intermediate care service (criteria to reside), "
            "summed over the days and months in the quarter"
        ),
        "denominator": (
            "Daily number of NHS or jointly commissioned intermediate care beds occupied "
            "at 23.59 hours, summed over the same days and months"
        ),
        "unit": "percent",
        "source_dataset": "nof-inputs/nhs-intermediate-care",
        "source_dataset_name": "NHS England Intermediate Care Data Collection monthly workbooks",
        "tolerance": 0.01,
        "tolerance_note": (
            "Published NOF values are rounded to 2 decimal places; match tolerance is "
            "0.01 percentage points. The held monthly workbooks are later revised versions "
            "of the published collection, so real revision differences are kept as findings."
        ),
        "period_mapping": (
            "Q1 2026/27 -> April, May and June 2026 monthly workbooks; "
            "Q2 2026/27 -> July, August and September 2026 monthly workbooks"
        ),
    },
    "OF0081": {
        "formula": (
            "YTD variance to financial plan % of turnover: (YTD actual surplus/deficit "
            "minus YTD planned surplus/deficit) / YTD turnover * 100. The published "
            "financial performance workbook gives this as 'Var % of turnover' for each "
            "provider; it is converted from fraction to percent."
        ),
        "numerator": (
            "YTD actual surplus/(deficit) including DSF minus YTD plan surplus/(deficit) "
            "including DSF, in £m (workbook 'YTD Var £m')"
        ),
        "denominator": "YTD turnover, in £m (workbook 'YTD Turnover/Allocation')",
        "unit": "percent",
        "source_dataset": "nof-inputs/nhs-financial-performance-reports",
        "source_dataset_name": "NHS England Financial performance reports (quarterly provider tables)",
        "tolerance": 0.01,
        "tolerance_note": (
            "Published NOF values are rounded to 2 decimal places; match tolerance is "
            "0.01 percentage points."
        ),
        "period_mapping": (
            "2026/27 Q1 -> Financial performance report 2026/27: Quarter 1 workbook "
            "(reporting date Jun-26); 2026/27 Q2 -> Financial performance report 2026/27: "
            "Quarter 2 workbook (reporting date M6 26/27). 2025/26 quarterly reports are "
            "HTML-only long-read pages with variance percentages rounded to 1 decimal place; "
            "no downloadable 2025/26 workbook was found."
        ),
    },
}

BATCH_UNRESOLVED = {
    "OF0079": {
        "date_checked": "2026-12-19",
        "publisher_pages": [
            "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
            "https://www.england.nhs.uk/publication/financial-performance-reports/",
            "https://www.england.nhs.uk/long-read/financial-performance-report-2025-26-quarter-4/",
        ],
        "missing": (
            "No public trust-level annual plan return file is published (the technical "
            "specification says planned surplus/deficit is 'not currently published and is "
            "based on annual financial plan returns'). The 2026/27 Q1/Q2 Financial "
            "performance workbooks publish 'Plan Surplus/Deficit excl. DSF' for each "
            "provider but do not publish the annual planned turnover/DSF denominator that "
            "the NOF definition requires. The 2025/26 quarterly reports are HTML-only "
            "long-read pages and show one-decimal variance percentages, with no turnover "
            "column. A value using annualised YTD turnover would be a proxy, so OF0079 is "
            "not built."
        ),
    },
}


def _load_source_meta(path: Path) -> dict[str, object]:
    source_path = Path(str(path) + ".source.json")
    if source_path.exists():
        try:
            return json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    return {}


def parse_intermediate_table10(path: Path) -> dict[str, dict[str, float]]:
    """Return provider code -> {numerator, denominator, days} from Table 10."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    if "Table 10" not in workbook.sheetnames:
        workbook.close()
        return {}
    sheet = workbook["Table 10"]
    rows = list(sheet.iter_rows(values_only=True))
    workbook.close()
    if len(rows) < 7:
        return {}
    date_cols = [j for j, value in enumerate(rows[4]) if hasattr(value, "year")]
    totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"numerator": 0.0, "denominator": 0.0, "days": 0.0}
    )
    for row in rows[16:]:
        if not row or len(row) < 5 or row[1] is None:
            continue
        code = str(row[2] or "").strip()
        name = str(row[3] or "").strip()
        if not code or not name:
            continue
        for date_col in date_cols:
            if date_col + 2 >= len(row):
                continue
            numerator = row[date_col]
            denominator = row[date_col + 1]
            if isinstance(numerator, (int, float)) and isinstance(denominator, (int, float)):
                totals[code]["numerator"] += float(numerator)
                totals[code]["denominator"] += float(denominator)
                totals[code]["days"] += 1
    return dict(totals)


def _first_table_rows(rows: list[tuple[object, ...]], header_text: str) -> tuple[list[tuple[object, ...]], int, int]:
    """Find the first provider table below a header and return (rows, name_col, value_col)."""
    for index, row in enumerate(rows):
        if not row:
            continue
        if not any(isinstance(cell, str) and header_text in cell for cell in row):
            continue
        headers = row
        name_col = next(
            (j for j, cell in enumerate(headers) if isinstance(cell, str) and "Provider / ICB Name" in cell),
            None,
        )
        value_col = next(
            (j for j, cell in enumerate(headers) if isinstance(cell, str) and header_text in cell),
            None,
        )
        if name_col is None or value_col is None or name_col - 1 < 0:
            continue
        data: list[tuple[object, ...]] = []
        started = False
        for data_row in rows[index + 1:]:
            if not data_row or len(data_row) <= max(name_col, value_col):
                if started:
                    break
                continue
            name = data_row[name_col]
            code = data_row[name_col - 1]
            if not isinstance(name, str) or not name.strip() or not code:
                if started:
                    break
                continue
            started = True
            data.append(data_row)
        return data, name_col, value_col
    return [], 0, 0


def parse_financial_workbook(path: Path) -> dict[str, dict[str, object]]:
    """Return trust code -> YTD variance, plan, actual and turnover from a finance report."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    records: dict[str, dict[str, object]] = {}
    for sheet_name in REGIONAL_SHEETS:
        if sheet_name not in workbook.sheetnames:
            continue
        rows = list(workbook[sheet_name].iter_rows(values_only=True))
        table_rows, name_col, var_col = _first_table_rows(rows, "Var % of turnover")
        if not table_rows:
            continue
        # Locate the other columns in the same header row.
        header_row = next(
            row for row in rows
            if row and any(isinstance(cell, str) and "Var % of turnover" in cell for cell in row)
        )
        plan_col = next((j for j, c in enumerate(header_row) if isinstance(c, str) and "YTD Plan Inc DSF" in c), None)
        actual_col = next((j for j, c in enumerate(header_row) if isinstance(c, str) and "YTD Actual Inc DSF" in c), None)
        ytd_var_col = next((j for j, c in enumerate(header_row) if isinstance(c, str) and "YTD Var" in c), None)
        turnover_col = next((j for j, c in enumerate(header_row) if isinstance(c, str) and "Turnover/Allocation" in c), None)
        for row in table_rows:
            code = str(row[name_col - 1]).strip()
            var = row[var_col]
            if not isinstance(var, (int, float)):
                continue
            record: dict[str, object] = {
                "var_pct": float(var) * 100.0,
                "plan": row[plan_col] if plan_col is not None and len(row) > plan_col else None,
                "actual": row[actual_col] if actual_col is not None and len(row) > actual_col else None,
                "ytd_var": row[ytd_var_col] if ytd_var_col is not None and len(row) > ytd_var_col else None,
                "turnover": row[turnover_col] if turnover_col is not None and len(row) > turnover_col else None,
            }
            records[code] = record
    workbook.close()
    return records


def derive_batch(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    del tidy_dir, cache_dir
    from . import nof_derivation as nd

    out_dir = Path(out_dir)
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []

    # ---- OF0077 intermediate care -------------------------------------
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") == "OF0077":
            groups[str(row.get("period") or "")].append(row)
    definition = BATCH_DEFINITIONS["OF0077"]
    for quarter_label, pub_group in sorted(groups.items()):
        description = str(definitions.get("OF0077", {}).get("Description") or "")
        reporting_date = str((pub_group[0].get("dims") or {}).get("Reporting_date") or "")
        files = INTERMEDIATE_FILES.get(quarter_label, [])
        denominator_sum = 0.0
        numerator_sum = 0.0
        days_total = 0.0
        totals: dict[str, dict[str, float]] = {}
        source_urls: list[str] = []
        source_shas: list[str] = []
        fetched_at = ""
        if files:
            for filename in files:
                path = out_dir / INTERMEDIATE_SUBDIR / filename
                if not path.exists():
                    continue
                meta = _load_source_meta(path)
                source_urls.append(str(meta.get("direct_url") or ""))
                source_shas.append(hashlib.sha256(path.read_bytes()).hexdigest())
                if not fetched_at:
                    fetched_at = str(meta.get("fetched_at") or "")
                file_totals = parse_intermediate_table10(path)
                for code, bucket in file_totals.items():
                    current = totals.setdefault(code, {"numerator": 0.0, "denominator": 0.0, "days": 0.0})
                    current["numerator"] += bucket["numerator"]
                    current["denominator"] += bucket["denominator"]
                    current["days"] += bucket["days"]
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
            "input_files": files,
        }
        if not totals:
            stats["gap"] = "No intermediate care Table 10 provider rows found for " + quarter_label + "."
            gaps.append({"metric_id": "OF0077", **stats})
            metric_periods.setdefault("OF0077", {})[quarter_label] = stats
            continue
        diffs: list[float] = []
        missing: list[str] = []
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            bucket = totals.get(code)
            if not bucket or float(bucket["denominator"]) <= 0 or pub_value is None:
                missing.append(code)
                continue
            numerator = float(bucket["numerator"])
            denominator = float(bucket["denominator"])
            value = numerator / denominator * 100.0
            numerator_sum += numerator
            denominator_sum += denominator
            days_total += float(bucket["days"])
            org_name = str(pub.get("org_name") or "")
            dims = {
                "reporting_date": reporting_date,
                "numerator_total_patients_without_criteria": round(numerator, 4),
                "denominator_total_occupied_beds": round(denominator, 4),
                "days_reported": int(round(float(bucket["days"]))),
                "source_urls": [url for url in source_urls if url],
                "source_file_sha256s": source_shas,
                "input_basis": "sum of daily provider counts across the quarter from revised monthly Table 10 files",
            }
            derived_rows.append(nd._nof_derived_row(
                metric_id="OF0077",
                definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code, org_name=org_name, value=value, dimensions=dims,
                source_url=source_urls[0] if source_urls else "", sha256=source_shas[0] if source_shas else "",
                fetched_at=fetched_at,
            ))
            comparison = nd._comparison_row(
                metric_id="OF0077", description=description, quarter_label=quarter_label,
                reporting_date=reporting_date, org_code=code, org_name=org_name,
                published_value=float(pub_value), derived_value=value,  # type: ignore[arg-type]
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]), round_dp=2,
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
        metric_periods.setdefault("OF0077", {})[quarter_label] = stats

    # ---- OF0081 variance to plan -------------------------------------
    activity = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") == "OF0081":
            activity[str(row.get("period") or "")].append(row)
    definition = BATCH_DEFINITIONS["OF0081"]
    for quarter_label, pub_group in sorted(activity.items()):
        description = str(definitions.get("OF0081", {}).get("Description") or "")
        reporting_date = str((pub_group[0].get("dims") or {}).get("Reporting_date") or "")
        entry = FINANCE_FILES.get(quarter_label)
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
        if entry is None:
            stats["gap"] = (
                "No downloadable 2025/26 financial performance workbook: NHS England "
                "published 2025/26 quarterly reports as HTML long-read pages with variance "
                "percentages rounded to one decimal place; those values cannot reproduce "
                "the two-decimal published NOF values."
            )
            gaps.append({"metric_id": "OF0081", **stats})
            metric_periods.setdefault("OF0081", {})[quarter_label] = stats
            continue
        filename, expected_reporting_date = entry
        path = out_dir / FINANCE_SUBDIR / filename
        if not path.exists():
            stats["gap"] = "Financial performance workbook is missing: " + filename
            gaps.append({"metric_id": "OF0081", **stats})
            metric_periods.setdefault("OF0081", {})[quarter_label] = stats
            continue
        meta = _load_source_meta(path)
        url = str(meta.get("direct_url") or "")
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        fetched_at = str(meta.get("fetched_at") or "")
        records = parse_financial_workbook(path)
        diffs = []
        missing = []
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            record = records.get(code)
            if not record or pub_value is None:
                missing.append(code)
                continue
            value = float(record["var_pct"])
            org_name = str(pub.get("org_name") or "")
            dims = {
                "reporting_date": reporting_date,
                "report_reporting_date": expected_reporting_date,
                "ytd_plan_inc_dsf_gbp_m": record.get("plan"),
                "ytd_actual_inc_dsf_gbp_m": record.get("actual"),
                "ytd_var_gbp_m": record.get("ytd_var"),
                "ytd_turnover_gbp_m": record.get("turnover"),
                "source_urls": [url] if url else [],
                "source_file_sha256s": [sha],
            }
            derived_rows.append(nd._nof_derived_row(
                metric_id="OF0081",
                definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code, org_name=org_name, value=value, dimensions=dims,
                source_url=url, sha256=sha, fetched_at=fetched_at,
            ))
            comparison = nd._comparison_row(
                metric_id="OF0081", description=description, quarter_label=quarter_label,
                reporting_date=reporting_date, org_code=code, org_name=org_name,
                published_value=float(pub_value), derived_value=value,  # type: ignore[arg-type]
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]), round_dp=2,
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
        metric_periods.setdefault("OF0081", {})[quarter_label] = stats

    return derived_rows, comparisons, metric_periods, gaps
