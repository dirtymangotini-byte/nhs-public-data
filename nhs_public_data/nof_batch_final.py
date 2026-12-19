"""Final NOF derivations: NETS 2025, CQC survey scores and combined finance.

Inputs are original public files held under
``data/raw/nof-inputs/batch-final`` with URL/SHA-256 sidecars:

* OF0102: trust-level NETS 2025 Overall Experience export from the public
  Power BI report (exported 2026-12-19; report URL and SHA-256 recorded).
* OF1035 / OF1069: CQC/NHS Surveys trust benchmark ODS files, using the
  published CQC band -> NOF 1-4 mapping from the technical specification.
  OF1035 uses the published North London merger alias G6V2S -> predecessor
  (TAF/RRP, both band 4) for the 2024 community mental health survey.
* OF1080 (2025/26): 4x4 combined finance grid from the public 2025/26
  Oversight Framework scoring code and technical specification image, applied
  to the published individual scores OF1079/OF1081.

The published NOF value for each derived metric is loaded only for comparison.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

RAW_DIR = Path("raw") / "nof-inputs" / "batch-final"
SOURCE_DATASET = "nof-inputs/batch-final"
SOURCE_DATASET_NAME = (
    "Public Power BI NETS export, CQC/NHS Surveys benchmark ODS files, and "
    "published NHS England 2025/26 combined finance scoring grid"
)

REPO_URL = "https://github.com/nhsengland/Oversight-Framework"
REPO_COMMIT = "d0d6612dd000b9db9fb4263cc9f0e79f1f8840da"
GRID_CODE_URL = f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py"
GRID_IMAGE_URL = "https://www.england.nhs.uk/wp-content/uploads/2025/09/scoring-methodology.png"

NETS_CSV = "nets_2025_overall_experience_export_2026-12-19.csv"
NETS_REPORT_URL = (
    "https://app.powerbi.com/view?r=eyJrIjoiMWZmYjNiYTQtNTQ2OS00YzlhLWIxYWEt"
    "OWVkYmY4ZTM3MTM2IiwidCI6IjM3YzM1NGIyLTg1YjAtNDdmNS1iMjIyLTA3YjQ4ZDc3NGVlMyJ9"
)
AIP23_URL = "https://nhssurveys.org/wp-content/surveys/02-adults-inpatients/04-analysis-reporting/2023/Trust%20level%20benchmark%20data_V3.ods"
AIP24_URL = "https://cqc.org.uk/sites/default/files/2025-09/20250909_aip24_Benchmark_TrustLevel.ods"
CMH24_URL = "https://nhssurveys.org/wp-content/surveys/05-community-mental-health/04-analysis-reporting/2024/Benchmark%20data_Trust.ods"
CMH25_URL = "https://nhssurveys.org/wp-content/surveys/99-data-library/05-community-mental-health/2025/Benchmark%20data_Trust.ods"

CQC_SURVEYS: dict[str, dict[str, dict[str, str]]] = {
    "OF1069": {
        "2023": {
            "file": "aip2023_trust.ods",
            "sheet": "IP23_trustcode_scores",
            "code_col": "trustcode",
            "band_col": "bandS11",
            "url": AIP23_URL,
            "survey": "Adult Inpatient Survey 2023 trust benchmark",
        },
        "2024": {
            "file": "aip2024_trust.ods",
            "sheet": "IP24_trust_results",
            "code_col": "trust_code",
            "band_col": "s12_band",
            "url": AIP24_URL,
            "survey": "Adult Inpatient Survey 2024 trust benchmark",
        },
    },
    "OF1035": {
        "2024": {
            "file": "cmh2024_trust.ods",
            "sheet": "CMH24_trust_results",
            "code_col": "trust_code",
            "band_col": "s12_band",
            "url": CMH24_URL,
            "survey": "Community Mental Health Survey 2024 trust benchmark",
        },
        "2025": {
            "file": "cmh2025_trust.ods",
            "sheet": "CMH25_trust_results",
            "code_col": "trust_code",
            "band_col": "S11_band",
            "url": CMH25_URL,
            "survey": "Community Mental Health Survey 2025 trust benchmark",
        },
    },
}

# Published CQC band -> NOF 1-4 translation (technical specification 2025/26):
# 1/2 = worse or much worse -> 4; 3 = somewhat worse -> 3;
# 4/5 = about the same or somewhat better -> 2; 6/7 = better or much better -> 1.
BAND_TO_SCORE = {1: 4.0, 2: 4.0, 3: 3.0, 4: 2.0, 5: 2.0, 6: 1.0, 7: 1.0}
# Published North London merger alias: G6V2S is listed in the 2025 survey but
# the 2024 survey lists its predecessor trusts TAF and RRP separately.
CQC_ALIASES = {"OF1035": {"2024": {"G6V2S": ("TAF", "RRP")}}}

# rows = OF1081 YTD variance score, columns = OF1079 planned surplus/deficit score
COMBINED_FINANCE_GRID = (
    (1, 2, 2, 2),
    (1, 2, 3, 3),
    (2, 3, 3, 4),
    (3, 4, 4, 4),
)

BASE = {
    "source_dataset": SOURCE_DATASET,
    "source_dataset_name": SOURCE_DATASET_NAME,
    "tolerance": 0.01,
}

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF0102": {
        **BASE,
        "formula": (
            "Trust-level 2025 National Education and Training Survey Overall Experience "
            "sub-score exported from the public NETS Power BI report (public querydata "
            "API with the report page filters and named organisation exclusions). "
            "Values are on the published 0-100 percentage scale and are rounded to 2dp "
            "only for comparison."
        ),
        "numerator": "NETS 2025 respondent mean Overall Experience score, trust level",
        "denominator": "Respondents answering the Overall Experience indicator",
        "unit": "percent",
        "period_mapping": (
            "Published 2026/27 Q1 and Q2 NOF rows both use the 2025 NETS survey "
            "(Reporting_date 2025); the same 2026-04-23-refreshed public report export "
            "is used for both quarters."
        ),
        "rule_source_url": NETS_REPORT_URL,
        "tolerance_note": "Published NOF values are 2dp percentages; tolerance is 0.01 percentage points.",
    },
    "OF1035": {
        **BASE,
        "formula": (
            "CQC Community Mental Health Survey trust-level S12 (2024) / S11 (2025) "
            "Overall Experience band translated to the published NOF 1-4 score: bands "
            "1-2 -> 4, band 3 -> 3, bands 4-5 -> 2, bands 6-7 -> 1. The 2024 survey "
            "uses the published North London merger alias G6V2S -> predecessor TAF/RRP "
            "(both band 4 -> score 2)."
        ),
        "numerator": "CQC community mental health survey trust Overall Experience band",
        "denominator": "Not applicable (banded survey score)",
        "unit": "score",
        "period_mapping": (
            "2025/26 Q1-Q3 NOF rows use Reporting_date 2024 -> Community Mental Health "
            "Survey 2024 trust benchmark sheet CMH24_trust_results (s12_band); "
            "2025/26 Q4 uses Reporting_date 2025 -> Community Mental Health Survey 2025 "
            "trust benchmark sheet CMH25_trust_results (S11_band)."
        ),
        "rule_source_url": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
        "tolerance_note": "Integer NOF 1-4 score; exact match required (tolerance 0.01).",
    },
    "OF1069": {
        **BASE,
        "formula": (
            "CQC Adult Inpatient Survey trust-level S11 (2023) / S12 (2024) Overall "
            "Experience band translated to the published NOF 1-4 score: bands 1-2 -> 4, "
            "band 3 -> 3, bands 4-5 -> 2, bands 6-7 -> 1."
        ),
        "numerator": "CQC adult inpatient survey trust Overall Experience band",
        "denominator": "Not applicable (banded survey score)",
        "unit": "score",
        "period_mapping": (
            "2025/26 Q1 NOF rows use Reporting_date 2023 -> Adult Inpatient Survey 2023 "
            "trust benchmark sheet IP23_trustcode_scores (bandS11); 2025/26 Q2-Q4 use "
            "Reporting_date 2024 -> Adult Inpatient Survey 2024 trust benchmark sheet "
            "IP24_trust_results (s12_band)."
        ),
        "rule_source_url": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
        "tolerance_note": "Integer NOF 1-4 score; exact match required (tolerance 0.01).",
    },
    "OF1080": {
        **BASE,
        "formula": (
            "Combined finance score from the published 2025/26 4x4 grid: rows are the "
            "published OF1081 YTD variance score (1 on plan, 2 <0.5% variance, 3 0.5-1%, "
            "4 >1%) and columns are the published OF1079 planned surplus/deficit score "
            "(1-4). Grid rows: 1,2,2,2 / 1,2,3,3 / 2,3,3,4 / 3,4,4,4. Matches "
            "create_combined_finance_score in the public Oversight Framework scoring code."
        ),
        "numerator": "Published individual NOF scores OF1079 and OF1081",
        "denominator": "Not applicable (4x4 published scoring grid)",
        "unit": "score",
        "period_mapping": (
            "Published 2025/26 quarters Q1-Q4. Inputs are the published individual scores "
            "OF1079 and OF1081 for the same trust and quarter; the published OF1080 row is "
            "loaded only for comparison."
        ),
        "rule_source_url": GRID_CODE_URL,
        "tolerance_note": "Integer NOF 1-4 score; exact match required (tolerance 0.01).",
    },
}


def _row_dims(row: dict[str, object]) -> dict[str, object]:
    dims = row.get("dims")
    if isinstance(dims, dict):
        return dims
    raw = row.get("dimensions")
    if isinstance(raw, str) and raw:
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_sidecar(path: Path) -> dict[str, object]:
    sidecar = Path(str(path) + ".source.json")
    if sidecar.exists():
        try:
            return json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    return {}


def _index_published(
    published_rows: list[dict[str, object]],
) -> dict[str, dict[str, dict[str, dict[str, object]]]]:
    by: dict[str, dict[str, dict[str, dict[str, object]]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for row in published_rows:
        period = str(row.get("period") or "")
        metric = str(row.get("metric") or row.get("metric_id") or "")
        code = str(row.get("org_code") or "")
        if not period or not metric or not code or row.get("value") is None:
            continue
        by[period][metric][code] = row
    return by


def _parse_ods_sheet(path: Path, sheet_name: str) -> list[list[str]]:
    table_ns = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    text_ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml")
    marker = ('table:name="' + sheet_name + '"').encode()
    pos = content.find(marker)
    if pos < 0:
        return []
    start = content.rfind(b"<table:table ", 0, pos)
    end = content.find(b"</table:table>", start)
    if start < 0 or end < 0:
        return []
    fragment = content[start:end + len(b"</table:table>")]
    root_start = content.find(b"<office:document-content")
    root_end = content.find(b">", root_start) + 1
    namespaces = re.findall(rb'xmlns:([A-Za-z0-9_-]+)="([^"]+)"', content[root_start:root_end])
    wrapper = (
        b"<root "
        + b" ".join(b"xmlns:" + prefix + b'="' + uri + b'"' for prefix, uri in namespaces)
        + b">"
        + fragment
        + b"</root>"
    )
    root = ET.fromstring(wrapper)
    rows: list[list[str]] = []
    for table_row in root.iter(f"{{{table_ns}}}table-row"):
        cells: list[str] = []
        for cell in table_row.findall(f"{{{table_ns}}}table-cell"):
            value = "\n".join(
                "".join(paragraph.itertext())
                for paragraph in cell.findall(f"{{{text_ns}}}p")
            )
            repeat = int(cell.get(f"{{{table_ns}}}number-columns-repeated") or 1)
            cells.extend([value] * min(repeat, 1000))
        rows.append(cells)
    return rows


def _read_cqc_scores(
    path: Path,
    sheet: str,
    code_col: str,
    band_col: str,
    aliases: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, dict[str, object]]:
    rows = _parse_ods_sheet(path, sheet)
    if not rows:
        return {}
    header = rows[0]
    if code_col not in header or band_col not in header:
        return {}
    code_i = header.index(code_col)
    band_i = header.index(band_col)
    name_i = next(
        (i for i, name in enumerate(header) if name.lower().startswith("trust") and "name" in name.lower()),
        None,
    )
    scores: dict[str, dict[str, object]] = {}
    for row in rows[1:]:
        if len(row) <= max(code_i, band_i):
            continue
        code = row[code_i].strip()
        raw_band = row[band_i].strip()
        if not code or not raw_band:
            continue
        try:
            band = int(float(raw_band))
        except ValueError:
            continue
        score = BAND_TO_SCORE.get(band)
        if score is None:
            continue
        scores[code] = {
            "score": score,
            "band": band,
            "name": row[name_i].strip() if name_i is not None and len(row) > name_i else "",
        }
    for target, predecessors in (aliases or {}).items():
        if target in scores:
            continue
        for pred in predecessors:
            if pred in scores:
                scores[target] = {**scores[pred], "alias_predecessor": pred}
                break
    return scores


def _stats_template(period: str, reporting_date: str, pub_rows: dict[str, dict[str, object]], input_basis: str, tolerance: float) -> dict[str, object]:
    return {
        "quarter": period,
        "reporting_date": reporting_date,
        "published_rows": len(pub_rows),
        "derived_rows": 0,
        "compared": 0,
        "matched": 0,
        "rule_not_published_rows": 0,
        "match_rate": None,
        "max_abs_diff": None,
        "tolerance": tolerance,
        "input_basis": input_basis,
    }


def _emit(
    *,
    nd: object,
    out_rows: list[dict[str, object]],
    out_comps: list[dict[str, object]],
    periods: dict[str, dict[str, object]],
    metric_id: str,
    period: str,
    reporting_date: str,
    pub_rows: dict[str, dict[str, object]],
    values: dict[str, dict[str, object]],
    definition: dict[str, object],
    description: str,
    input_basis: str,
    source_url: str,
    sha256: str,
    fetched_at: str,
    extra_dims: dict[str, object] | None = None,
    round_dp: int = 2,
) -> None:
    stats = _stats_template(period, reporting_date, pub_rows, input_basis, float(definition["tolerance"]))
    diffs: list[float] = []
    missing = 0
    unit = str(definition.get("unit") or "")
    for code in sorted(values):
        record = values[code]
        value = float(record["score"])
        dims = {
            "nof_reporting_date": reporting_date,
            "input_basis": input_basis,
            "formula_source_url": definition.get("rule_source_url", ""),
            "derived_definition": (
                "Derived from the original public source file or published individual "
                "NOF component scores; published metric value loaded only for comparison."
            ),
            "source_urls": [source_url],
            "source_file_sha256s": [sha256],
        }
        if record.get("band") is not None:
            dims["cqc_band"] = record["band"]
            dims["cqc_band_mapping"] = "1-2->4; 3->3; 4-5->2; 6-7->1"
        if record.get("alias_predecessor"):
            dims["predecessor_alias"] = f"{code} -> {record['alias_predecessor']}"
        if record.get("input_metrics"):
            dims["input_metrics"] = record["input_metrics"]
        if extra_dims:
            dims.update(extra_dims)
        org_name = str(record.get("name") or (pub_rows.get(code) or {}).get("org_name") or "")
        out_rows.append(
            nd._nof_derived_row(  # type: ignore[attr-defined]
                metric_id=metric_id,
                definition={**definition, "Description": description},
                quarter={"period": period, "reporting_date": reporting_date},
                org_code=code,
                org_name=org_name,
                value=value,
                dimensions=dims,
                source_url=source_url,
                sha256=sha256,
                fetched_at=fetched_at,
            )
        )
        stats["derived_rows"] = int(stats["derived_rows"]) + 1
    for code, pub in sorted(pub_rows.items()):
        pub_value = pub.get("value")
        if code not in values or pub_value is None:
            missing += 1
            continue
        derived_value = float(values[code]["score"])
        comparison = nd._comparison_row(  # type: ignore[attr-defined]
            metric_id=metric_id,
            description=description,
            quarter_label=period,
            reporting_date=reporting_date,
            org_code=code,
            org_name=str(pub.get("org_name") or ""),
            published_value=float(pub_value),  # type: ignore[arg-type]
            derived_value=derived_value,
            tolerance=float(definition["tolerance"]),
            source_dataset=str(definition["source_dataset"]),
            round_dp=round_dp,
        )
        out_comps.append(comparison)
        diffs.append(float(comparison["abs_diff"]))
        stats["compared"] = int(stats["compared"]) + 1
        if comparison["matched"]:
            stats["matched"] = int(stats["matched"]) + 1
    if stats["compared"]:
        stats["match_rate"] = int(stats["matched"]) / int(stats["compared"])
    if diffs:
        stats["max_abs_diff"] = max(diffs)
    if missing:
        stats["missing_input_trusts"] = missing
    periods.setdefault(metric_id, {})[period] = stats


def _description(definitions: dict[str, dict[str, object]], metric_id: str, pub_rows: dict[str, dict[str, object]]) -> str:
    first = next(iter(pub_rows.values()), {})
    return str(
        definitions.get(metric_id, {}).get("Description", "")
        or _row_dims(first).get("Metric_description", "")
        or ""
    )


def _reporting_date(pub_rows: dict[str, dict[str, object]]) -> str:
    for row in pub_rows.values():
        value = str(_row_dims(row).get("Reporting_date") or "")
        if value:
            return value
    return ""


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
    del tidy_dir
    from . import nof_derivation as nd

    raw_root = Path(out_dir) / RAW_DIR
    by_period = _index_published(published_rows)
    out_rows: list[dict[str, object]] = []
    out_comps: list[dict[str, object]] = []
    periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []

    # ---- OF0102 NETS export ------------------------------------------------
    nets_path = raw_root / "nets" / NETS_CSV
    nets_meta = _read_sidecar(nets_path)
    nets_scores: dict[str, dict[str, object]] = {}
    if nets_path.exists():
        with nets_path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                code = str(row.get("org_code") or "").strip()
                raw_value = str(row.get("overall_experience") or "").strip()
                if not code or not raw_value:
                    continue
                try:
                    score = float(raw_value)
                except ValueError:
                    continue
                nets_scores[code] = {
                    "score": score,
                    "name": str(row.get("organisation") or "").strip(),
                }
    nets_sha = _sha256_file(nets_path) if nets_path.exists() else ""
    nets_fetched = str(
        nets_meta.get("export_response_timestamp")
        or nets_meta.get("fetched_at")
        or "2026-12-19T22:51:31.771Z"
    )
    nets_scope: set[str] = set()
    for period_data in by_period.values():
        nets_scope.update((period_data.get("OF0102") or {}).keys())
    for period in sorted(by_period):
        pub_rows = by_period[period].get("OF0102") or {}
        if not pub_rows:
            continue
        if not nets_scores:
            gaps.append({
                "metric_id": "OF0102",
                "reason": "NETS 2025 public Power BI export CSV is missing from nof-inputs.",
                "missing": "NETS export CSV",
                "date_checked": "2026-12-19",
            })
            continue
        values = {code: nets_scores[code] for code in sorted(nets_scope) if code in nets_scores}
        reporting_date = _reporting_date(pub_rows) or "2025"
        basis = (
            "trust-level 2025 NETS Overall Experience exported from the public Power BI "
            "report on 2026-12-19 (same export for Q1 and Q2); published OF0102 row used "
            "only for comparison"
        )
        _emit(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            metric_id="OF0102",
            period=period,
            reporting_date=reporting_date,
            pub_rows=pub_rows,
            values=values,
            definition=BATCH_DEFINITIONS["OF0102"],
            description=_description(definitions, "OF0102", pub_rows),
            input_basis=basis,
            source_url=NETS_REPORT_URL,
            sha256=nets_sha,
            fetched_at=nets_fetched,
            extra_dims={
                "report_url": NETS_REPORT_URL,
                "api_endpoint": str(nets_meta.get("api_endpoint") or ""),
                "export_date": "2026-12-19",
                "export_timestamp": nets_fetched,
                "report_refresh": str(nets_meta.get("model_last_refresh") or "2026-04-23T12:14:40.037Z"),
                "raw_query_sha256": str(nets_meta.get("raw_query_sha256") or ""),
                "excluded_orgs_sha256": str(nets_meta.get("excluded_orgs_sha256") or ""),
            },
            round_dp=2,
        )

    # ---- OF1035 and OF1069 CQC survey benchmark ODS ------------------------
    loaded_scores: dict[tuple[str, str], dict[str, dict[str, object]]] = {}
    for metric_id in ("OF1035", "OF1069"):
        surveys = CQC_SURVEYS[metric_id]
        for period in sorted(by_period):
            pub_rows = by_period[period].get(metric_id) or {}
            if not pub_rows:
                continue
            reporting_date = _reporting_date(pub_rows)
            spec = surveys.get(reporting_date)
            if spec is None:
                gaps.append({
                    "metric_id": metric_id,
                    "reason": f"No CQC survey mapping for reporting date {reporting_date or 'unknown'}.",
                    "missing": "CQC survey benchmark file mapping",
                    "date_checked": "2026-12-19",
                })
                continue
            survey_path = raw_root / "cqc-surveys" / spec["file"]
            if not survey_path.exists():
                gaps.append({
                    "metric_id": metric_id,
                    "reason": "CQC survey benchmark file missing: " + spec["file"],
                    "missing": spec["file"],
                    "date_checked": "2026-12-19",
                })
                continue
            cache_key = (survey_path.name, str(spec["band_col"]))
            if cache_key not in loaded_scores:
                aliases = CQC_ALIASES.get(metric_id, {}).get(reporting_date)
                loaded_scores[cache_key] = _read_cqc_scores(
                    survey_path,
                    spec["sheet"],
                    spec["code_col"],
                    spec["band_col"],
                    aliases=aliases,
                )
            values = loaded_scores[cache_key]
            meta = _read_sidecar(survey_path)
            sha = _sha256_file(survey_path)
            fetched = str(meta.get("fetched_at") or "2026-12-19T22:45:00Z")
            source_url = str(meta.get("url") or spec["url"])
            basis = (
                f"{spec['survey']} sheet {spec['sheet']} column {spec['band_col']} "
                "(published CQC band -> NOF 1-4 mapping); published NOF row used only for comparison"
            )
            extra_dims: dict[str, object] = {
                "survey_file": spec["file"],
                "survey_sheet": spec["sheet"],
                "survey_band_column": spec["band_col"],
                "survey_reporting_year": reporting_date,
            }
            if metric_id == "OF1035" and reporting_date == "2024":
                extra_dims["predecessor_alias_note"] = (
                    "G6V2S -> TAF/RRP (published North London merger; both predecessor bands 4 -> score 2)"
                )
            _emit(
                nd=nd,
                out_rows=out_rows,
                out_comps=out_comps,
                periods=periods,
                metric_id=metric_id,
                period=period,
                reporting_date=reporting_date,
                pub_rows=pub_rows,
                values=values,
                definition=BATCH_DEFINITIONS[metric_id],
                description=_description(definitions, metric_id, pub_rows),
                input_basis=basis,
                source_url=source_url,
                sha256=sha,
                fetched_at=fetched,
                extra_dims=extra_dims,
                round_dp=2,
            )

    # ---- OF1080 combined finance grid --------------------------------------
    grid_path = raw_root / "scoring-grid" / "scoring-methodology.png"
    grid_sha = _sha256_file(grid_path) if grid_path.exists() else ""
    grid_meta = _read_sidecar(grid_path)
    grid_fetched = str(grid_meta.get("fetched_at") or "2026-12-19T22:45:00Z")
    grid_url = str(grid_meta.get("url") or GRID_IMAGE_URL)
    for period in sorted(by_period):
        if not period.startswith("2025-26 "):
            continue
        period_data = by_period[period]
        pub_rows = period_data.get("OF1080") or {}
        if not pub_rows:
            continue
        rows_1079 = period_data.get("OF1079") or {}
        rows_1081 = period_data.get("OF1081") or {}
        values: dict[str, dict[str, object]] = {}
        for code in sorted(set(rows_1079) & set(rows_1081)):
            try:
                planned = int(round(float(rows_1079[code].get("value"))))  # type: ignore[arg-type]
                variance = int(round(float(rows_1081[code].get("value"))))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            if not 1 <= planned <= 4 or not 1 <= variance <= 4:
                continue
            values[code] = {
                "score": float(COMBINED_FINANCE_GRID[variance - 1][planned - 1]),
                "name": str((pub_rows.get(code) or {}).get("org_name") or ""),
                "input_metrics": "OF1079;OF1081",
                "planned_score": planned,
                "variance_score": variance,
            }
        if not values:
            continue
        reporting_date = _reporting_date(pub_rows)
        basis = (
            "published individual NOF scores OF1079 (planned surplus/deficit) and OF1081 "
            "(YTD variance) from the NHSE NOF trust CSV; 4x4 grid from the public 2025/26 "
            "scoring code and technical specification image; published OF1080 row used only "
            "for comparison"
        )
        _emit(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            metric_id="OF1080",
            period=period,
            reporting_date=reporting_date,
            pub_rows=pub_rows,
            values=values,
            definition=BATCH_DEFINITIONS["OF1080"],
            description=_description(definitions, "OF1080", pub_rows),
            input_basis=basis,
            source_url=grid_url,
            sha256=grid_sha,
            fetched_at=grid_fetched,
            extra_dims={
                "grid_rows": "OF1081 YTD variance score 1-4",
                "grid_columns": "OF1079 planned surplus/deficit score 1-4",
                "grid_values": "1,2,2,2 / 1,2,3,3 / 2,3,3,4 / 3,4,4,4",
                "grid_image_url": grid_url,
                "grid_code_url": GRID_CODE_URL,
            },
            round_dp=2,
        )

    return out_rows, out_comps, periods, gaps
