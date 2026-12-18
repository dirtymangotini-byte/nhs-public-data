"""NHS Business Services Authority open data (CKAN API)."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from ..core import Collector
from ..http import FetchError
from ..periods import Period, parse_period

API_BASE = "https://opendata.nhsbsa.net/api/3/action"

# Curated statistical packages from the NHSBSA open data portal. The portal
# also holds thousands of FOI releases and operational extracts; these are the
# official statistics families that carry health and care measures.
NHSBSA_PACKAGES: tuple[str, ...] = (
    "dental-official-statistics",
    "dental-activity-data-england-july-2023-to-october-2025",
    "english-contractor-monthly-general-dental-activity",
    "english-contractor-monthly-general-dental-and-orthodontic-contractual-dataset",
    "dental-new-patient-premium",
    "dental-activity-delivered-by-newly-qualified-foundation-dentists",
    "dispensing-doctor-and-personally-administered-padm-dispensing-data",
    "pharmacy-and-appliance-contractor-dispensing-data",
    "dispensing-practices-dispensing-data",
    "hospital-prescribing-dispensed-in-the-community",
    "community-pharmacy-adult-seasonal-influenza-vaccination-service-report-pharmacy-contractors",
    "community-pharmacy-adult-seasonal-influenza-vaccination-service-historic-report-pharmacy-contractors",
    "childhood-seasonal-influenza-vaccination-service-historic-report-pharmacy-contractors",
    "community-pharmacy-childhood-seasonal-influenza-vaccination-pilot-report-pharmacy-contractors",
    "english-community-pharmacy-covid-19-vaccination-fees-current",
    "english-community-pharmacy-covid-19-vaccination-service-fees-historic",
    "overseas-healthcare-services-cost-recovery-key-performance-indicators",
    "hormone-replacement-therapy-prescription-prepayment-certificate-hrt-ppc-volumes",
    "prescription-cost-analysis-pca-annual-statistics",
    "prescription-cost-analysis-pca-monthly-data",
)
MAX_SMALL_PACKAGE_RESOURCES = 8
SMALL_PACKAGE_LIMIT = 25


def bsa_period_from_name(name: str) -> Period | None:
    """Read a period from an NHSBSA resource name.

    Handles ``NAME_202509`` (month), ``NAME_201920_202526`` (financial year
    range) and ``NAME_2025/26``.
    """
    text = (name or "").replace("_", " ")
    month = re.search(r"\b(20\d{2})(0[1-9]|1[0-2])\b", text)
    if month:
        return parse_period(f"{month.group(1)}-{month.group(2)}")
    span = re.search(r"\b(20\d{2})\d{2}\s+(20\d{2})\d{2}\b", text)
    if span:
        start_year, end_year = int(span.group(1)), int(span.group(2))
        if 2000 <= start_year <= 2035 and 2000 <= end_year <= 2035 and start_year <= end_year:
            return Period(
                "range",
                f"{start_year}-{str(start_year + 1)[-2:]} to {end_year}-{str(end_year + 1)[-2:]}",
                parse_period(f"{start_year}-{str(start_year + 1)[-2:]}").start,  # type: ignore[union-attr]
                parse_period(f"{end_year}-{str(end_year + 1)[-2:]}").end,  # type: ignore[union-attr]
            )
    return parse_period(name)


def _resource_period(resource: dict) -> Period | None:
    name = str(resource.get("name") or "")
    url_name = Path(urlparse(str(resource.get("url") or "")).path).stem
    return bsa_period_from_name(name) or bsa_period_from_name(url_name)


def select_resources(resources: list[dict], max_bytes: int | None) -> tuple[list[dict], list[dict]]:
    """Pick recent CSV resources that fit the file guard. Returns selected, skipped."""
    csvs = [r for r in resources if str(r.get("format") or "").upper() == "CSV" and r.get("url")]
    if not csvs:
        return [], []
    many = len(csvs) > SMALL_PACKAGE_LIMIT
    per_group: dict[str, list[dict]] = {}
    for resource in csvs:
        name = str(resource.get("name") or "")
        group = re.sub(r"^(.*?)(?:\d{4,6}.*)?$", r"\1", name) or "dataset"
        per_group.setdefault(group, []).append(resource)
    selected: list[dict] = []
    skipped: list[dict] = []
    # For multi-table packages, treat each table family separately. For long
    # time series, keep only the newest resource per table family.
    groups = per_group.values() if len(per_group) > 1 and not many else [csvs]
    for group in groups:
        ordered = sorted(
            group,
            key=lambda item: (
                _resource_period(item).sort_key() if _resource_period(item) else (0, 0, 0),
                str(item.get("last_modified") or item.get("modified") or ""),
                str(item.get("name") or ""),
            ),
            reverse=True,
        )
        for resource in ordered:
            size_raw = resource.get("size")
            try:
                size = int(size_raw) if size_raw not in (None, "") else None
            except (TypeError, ValueError):
                size = None
            if max_bytes and size is not None and size > max_bytes:
                skipped.append({**resource, "_reason": f"size {size} bytes is over the file guard"})
                continue
            if many and selected:
                skipped.append({**resource, "_reason": "older resource; newest per series is used"})
                continue
            if len(selected) >= MAX_SMALL_PACKAGE_RESOURCES:
                skipped.append({**resource, "_reason": "package resource cap reached"})
                continue
            selected.append(resource)
            if many:
                break
    return selected, skipped


def collect(collector: Collector, *, api_base: str = API_BASE) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "nhsbsa",
        "status": "failed",
        "packages": [],
        "rows": 0,
        "queued_bigfiles": [],
        "notes": [],
        "error": None,
    }
    queued_all: list[dict[str, object]] = report["queued_bigfiles"]  # type: ignore[assignment]
    max_bytes = int(collector.options.max_file_mb * 1024 * 1024) if collector.options.max_file_mb > 0 else None
    rows_total = 0
    ok_packages = 0
    failed_packages = 0
    for package_id in NHSBSA_PACKAGES:
        entry: dict[str, object] = {
            "package": package_id,
            "status": "ok",
            "title": "",
            "url": f"https://opendata.nhsbsa.net/dataset/{package_id}",
            "files": [],
            "skipped_resources": [],
            "notes": [],
            "error": None,
        }
        if collector.dry_run:
            entry["status"] = "discovered"
            report["packages"].append(entry)  # type: ignore[union-attr]
            continue
        try:
            payload = collector.fetcher.get_json(
                f"{api_base}/package_show", params={"id": package_id}
            )
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_packages += 1
            report["packages"].append(entry)  # type: ignore[union-attr]
            collector.log(f"nhsbsa {package_id}: FAILED {error}")
            continue
        result = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(result, dict):
            entry["status"] = "failed"
            entry["error"] = "CKAN package_show returned no result"
            failed_packages += 1
            report["packages"].append(entry)  # type: ignore[union-attr]
            continue
        title = str(result.get("title") or package_id)
        entry["title"] = title
        resources = result.get("resources") or []
        selected, skipped = select_resources(resources, max_bytes)
        queued_resources = [item for item in skipped if "over the file guard" in str(item.get("_reason") or "")]
        other_skipped = [item for item in skipped if item not in queued_resources]
        entry["queued_bigfiles"] = []
        for item in queued_resources:
            name = str(item.get("name") or "")
            size_text = re.search(r"size (\d+) bytes", str(item.get("_reason") or ""))
            period = _resource_period(item)
            queued_entry = {
                "origin": "nhsbsa",
                "url": str(item.get("url") or ""),
                "file_name": str(Path(urlparse(str(item.get("url") or "")).path).name) or name,
                "size": int(size_text.group(1)) if size_text else int(item.get("size") or 0),
                "area": package_id,
                "dataset": name,
                "period_label": period.label if period else "",
                "format_hint": "csv",
                "area_url": str(entry["url"]),
                "page_url": str(entry["url"]),
            }
            entry["queued_bigfiles"].append(queued_entry)  # type: ignore[union-attr]
            queued_all.append(queued_entry)
        entry["skipped_resources"] = [
            {
                "name": str(item.get("name") or ""),
                "url": str(item.get("url") or ""),
                "reason": item.get("_reason") or "not selected",
            }
            for item in other_skipped[:25]
        ]
        if len(other_skipped) > 25:
            entry["notes"].append(f"{len(other_skipped) - 25} more unselected resources not listed")  # type: ignore[union-attr]
        if not selected:
            entry["status"] = "empty"
            if entry.get("queued_bigfiles"):
                entry["notes"].append("All CSV resources are queued for the big-file workflow.")  # type: ignore[union-attr]
            else:
                entry["notes"].append("No CSV resource found for this package.")  # type: ignore[union-attr]
            collector.log(f"nhsbsa {package_id}: empty (no eligible CSV resource)")
            report["packages"].append(entry)  # type: ignore[union-attr]
            continue
        package_rows = 0
        package_ok = False
        for resource in selected:
            url = str(resource.get("url") or "")
            resource_name = str(resource.get("name") or Path(urlparse(url).path).stem)
            period = _resource_period(resource)
            period_label = period.label if period else ""
            file_entry = collector.process_download(
                source="nhsbsa",
                area=package_id,
                dataset=resource_name,
                period_label=period_label,
                url=url,
                period=period,
                area_url=str(entry["url"]),
            )
            file_entry["dataset"] = resource_name
            if file_entry.get("status") == "skipped_oversize":
                queued_entry = {
                    "origin": "nhsbsa",
                    "url": url,
                    "file_name": str(Path(urlparse(url).path).name) or resource_name,
                    "size": int(file_entry.get("bytes") or resource.get("size") or 0),
                    "area": package_id,
                    "dataset": resource_name,
                    "period_label": period_label,
                    "format_hint": "csv",
                    "area_url": str(entry["url"]),
                    "page_url": str(entry["url"]),
                }
                entry["queued_bigfiles"].append(queued_entry)  # type: ignore[union-attr]
                queued_all.append(queued_entry)
                file_entry["status"] = "queued_bigfiles"
                file_entry["error"] = f"over the main-run routing guard ({file_entry.get('error')})"
                file_entry["note"] = "queued for the scheduled big-file workflow, not dropped"
            entry["files"].append(file_entry)  # type: ignore[union-attr]
            package_rows += int(file_entry.get("rows") or 0)
            if file_entry.get("status") in ("ok", "partial") and int(file_entry.get("rows") or 0) > 0:
                package_ok = True
        entry["rows"] = package_rows
        rows_total += package_rows
        if package_ok:
            entry["status"] = "ok"
            ok_packages += 1
        elif any(file.get("status") == "failed" for file in entry["files"]):  # type: ignore[union-attr]
            entry["status"] = "failed"
            failed_packages += 1
        else:
            entry["status"] = "empty"
        collector.log(f"nhsbsa {package_id}: {entry['status']} {package_rows:,} rows, {len(entry['files'])} file(s)")  # type: ignore[arg-type]
        report["packages"].append(entry)  # type: ignore[union-attr]

    report["rows"] = rows_total
    report["packages_total"] = len(NHSBSA_PACKAGES)
    report["packages_ok"] = ok_packages
    report["packages_failed"] = failed_packages
    if ok_packages:
        report["status"] = "ok"
    elif failed_packages == len(NHSBSA_PACKAGES):
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    return report
