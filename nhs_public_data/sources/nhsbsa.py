"""NHS Business Services Authority (NHSBSA) open data via its CKAN API.

Packages are searched for prescription, dispensing, dental and ophthalmic open
data. For each statistical package the newest dated CSV resources are chosen,
with a per-file size guard so a giant archive cannot exhaust CI time.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from ..core import Collector
from ..http import FetchError
from ..normalize import RowContext, clean, process_file
from ..periods import parse_period
from .nhse import prefer_csv

API_BASE = "https://opendata.nhsbsa.net/api/3/action"
PACKAGE_LIST_URL = f"{API_BASE}/package_list"

# Curated packages chosen for health/statistical value and CSV availability.
PACKAGES = [
    "dispensing-practices-dispensing-data",
    "prescription-cost-analysis-pca-annual-statistics",
    "prescription-cost-analysis-pca-monthly-data",
    "prescription-data-dispensing-by-practice-and-drug",
    "prescribing-data-by-practice-and-drug",
    "general-practice-prescribing-data",
    "gp-practice-prescribing-data",
    "practice-list-and-prescribing-data",
    "prescription-services-contractor-data",
    "pharmacy-contractor-data",
    "dental-commissioning-data",
    "dental-contract-data",
    "dental-payments-data",
    "dental-statistics",
    "ophthalmic-commissioning-data",
    "ophthalmology-activity-data",
    "prescription-pricing-data",
    "drug-tariff-data",
    "dispensing-contractor-data",
    "dispensing-volume-data",
]

# Also search package names/notes for these words; anything matching is added
# to the curated list (deduplicated) during discovery.
SEARCH_TERMS = ("dispensing", "prescription", "prescribing", "dental", "ophthalmic")
DATE_IN_NAME_RE = re.compile(r"(?<![0-9])(20\d{2})[-_/]?(0[1-9]|1[0-2])(?![0-9])")
DATE_IN_TEXT_RE = re.compile(r"(?<![0-9])(20\d{2})[-_/](0[1-9]|1[0-2])(?![0-9])")
QUARTER_RE = re.compile(r"(?i)(20\d{2})\s*[-/]?\s*Q([1-4])")
FIN_YEAR_RE = re.compile(r"(?i)(20\d{2})[-/](\d{2})")
MAX_RESOURCES_PER_PACKAGE = 24


def bsa_period_from_name(name: str):
    """Extract a period from a resource name such as UDA_CONTRACTOR_202609."""
    year = quarter = None
    quarter_match = QUARTER_RE.search(name or "")
    if quarter_match:
        year = int(quarter_match.group(1))
        quarter = int(quarter_match.group(2))
        month = {1: 1, 2: 4, 3: 7, 4: 10}[quarter]
        return parse_period(f"{year}-{month:02d}")
    match = DATE_IN_NAME_RE.search(name or "") or DATE_IN_TEXT_RE.search(name or "")
    if match:
        return parse_period(f"{match.group(1)}-{match.group(2)}")
    fy = FIN_YEAR_RE.search(name or "")
    if fy:
        return parse_period(f"{fy.group(1)}-{fy.group(2)}")
    # Names like MAR-2026 or 2026-03-01
    return parse_period(name or "")


def select_resources(resources: list[dict], max_bytes: int | None = None) -> tuple[list[dict], list[dict]]:
    """Keep CSV resources for the newest period(s), within the size guard.

    All rows for a chosen period are kept. When a package has several months,
    the newest month is preferred; if the newest month is only an index/notes
    file, other CSV resources from the same package are still tried so nothing
    important is lost. Oversize files are returned separately so the report can
    say they were skipped by the guard.
    """
    csv_items = [
        item
        for item in resources
        if str(item.get("format") or "").lower() in ("csv", "text/csv")
        and str(item.get("url") or "").lower().split("?")[0].endswith((".csv", ".zip", ".xlsx"))
        and item.get("url")
    ]
    if not csv_items:
        # CKAN format fields are inconsistent; keep URL-ending CSV/ZIP items too.
        csv_items = [
            item
            for item in resources
            if str(item.get("url") or "").lower().split("?")[0].endswith((".csv", ".zip"))
        ]
    for item in csv_items:
        item["period"] = bsa_period_from_name(str(item.get("name") or item.get("url") or ""))
    dated = [item for item in csv_items if item["period"] is not None]
    if dated:
        latest = max(item["period"] for item in dated)
        # Keep the newest period plus any files without a detectable period.
        pool = [item for item in csv_items if item["period"] is None or item["period"].key == latest.key]
    else:
        pool = csv_items
    # Prefer CSV over ZIP/XLSX when both describe the same thing.
    pool = sorted(
        pool,
        key=lambda item: (
            0 if str(item.get("url") or "").lower().endswith(".csv") else 1,
            str(item.get("name") or ""),
        ),
    )
    selected: list[dict] = []
    skipped: list[dict] = []
    for item in pool[:MAX_RESOURCES_PER_PACKAGE]:
        size = item.get("size")
        try:
            size_int = int(size) if size not in (None, "") else None
        except (TypeError, ValueError):
            size_int = None
        if max_bytes and size_int is not None and size_int > max_bytes:
            skipped.append(item)
            continue
        selected.append(item)
    return selected, skipped


def process_bsa_csv(
    path: Path,
    context: RowContext,
    *,
    emit,
):
    return process_file(path, context, emit)


def collect(collector: Collector, *, api_base: str = API_BASE) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "nhsbsa",
        "status": "failed",
        "url": api_base,
        "packages": [],
        "rows": 0,
        "notes": [],
        "error": None,
    }
    try:
        listing = collector.fetcher.get_json(f"{api_base}/package_list")
    except FetchError as error:
        report["error"] = f"NHSBSA CKAN package list could not be read: {error}"
        return report
    names = [str(name) for name in (listing.get("result") or [])] if isinstance(listing, dict) else []
    if not isinstance(listing, dict) or not listing.get("success"):
        report["error"] = "NHSBSA CKAN package_list did not return success"
        return report
    if collector.dry_run:
        wanted = sorted(set(PACKAGES) | {name for name in names if any(term in name for term in SEARCH_TERMS)})
        report["status"] = "ok"
        report["packages_found"] = [name for name in wanted if name in names]
        return report
    # Curated packages plus any name matching the search terms.
    wanted = list(dict.fromkeys(PACKAGES + [name for name in names if any(term in name for term in SEARCH_TERMS)]))
    max_bytes = int(collector.options.max_file_mb * 1024 * 1024) if collector.options.max_file_mb > 0 else None
    rows_total = 0
    ok_packages = 0
    failed_packages = 0
    for name in wanted:
        entry: dict[str, object] = {
            "package": name,
            "status": "empty",
            "url": f"https://opendata.nhsbsa.net/dataset/{name}",
            "files": [],
            "notes": [],
            "error": None,
        }
        if name not in names:
            entry["notes"].append("package not present in CKAN package_list")  # type: ignore[union-attr]
            report["packages"].append(entry)  # type: ignore[union-attr]
            continue
        try:
            payload = collector.fetcher.get_json(f"{api_base}/package_show", params={"id": name})
            result = payload.get("result") if isinstance(payload, dict) else None
            resources = result.get("resources") if isinstance(result, dict) else None
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_packages += 1
            report["packages"].append(entry)  # type: ignore[union-attr]
            collector.log(f"nhsbsa {name}: FAILED {error}")
            continue
        if not isinstance(resources, list) or not resources:
            entry["notes"].append("no resources in CKAN package")  # type: ignore[union-attr]
            report["packages"].append(entry)  # type: ignore[union-attr]
            continue
        selected, skipped = select_resources(resources, max_bytes=max_bytes)
        for item in skipped:
            collector.record_file(
                source="nhsbsa",
                area="nhsbsa",
                dataset=name,
                period_label="",
                url=str(item.get("url") or ""),
                area_url=str(entry["url"]),
                status="skipped_oversize",
                note=f"resource is {item.get('size')} bytes, over the file guard",
            )
        if skipped:
            entry["notes"].append(f"{len(skipped)} resource(s) over the file guard")  # type: ignore[union-attr]
        if not selected:
            # Explain the gap precisely: no CSV found, or all CSV were too big.
            count = len(resources)
            entry["notes"].append(  # type: ignore[union-attr]
                "No CSV resource fits the file guard for this package."
                if not skipped
                else f"No CSV resource fits the file guard for this package ({len(skipped)} over the guard)."
            )
            if count > 0:
                entry["notes"].append(f"{max(0, count - 25)} more unselected resources not listed")  # type: ignore[union-attr]
            report["packages"].append(entry)  # type: ignore[union-attr]
            continue
        package_rows = 0
        package_ok = False
        package_failed = False
        for item in selected:
            url = str(item.get("url"))
            period = item.get("period") or bsa_period_from_name(str(item.get("name") or url))
            try:
                cached = collector.download("nhsbsa", url)
            except FetchError as error:
                package_failed = True
                package_rows_entry = {
                    "url": url,
                    "file_name": Path(urlparse(url).path).name,
                    "status": "failed",
                    "rows": 0,
                    "note": "",
                    "error": str(error),
                }
                entry["files"].append(package_rows_entry)  # type: ignore[union-attr]
                collector.record_file(
                    source="nhsbsa",
                    area="nhsbsa",
                    dataset=name,
                    period_label=period.label if period else "",
                    url=url,
                    area_url=str(entry["url"]),
                    status="failed",
                    note=str(error),
                )
                collector.log(f"nhsbsa {name}: FAILED {error}")
                continue
            context = RowContext(
                source="nhsbsa",
                area="nhsbsa",
                dataset=name,
                period=period,
                source_url=url,
                sha256=cached.sha256,
                fetched_at=cached.fetched_at,
            )
            result = process_file(cached.path, context, collector.emit)
            rows_total += result.rows_out
            package_rows += result.rows_out
            period_label = period.label if period else ""
            format_name = "xlsx" if url.lower().endswith((".xlsx", ".xlsm")) else ("zip" if url.lower().endswith(".zip") else "csv")
            file_status = "ok" if not result.error else ("partial" if result.rows_out else "failed")
            entry["files"].append(  # type: ignore[union-attr]
                {
                    "url": url,
                    "file_name": Path(urlparse(url).path).name,
                    "format": format_name,
                    "status": file_status,
                    "sha256": cached.sha256,
                    "bytes": cached.bytes,
                    "from_cache": cached.from_cache,
                    "rows": result.rows_out,
                    "rows_in": result.rows_in,
                    "gaps": result.gaps,
                    "metrics": len(result.metrics),
                    "note": "; ".join(result.notes),
                    "error": result.error,
                }
            )
            collector.record_file(
                source="nhsbsa",
                area="nhsbsa",
                dataset=name,
                period_label=period_label,
                url=url,
                area_url=str(entry["url"]),
                cached=cached,
                result=result,
                status=file_status if file_status != "ok" else None,
                note="; ".join(result.notes),
            )
            if result.rows_out > 0:
                package_ok = True
            if result.error:
                package_failed = True
            collector.log(f"nhsbsa {name}: {file_status} {result.rows_out:,} rows ({period_label})")
        if package_ok:
            entry["status"] = "ok"
            ok_packages += 1
        elif package_failed:
            entry["status"] = "failed"
            failed_packages += 1
        else:
            entry["status"] = "empty"
        report["packages"].append(entry)  # type: ignore[union-attr]

    report["rows"] = rows_total
    report["packages_ok"] = ok_packages
    report["packages_failed"] = failed_packages
    if ok_packages:
        report["status"] = "ok"
    elif failed_packages:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    return report
