"""Remaining NOF derivations: CQC safe inspection score (OF1067).

Only OF1067 is built from original public CQC files. The CQC monthly Care
directory with ratings ODS snapshots are held under
``data/raw/nof-inputs/batch-remaining/cqc-ratings`` with URL/SHA-256 sidecars.
Metrics whose public input or rule is genuinely not available are recorded in
``UNRESOLVED_METRICS``; they are not built or proxied.
"""

from __future__ import annotations

import re
import zipfile
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

RAW_SUBDIR = Path("raw") / "nof-inputs" / "batch-remaining" / "cqc-ratings"
Q1_FILE = "01_July_2025_Latest_ratings.ods"
Q2_Q4_FILE = "01_December_2025_Latest_ratings.ods"

SNAPSHOT_URLS = {
    Q1_FILE: "https://www.cqc.org.uk/sites/default/files/2025-07/01_July_2025_Latest_ratings.ods",
    Q2_Q4_FILE: "https://www.cqc.org.uk/sites/default/files/2025-12/01_December_2025_Latest_ratings.ods",
}
SNAPSHOT_DATES = {Q1_FILE: "2025-07-01", Q2_Q4_FILE: "2025-12-01"}

RATING_SCORES = {
    "Outstanding": 1.0,
    "Good": 2.0,
    "Requires improvement": 3.0,
    "Inadequate": 4.0,
}

# Quarter -> (snapshot file, earliest rating publication date, latest date or None)
PERIOD_RULES = {
    "2025-26 Q1": (Q1_FILE, "2023-08-01", None),
    "2025-26 Q2": (Q2_Q4_FILE, "2023-09-01", None),
    "2025-26 Q3": (Q2_Q4_FILE, "2024-02-13", "2026-02-12"),
    "2025-26 Q4": (Q2_Q4_FILE, "2024-05-01", None),
}

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {
    "OF1067": {
        "formula": (
            "Provider-level CQC Safe domain rating from the monthly Care directory "
            "with ratings, translated to a score: Outstanding = 1, Good = 2, "
            "Requires improvement = 3, Inadequate = 4. Only providers with a rating "
            "whose publication date falls in the reporting-date window are included."
        ),
        "numerator": (
            "CQC provider Safe rating (Report Type=Provider, Service/Population Group=Overall) "
            "translated to 1-4"
        ),
        "denominator": "Not applicable (rating score)",
        "unit": "score",
        "source_dataset": "nof-inputs/batch-remaining/cqc-ratings",
        "source_dataset_name": "Care Quality Commission Care directory with ratings (monthly snapshots)",
        "tolerance": 0.01,
        "tolerance_note": "Scores are exact whole numbers; match tolerance is 0.01 score points.",
        "period_mapping": (
            "2025/26 Q1 (reporting date 'Latest published if awarded post August 2023') "
            "-> 01 July 2025 CQC snapshot, publication date >= 2023-08-01; "
            "2025/26 Q2 ('post September 2023') -> 01 December 2025 snapshot, >= 2023-09-01; "
            "2025/26 Q3 ('between 13 Feb 24 and 12 Feb 26') -> 01 December 2025 snapshot, "
            "2024-02-13 to 2026-02-12; 2025/26 Q4 ('post April 2024') -> 01 December 2025 "
            "snapshot, >= 2024-05-01. Snapshot choices follow the published reporting-date "
            "windows and the CQC extracts that reproduce the published NOF rows."
        ),
    }
}

UNRESOLVED_METRICS: dict[str, dict[str, object]] = {
    "OF0060": {
        "publisher_pages_checked": [
            "https://digital.nhs.uk/data-and-information/data-collections-and-data-sets/data-collections/tobacco-dependence",
            "https://digital.nhs.uk/data-and-information/data-collections-and-data-sets/data-collections/tobacco-dependence/guidance/cohorts-and-reporting-periods",
            "https://digital.nhs.uk/services/data-services-for-commissioners/datasets/tobacco-dependence",
            "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "No public trust-level aggregate file was found. NHS England collects the "
            "Tobacco Dependence Programme patient-level/aggregate data through SDCS; "
            "the commissioner dataset page does not publish a downloadable trust file. "
            "The NOF CSV/dashboard publishes only the derived NOF value."
        ),
    },
    "OF0102": {
        "publisher_pages_checked": [
            "https://www.hee.nhs.uk/our-work/quality/national-education-training-survey-nets/nets-2025-reporting",
            "https://www.hee.nhs.uk/sites/default/files/2026-03/NETS%202025%20Reporting%20Tool%20Guidance%20_0.pptx",
            "https://app.powerbi.com/view?r=eyJrIjoiMWZmYjNiYTQtNTQ2OS00YzlhLWIxYWEtOWVkYmY4ZTM3MTM2IiwidCI6IjM3YzM1NGIyLTg1YjAtNDdmNS1iMjIyLTA3YjQ4ZDc3NGVlMyJ9",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "NETS 2025 is published only in the interactive Power BI reporting tool; the "
            "tool guide says downloadable Excel files are generated inside the reporting "
            "tool. The reporting page has no static CSV/XLSX download URL, and the public "
            "Power BI viewer does not expose an anonymous data-file endpoint without a "
            "session. No static publisher data file was found."
        ),
    },
    "OF2045": {
        "publisher_pages_checked": [
            "https://digital.nhs.uk/data-and-information/publications/statistical/compendium-emergency-readmissions/current",
            "https://www.england.nhs.uk/wp-content/uploads/2026/11/board-paper-item-4-integrated-performance-report-november-2026.pdf",
            "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "The NHS Digital emergency readmissions compendium (I02040/I00712) provider "
            "file is public and has a funnel-plot 'Banding' column (A1/A5/B1/B5/W), but "
            "NOF OF2045 publishes only a 1-4 comparative band score and the public mapping "
            "from compendium bands/rates to 1-4 is not published. A simple mapping "
            "B1/B5=1, W=2, A5=3, A1=4 disagrees with published NOF for 11 of 156 trusts "
            "(2024/25 file), and the 2026/27 technical metric specification is withheld. "
            "Mapping would require guessing the band rule, so it is not built."
        ),
    },
    "OF2097": {
        "publisher_pages_checked": [
            "https://www.england.nhs.uk/wp-content/uploads/2026/11/board-paper-item-4-integrated-performance-report-november-2026.pdf",
            "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "NHS England's November 2026 Integrated Performance Report states for "
            "'Breadth and depth of clinical audit outliers': 'No published data currently "
            "available.' No trust-level clinical audit outlier dataset or 2026/27 band "
            "thresholds were found public."
        ),
    },
    "OF2108": {
        "publisher_pages_checked": [
            "https://digital.nhs.uk/data-and-information/data-collections-and-data-sets/data-collections/temporary-staffing-data-collection",
            "https://www.england.nhs.uk/wp-content/uploads/2026/11/board-paper-item-4-integrated-performance-report-november-2026.pdf",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "The monthly Temporary Staffing Data Collection page describes an internal "
            "monthly collection; no public trust-level bank/agency spend dataset was "
            "found. The November 2026 Integrated Performance Report states for temporary "
            "staffing costs as a percentage of the total pay bill: 'No published data "
            "currently available.'"
        ),
    },
    "OF2207": {
        "publisher_pages_checked": [
            "https://digital.nhs.uk/data-and-information/data-collections-and-data-sets/data-collections/temporary-staffing-data-collection",
            "https://www.england.nhs.uk/wp-content/uploads/2026/11/board-paper-item-4-integrated-performance-report-november-2026.pdf",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "Temporary staffing bank score uses the same unpublished temporary staffing "
            "data collection. No public trust-level bank spend dataset or 2026/27 scoring "
            "bands were found; the November 2026 NHSE board report says no published data "
            "currently available."
        ),
    },
    "OF2208": {
        "publisher_pages_checked": [
            "https://digital.nhs.uk/data-and-information/data-collections-and-data-sets/data-collections/temporary-staffing-data-collection",
            "https://www.england.nhs.uk/wp-content/uploads/2026/11/board-paper-item-4-integrated-performance-report-november-2026.pdf",
        ],
        "date_checked": "2026-12-19",
        "missing": (
            "Temporary staffing agency score uses the same unpublished temporary staffing "
            "data collection. No public trust-level agency spend dataset or 2026/27 scoring "
            "bands were found; the November 2026 NHSE board report says no published data "
            "currently available."
        ),
    },
}


def _parse_date(text: str) -> str:
    value = str(text or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def _score_rating(rating: str) -> float | None:
    return RATING_SCORES.get(str(rating or "").strip())


def _select_ratings(
    records: dict[str, dict[str, object]],
    start_date: str,
    end_date: str | None = None,
) -> dict[str, dict[str, object]]:
    selected: dict[str, dict[str, object]] = {}
    for code, record in records.items():
        published_date = _parse_date(str(record.get("date") or ""))
        score = _score_rating(str(record.get("rating") or ""))
        if not code or score is None or not published_date:
            continue
        if published_date < start_date:
            continue
        if end_date is not None and published_date > end_date:
            continue
        selected[code] = {**record, "score": score, "date": published_date}
    return selected


def _parse_ods_providers(path: Path) -> list[list[str]]:
    """Read only the Providers sheet from a CQC ratings ODS file."""
    table_ns = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    text_ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml")
    marker = content.find(b'table:name="Providers"')
    if marker < 0:
        return []
    start = content.rfind(b"<table:table ", 0, marker)
    end = content.find(b"</table:table>", start)
    if start < 0 or end < 0:
        return []
    fragment = content[start:end + len(b"</table:table>")]
    root_start = content.find(b"<office:document-content")
    root_end = content.find(b">", root_start) + 1
    root_tag = content[root_start:root_end]
    namespaces = re.findall(rb'xmlns:([A-Za-z0-9_-]+)="([^"]+)"', root_tag)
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
            cells.extend([value] * min(repeat, 50))
        rows.append(cells)
    return rows


def _load_cqc_provider_safe(path: Path) -> dict[str, dict[str, object]]:
    rows = _parse_ods_providers(path)
    if not rows:
        return {}
    header = rows[0]
    index = {name: position for position, name in enumerate(header)}
    needed = (
        "Provider ID",
        "Provider ODS Code",
        "Provider Name",
        "Provider Type",
        "Service / Population Group",
        "Domain",
        "Latest Rating",
        "Publication Date",
        "Report Type",
    )
    if any(name not in index for name in needed):
        return {}
    records: dict[str, dict[str, object]] = {}
    for row in rows[1:]:
        if len(row) < len(header):
            row = row + [""] * (len(header) - len(row))
        if row[index["Report Type"]].strip() != "Provider":
            continue
        if row[index["Service / Population Group"]].strip() != "Overall":
            continue
        if row[index["Domain"]].strip() != "Safe":
            continue
        if row[index["Provider Type"]].strip() != "NHS Healthcare Organisation":
            continue
        code = row[index["Provider ODS Code"]].strip() or row[index["Provider ID"]].strip()
        if not code:
            continue
        records[code] = {
            "rating": row[index["Latest Rating"]].strip(),
            "date": _parse_date(row[index["Publication Date"]]),
            "name": row[index["Provider Name"]].strip(),
        }
    return records


def derive_batch(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    del tidy_dir, cache_dir
    from .http import sha256_file, utc_now
    from . import nof_derivation as nd

    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in published_rows:
        if str(row.get("metric") or "") != "OF1067":
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups.setdefault((str(row.get("period") or ""), reporting_date), []).append(row)
    if not groups:
        return derived_rows, comparisons, metric_periods, gaps

    definition = BATCH_DEFINITIONS["OF1067"]
    raw_dir = out_dir / RAW_SUBDIR
    loaded: dict[str, dict[str, dict[str, object]]] = {}
    for (quarter_label, reporting_date), pub_group in sorted(groups.items()):
        description = str(
            definitions.get("OF1067", {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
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
        rule = PERIOD_RULES.get(quarter_label)
        if rule is None:
            stats["gap"] = (
                "No CQC snapshot/filter mapping for reporting date "
                + (reporting_date or "unknown")
            )
            gaps.append({"metric_id": "OF1067", **stats})
            metric_periods.setdefault("OF1067", {})[quarter_label] = stats
            continue
        filename, start_date, end_date = rule
        path = raw_dir / filename
        url = SNAPSHOT_URLS[filename]
        if not path.exists():
            stats["gap"] = "CQC ratings snapshot missing from nof-inputs: " + filename
            gaps.append({"metric_id": "OF1067", **stats})
            metric_periods.setdefault("OF1067", {})[quarter_label] = stats
            continue
        if filename not in loaded:
            loaded[filename] = _load_cqc_provider_safe(path)
        selected = _select_ratings(loaded[filename], start_date, end_date)
        sha = sha256_file(path)
        fetched_at = utc_now()
        sidecar = Path(str(path) + ".source.json")
        if sidecar.exists():
            try:
                import json

                meta = json.loads(sidecar.read_text(encoding="utf-8"))
                fetched_at = str(meta.get("fetched_at") or fetched_at)
            except (OSError, ValueError):
                pass
        pub_by_code = {str(row.get("org_code") or ""): row for row in pub_group}
        diffs: list[float] = []
        missing: list[str] = []
        extra: list[str] = []
        for code, record in sorted(selected.items()):
            value = float(record["score"])
            pub = pub_by_code.get(code)
            if pub is None:
                extra.append(code)
                continue
            org_name = str(pub.get("org_name") or record.get("name") or "")
            dims = {
                "cqc_snapshot_date": SNAPSHOT_DATES[filename],
                "cqc_snapshot_file": filename,
                "cqc_safe_rating": str(record.get("rating") or ""),
                "cqc_rating_publication_date": str(record.get("date") or ""),
                "cqc_domain": "Safe",
                "cqc_service_population_group": "Overall",
                "cqc_report_type": "Provider",
                "cqc_rating_filter_start": start_date,
                "cqc_rating_filter_end": end_date or "",
                "source_urls": [url],
                "source_file_sha256s": [sha],
            }
            derived_rows.append(
                nd._nof_derived_row(
                    metric_id="OF1067",
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=value,
                    dimensions=dims,
                    source_url=url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            pub_value = pub.get("value")
            if pub_value is None:
                missing.append(code)
                continue
            comparison = nd._comparison_row(
                metric_id="OF1067",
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
        missing.extend(code for code in sorted(set(pub_by_code) - set(selected)))
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = len(set(missing))
            stats["missing_input_codes"] = sorted(set(missing))
        if extra:
            stats["derived_only_codes"] = extra
        metric_periods.setdefault("OF1067", {})[quarter_label] = stats

    extra_codes = sorted({
        code
        for stats in metric_periods.get("OF1067", {}).values()
        for code in (stats.get("derived_only_codes") or [])
    })
    if extra_codes:
        gaps.append({
            "metric_id": "OF1067",
            "reason": (
                "Q3 2025/26 selection from the 01 December 2025 CQC snapshot also includes "
                + ", ".join(extra_codes)
                + " because its rating publication date falls inside the published window; "
                "NOF Q3 does not publish a row for this trust. It is kept as an extra "
                "selected provider and is not compared or tuned."
            ),
        })
    return derived_rows, comparisons, metric_periods, gaps
