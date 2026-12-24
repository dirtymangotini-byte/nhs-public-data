"""Cheap daily check of source listings before refreshing a month release.

The check reads each source's public listing only (API listings, page links and
HEAD metadata such as size, ETag and Last-Modified).  It never downloads data
files.  It compares what it sees with ``data/source_check.json`` from the last
refresh and with the current month release's data fingerprint.  Only when the
listings show a new or changed file and the committed snapshot holds new data
does it rebuild the month release in place and refresh its date.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable

import requests

from .core import Collector, Options, PROJECT_ROOT
from .http import FetchError, USER_AGENT, utc_now
from .month_snapshot import (
    MONTH_INDEX_NAME,
    build_month_snapshot,
    month_release_tag,
    snapshot_data_fingerprint,
    validate_month,
)
from .storage_client import GitHubReleaseClient
from .storage_core import API_URL, StorageError, default_repository, default_token
from .periods import parse_period
from .sources import (
    cqc,
    fad_england,
    fad_open,
    nhs_digital,
    nhsbsa,
    nhse,
    nof,
    nof_inputs,
    ohid,
    ons,
    ukhsa,
)

MANIFEST_NAME = "source_check.json"
CHECK_SOURCES = (
    "nhs-england",
    "cqc",
    "nhsbsa",
    "ons",
    "ukhsa",
    "ohid-fingertips",
    "nhs-digital",
    "nhs-oversight-framework",
    "nof-inputs",
    "fad-england",
    "fad-open",
    "fad-bigfiles",
)
_ENTRY_FIELDS = ("url", "area", "dataset", "period", "size", "etag", "last_modified")
_META_FIELDS = ("size", "etag", "last_modified")


def _mk(
    url: str,
    *,
    area: str = "",
    dataset: str = "",
    period: str = "",
    size: object = None,
    etag: object = None,
    last_modified: object = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"url": str(url or "").strip()}
    if area:
        entry["area"] = str(area)
    if dataset:
        entry["dataset"] = str(dataset)
    if period:
        entry["period"] = str(period)
    if size not in (None, ""):
        try:
            entry["size"] = int(size)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            entry["size"] = str(size)
    if etag:
        entry["etag"] = str(etag)
    if last_modified:
        entry["last_modified"] = str(last_modified)
    return entry


def _canonical_entry(entry: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for field in _ENTRY_FIELDS:
        value = entry.get(field)
        if field == "url":
            cleaned[field] = str(value or "").strip()
            continue
        if value in (None, ""):
            continue
        if field == "size":
            try:
                cleaned[field] = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                cleaned[field] = str(value)
            continue
        cleaned[field] = str(value)
    return cleaned


def _normalise_files(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[tuple[str, ...], dict[str, Any]] = {}
    for raw in files:
        if not isinstance(raw, dict):
            continue
        entry = _canonical_entry(raw)
        if not entry.get("url"):
            continue
        key = tuple(str(entry.get(field) or "") for field in _ENTRY_FIELDS)
        unique[key] = entry
    return sorted(
        unique.values(),
        key=lambda item: (
            str(item.get("url") or ""),
            str(item.get("area") or ""),
            str(item.get("dataset") or ""),
            str(item.get("period") or ""),
        ),
    )


def listing_fingerprint(files: list[dict[str, Any]]) -> str:
    canonical = _normalise_files(files)
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _carry_forward(
    previous_files: list[dict[str, Any]], current_files: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Keep last-seen metadata when a live HEAD/listing gives nothing today."""
    previous_by_url = {
        str(item.get("url") or ""): item
        for item in previous_files
        if isinstance(item, dict)
    }
    result: list[dict[str, Any]] = []
    for raw in current_files:
        entry = _canonical_entry(raw)
        previous = previous_by_url.get(str(entry.get("url") or ""))
        if previous:
            for field in ("area", "dataset", "period"):
                if not entry.get(field) and previous.get(field):
                    entry[field] = previous[field]
            if not any(entry.get(field) not in (None, "") for field in _META_FIELDS):
                for field in _META_FIELDS:
                    if previous.get(field) not in (None, ""):
                        entry[field] = previous[field]
        result.append(_canonical_entry(entry))
    return _normalise_files(result)


def diff_source(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    previous_files = _normalise_files(list(previous.get("files") or []))
    current_files = _normalise_files(list(current.get("files") or []))
    previous_by_url = {str(item["url"]): item for item in previous_files}
    current_by_url = {str(item["url"]): item for item in current_files}
    added = sorted(url for url in current_by_url if url not in previous_by_url)
    removed = sorted(url for url in previous_by_url if url not in current_by_url)
    changed = sorted(
        url
        for url in current_by_url
        if url in previous_by_url
        and _changed_entry(previous_by_url[url], current_by_url[url])
    )
    if current.get("incomplete"):
        # A partial discovery (blocked page or failed listing call) must not
        # look like files were withdrawn by the publisher.
        removed = []
    return {
        "added": added,
        "changed": changed,
        "removed": removed,
        "incomplete": bool(current.get("incomplete")),
        "new_or_changed": bool(added or changed),
    }


def _changed_entry(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    for field in ("url", "area", "dataset", "period"):
        if str(previous.get(field) or "") != str(current.get(field) or ""):
            return True
    current_has_meta = any(current.get(field) not in (None, "") for field in _META_FIELDS)
    for field in _META_FIELDS:
        if not current_has_meta:
            # Metadata missing today (for example a failed HEAD); do not call
            # that a source change.
            continue
        if str(previous.get(field) or "") != str(current.get(field) or ""):
            return True
    return False


# --------------------------------------------------------------------------- #
# Listing probes: listings only, no data-file downloads
# --------------------------------------------------------------------------- #


def _probe_cqc(collector: Collector, out_dir: Path) -> dict[str, Any]:
    page_url = cqc.CQC_DATA_PAGE
    html = collector.fetcher.get_text(page_url)
    links = cqc.discover_links(html, page_url)
    files: list[dict[str, Any]] = []
    for kind in ("directory", "ratings"):
        url = links.get(kind)
        if not url:
            continue
        period = cqc._date_in_filename(Path(url.split("?", 1)[0]).name)
        files.append(
            _mk(
                url,
                area=kind,
                dataset=f"cqc-{kind}",
                period=period.label if period else "",
            )
        )
    notes = [] if files else ["no CQC directory or ratings link found on the data page"]
    return {"files": files, "notes": notes}


def _probe_nhsbsa(collector: Collector, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    files: list[dict[str, Any]] = []
    max_bytes = (
        int(collector.options.max_file_mb * 1024 * 1024)
        if collector.options.max_file_mb > 0
        else None
    )
    for package_id in nhsbsa.NHSBSA_PACKAGES:
        try:
            payload = collector.fetcher.get_json(
                f"{nhsbsa.API_BASE}/package_show", params={"id": package_id}
            )
        except (FetchError, ValueError) as error:
            errors.append(f"{package_id}: {error}")
            continue
        result = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(result, dict):
            errors.append(f"{package_id}: CKAN package_show returned no result")
            continue
        resources = [item for item in (result.get("resources") or []) if isinstance(item, dict)]
        selected, skipped = nhsbsa.select_resources(resources, max_bytes)
        keep = list(selected)
        for item in skipped:
            if "over the file guard" in str(item.get("_reason") or "") and item not in keep:
                keep.append(item)
        for resource in keep:
            url = str(resource.get("url") or "")
            if not url:
                continue
            period = nhsbsa._resource_period(resource)
            files.append(
                _mk(
                    url,
                    area=package_id,
                    dataset=str(resource.get("name") or ""),
                    period=period.label if period else "",
                    size=resource.get("size"),
                    last_modified=str(resource.get("last_modified") or resource.get("modified") or ""),
                )
            )
    return {"files": files, "errors": errors, "incomplete": bool(errors)}


def _probe_ons(collector: Collector, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    files: list[dict[str, Any]] = []
    matches = ons.discover_datasets(collector.fetcher)
    for item in matches:
        dataset_id = str(item.get("id") or "")
        if not dataset_id:
            continue
        try:
            detail = collector.fetcher.get_json(f"{ons.API_BASE}/datasets/{dataset_id}")
        except (FetchError, ValueError) as error:
            errors.append(f"{dataset_id}: {error}")
            continue
        latest_href = (
            ((detail.get("links") or {}).get("latest_version") or {}).get("href")
            if isinstance(detail, dict)
            else None
        )
        if not latest_href:
            continue
        try:
            version = collector.fetcher.get_json(str(latest_href))
        except (FetchError, ValueError) as error:
            errors.append(f"{dataset_id} version: {error}")
            continue
        downloads = version.get("downloads") if isinstance(version, dict) else {}
        csv_info = (downloads or {}).get("csv") if isinstance(downloads, dict) else None
        if not isinstance(csv_info, dict) or not csv_info.get("href"):
            continue
        files.append(
            _mk(
                str(csv_info["href"]),
                area="ons",
                dataset=dataset_id,
                size=csv_info.get("size"),
                last_modified=str(
                    version.get("last_updated") or version.get("release_date") or ""
                ),
            )
        )
    for spec in ons.CURATED_CSV:
        files.append(_mk(str(spec["url"]), area="ons", dataset=str(spec["dataset"])))
    for spec in ons.CURATED_FILES:
        files.append(
            _mk(
                str(spec["url"]),
                area="ons",
                dataset=str(spec["dataset"]),
                period=str(spec.get("period") or ""),
            )
        )
    return {"files": files, "errors": errors, "incomplete": bool(errors)}


def _probe_ukhsa(collector: Collector, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    notes: list[str] = []
    files: list[dict[str, Any]] = []
    for topic in ukhsa.TOPICS:
        area = str(topic["area"])
        try:
            publication, attachments, _checked = ukhsa.discover_publication(
                collector.fetcher, topic
            )
        except FetchError as error:
            errors.append(f"{area}: {error}")
            continue
        if publication is None:
            notes.append(f"{area}: no matching publication with a data attachment")
            continue
        if topic.get("selector") == "hcai":
            selected, _skipped = ukhsa.select_hcai_latest_month(attachments)
        else:
            selected, _skipped = ukhsa.select_latest_year_files(
                attachments, max_files=int(topic.get("max_files") or 6)
            )
        published_at = str(publication.get("published_at") or "")
        for attachment in selected:
            url = str(attachment.get("url") or "")
            if not url:
                continue
            if url.startswith("/"):
                url = "https://www.gov.uk" + url
            files.append(
                _mk(
                    url,
                    area=area,
                    dataset=str(topic["dataset"]),
                    size=attachment.get("bytes") or attachment.get("file_size"),
                    last_modified=published_at,
                )
            )
    return {"files": files, "errors": errors, "notes": notes, "incomplete": bool(errors)}


def _probe_nhse(collector: Collector, out_dir: Path) -> dict[str, Any]:
    rest = nhse.RestReader(collector.fetcher)
    overrides = nhse.load_overrides()
    errors: list[str] = []
    notes: list[str] = []
    try:
        areas = rest.discover_areas()
    except FetchError as error:
        notes.append(f"JSON index failed ({error}); used the seed area list")
        areas = nhse.seed_areas(nhse.load_seeds())
    if collector.options.area_filter:
        needle = collector.options.area_filter.lower()
        areas = [area for area in areas if needle in area.slug.lower()]
    files: list[dict[str, Any]] = []
    for area in areas:
        override = overrides.get(area.slug)
        if override and override.skip:
            continue
        try:
            crawl = nhse.crawl_area(rest, area)
        except Exception as error:  # noqa: BLE001 - one area must not stop the rest
            errors.append(f"{area.slug}: {type(error).__name__}: {error}")
            continue
        if crawl.error:
            errors.append(f"{area.slug}: {crawl.error}")
            continue
        if not crawl.files:
            notes.append(f"{area.slug}: no data file links")
            continue
        try:
            latest, chosen, _select_notes, _skipped = nhse.select_latest(crawl.files, override)
        except Exception as error:  # noqa: BLE001
            errors.append(f"{area.slug}: period selection failed: {error}")
            continue
        if not chosen:
            continue
        preferred, _duplicates = nhse.prefer_csv(chosen)
        for item in preferred:
            period = item.period or latest
            dataset = (
                override.dataset
                if override and override.dataset
                else nhse.dataset_name_from_url(item.url, area.slug)
            )
            files.append(
                _mk(
                    item.url,
                    area=area.slug,
                    dataset=dataset,
                    period=period.label if period else "",
                )
            )
    return {"files": files, "errors": errors, "notes": notes, "incomplete": bool(errors)}


def _probe_ohid(collector: Collector, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    notes: list[str] = []
    files: list[dict[str, Any]] = []
    for profile in ohid.PROFILES:
        profile_key = str(profile["key"])
        profile_id = int(profile["id"])
        area_type_id = int(profile["area_type_id"])
        url = ohid._api_url(
            "/grouproot_summaries/by_profile_id",
            {"profile_id": profile_id, "area_type_id": area_type_id},
        )
        try:
            payload = collector.fetcher.get_json(url)
        except (FetchError, ValueError) as error:
            errors.append(f"{profile_key}: {error}")
            continue
        if not isinstance(payload, list):
            notes.append(f"{profile_key}: summaries response was not a list")
            continue
        for item in payload:
            if not isinstance(item, dict) or item.get("IID") is None:
                continue
            sex = (item.get("Sex") or {}).get("Id") if isinstance(item.get("Sex"), dict) else None
            age = (item.get("Age") or {}).get("Id") if isinstance(item.get("Age"), dict) else None
            category = (
                (item.get("Category") or {}).get("Id")
                if isinstance(item.get("Category"), dict)
                else None
            )
            dates = item.get("DateChanges") if isinstance(item.get("DateChanges"), dict) else {}
            changed_date = str(dates.get("DateOfLastChange") or "")
            synthetic_url = ohid._api_url(
                "/indicator",
                {
                    "iid": item.get("IID"),
                    "profile_id": profile_id,
                    "sex": sex,
                    "age": age,
                    "category": category,
                },
            )
            files.append(
                _mk(
                    synthetic_url,
                    area=profile_key,
                    dataset=str(item.get("IndicatorName") or ""),
                    period=str(item.get("TimePeriod") or ""),
                    last_modified=changed_date or "unknown",
                )
            )
    return {"files": files, "errors": errors, "notes": notes, "incomplete": bool(errors)}


def _probe_nhs_digital(collector: Collector, out_dir: Path) -> dict[str, Any]:
    report = nhs_digital.collect(collector)
    files: list[dict[str, Any]] = []
    for entry in report.get("series") or []:
        if not isinstance(entry, dict):
            continue
        for file_entry in entry.get("files") or []:
            if not isinstance(file_entry, dict) or not file_entry.get("url"):
                continue
            files.append(
                _mk(
                    str(file_entry["url"]),
                    area=str(entry.get("slug") or file_entry.get("series") or ""),
                    dataset=str(file_entry.get("dataset") or ""),
                    period=str(entry.get("period") or ""),
                    size=file_entry.get("size_hint"),
                )
            )
    errors: list[str] = []
    if report.get("error"):
        errors.append(str(report["error"]))
    blocked = [
        item
        for item in (report.get("blocked") or [])
        if isinstance(item, dict)
    ]
    for item in blocked[:10]:
        errors.append(f"blocked {item.get('series') or item.get('kind')}: {item.get('reason')}")
    return {
        "files": files,
        "errors": errors,
        "incomplete": bool(errors or report.get("files_blocked") or report.get("series_blocked")),
        # The edition pages carry the file names and size hints; skip extra
        # HEAD calls against Cloudflare-fronted NHS Digital file hosts.
        "skip_head": True,
    }


def _probe_nof(collector: Collector, out_dir: Path) -> dict[str, Any]:
    pages, failures = nof.discover_pages(collector.fetcher)
    files: list[dict[str, Any]] = []
    for page in pages:
        for item in page.get("files") or []:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            files.append(
                _mk(
                    str(item["url"]),
                    area=nof.AREA,
                    dataset=str(item.get("dataset") or ""),
                    period=str(item.get("quarter_label") or ""),
                )
            )
    errors = [
        f"{item.get('stage')}: {item.get('slug') or item.get('url')}: {item.get('error')}"
        for item in failures
        if isinstance(item, dict)
    ]
    return {"files": files, "errors": errors, "incomplete": bool(errors)}


def _probe_nof_inputs(collector: Collector, out_dir: Path) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    for item in nof_inputs.CURATED_FILES:
        files.append(
            _mk(
                str(item["url"]),
                area=nof_inputs.AREA,
                dataset=str(item["dataset"]),
                period=str(item.get("period") or ""),
            )
        )
    return {"files": files}


def _probe_fad(
    collector: Collector,
    out_dir: Path,
    *,
    source_name: str,
    pages_path: Path,
) -> dict[str, Any]:
    report = fad_england.collect(collector, pages_path=pages_path, source_name=source_name)
    files: list[dict[str, Any]] = []
    for item in report.get("files") or []:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        files.append(
            _mk(
                str(item["url"]),
                area=str(item.get("area") or ""),
                dataset=str(item.get("dataset") or ""),
                size=item.get("bytes") or item.get("size") or None,
            )
        )
    failed_pages = [
        page
        for page in (report.get("pages") or [])
        if isinstance(page, dict) and page.get("status") == "failed"
    ]
    errors = [
        f"page {page.get('url')}: {page.get('error')}" for page in failed_pages[:20]
    ]
    notes = [
        f"{report.get('pages_total', 0)} page(s), {report.get('pages_failed', 0)} failed"
    ]
    return {
        "files": files,
        "errors": errors,
        "notes": notes,
        "incomplete": bool(failed_pages),
    }


def _probe_fad_bigfiles(collector: Collector, out_dir: Path) -> dict[str, Any]:
    candidates = [
        out_dir / "bigfiles_queue.json",
        PROJECT_ROOT / "data" / "bigfiles_queue.json",
        Path(__file__).resolve().parent / "fad_bigfiles.json",
    ]
    merged: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    for path in candidates:
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            notes.append(f"{path.name}: {error}")
            continue
        items = payload.get("files") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and item.get("url"):
                merged[str(item["url"])] = item
    files: list[dict[str, Any]] = []
    for url, item in sorted(merged.items()):
        period = parse_period(str(item.get("period_label") or ""))
        files.append(
            _mk(
                url,
                area=str(item.get("area") or item.get("origin") or ""),
                dataset=str(item.get("dataset") or item.get("file_name") or ""),
                period=period.label if period else str(item.get("period_label") or ""),
                size=item.get("size"),
            )
        )
    return {"files": files, "notes": notes}


def _probe_fad_england(collector: Collector, out_dir: Path) -> dict[str, Any]:
    return _probe_fad(
        collector, out_dir, source_name="fad-england", pages_path=fad_england.PAGES_PATH
    )


def _probe_fad_open(collector: Collector, out_dir: Path) -> dict[str, Any]:
    return _probe_fad(
        collector, out_dir, source_name="fad-open", pages_path=fad_open.OPEN_PAGES_PATH
    )


_PROBES: dict[str, Callable[[Collector, Path], dict[str, Any]]] = {
    "nhs-england": _probe_nhse,
    "cqc": _probe_cqc,
    "nhsbsa": _probe_nhsbsa,
    "ons": _probe_ons,
    "ukhsa": _probe_ukhsa,
    "ohid-fingertips": _probe_ohid,
    "nhs-digital": _probe_nhs_digital,
    "nhs-oversight-framework": _probe_nof,
    "nof-inputs": _probe_nof_inputs,
    "fad-england": _probe_fad_england,
    "fad-open": _probe_fad_open,
    "fad-bigfiles": _probe_fad_bigfiles,
}


def _enrich_files(collector: Collector, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for raw in files:
        entry = _canonical_entry(raw)
        url = str(entry.get("url") or "")
        if (
            url.startswith(("http://", "https://"))
            and not any(entry.get(field) not in (None, "") for field in _META_FIELDS)
        ):
            info = collector.head_info(url)
            if info.get("bytes") is not None:
                entry["size"] = info["bytes"]
            if info.get("etag"):
                entry["etag"] = info["etag"]
            if info.get("last_modified"):
                entry["last_modified"] = info["last_modified"]
        enriched.append(entry)
    return _normalise_files(enriched)


def collect_listings(
    sources: tuple[str, ...] | list[str] | None = None,
    out_dir: Path | str = "data",
    *,
    options: Options | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, dict[str, Any]]:
    """Probe each source's listing and return canonical entries + fingerprints."""
    out_path = Path(out_dir)
    selected = tuple(sources or CHECK_SOURCES)
    unknown = [name for name in selected if name not in _PROBES]
    if unknown:
        raise ValueError(f"unknown source(s): {', '.join(unknown)}")
    probe_options = options or Options(
        out_dir=out_path,
        dry_run=True,
        timeout=20,
        attempts=2,
        delay=0.5,
    )
    probe_options.dry_run = True
    collector = Collector(probe_options, writer=None, log=log)
    listings: dict[str, dict[str, Any]] = {}
    for source in selected:
        started = utc_now()
        try:
            result = _PROBES[source](collector, out_path)
        except Exception as error:  # noqa: BLE001 - one source must not stop the check
            log(f"source check {source}: failed to read listing: {type(error).__name__}: {error}")
            result = {
                "files": [],
                "errors": [f"{type(error).__name__}: {error}"],
                "incomplete": True,
            }
        raw_files = [item for item in (result.get("files") or []) if isinstance(item, dict)]
        if result.get("skip_head"):
            files = _normalise_files(raw_files)
        else:
            files = _enrich_files(collector, raw_files)
        errors = [str(item) for item in (result.get("errors") or []) if item][:20]
        notes = [str(item) for item in (result.get("notes") or []) if item][:20]
        incomplete = bool(result.get("incomplete")) or bool(errors)
        listings[source] = {
            "fingerprint": listing_fingerprint(files),
            "files": files,
            "incomplete": incomplete,
            "errors": errors,
            "notes": notes,
            "probed_at": started,
        }
        log(
            f"source check {source}: {len(files)} listed file(s), "
            f"{'incomplete' if incomplete else 'complete'}"
        )
    return listings


def normalise_listings(listings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for source, value in listings.items():
        if isinstance(value, dict) and isinstance(value.get("files"), list):
            files = _normalise_files(value["files"])
            result[source] = {
                "files": files,
                "incomplete": bool(value.get("incomplete")),
                "errors": [str(item) for item in (value.get("errors") or [])][:20],
                "notes": [str(item) for item in (value.get("notes") or [])][:20],
                "probed_at": str(value.get("probed_at") or ""),
                "fingerprint": listing_fingerprint(files),
            }
    return result


# --------------------------------------------------------------------------- #
# Stored manifest and check/publish decision
# --------------------------------------------------------------------------- #


def manifest_path_for(out_dir: Path | str) -> Path:
    return Path(out_dir) / MANIFEST_NAME


def load_manifest(path: Path | str) -> dict[str, Any] | None:
    target = Path(path)
    if not target.is_file():
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_month_index(
    client: GitHubReleaseClient,
    month: str,
    *,
    token: str,
    log: Callable[[str], None],
) -> tuple[dict[str, Any] | None, bool]:
    """Return (monthly_index payload, release_exists)."""
    tag = month_release_tag(month)
    try:
        release = client.find_release(tag)
    except StorageError as error:
        log(f"source check: could not read release {tag}: {error}")
        return None, False
    if release is None:
        return None, False
    try:
        assets = client.list_assets(int(release["id"]))
    except (StorageError, KeyError, ValueError) as error:
        log(f"source check: could not list assets for {tag}: {error}")
        return None, True
    asset = next(
        (item for item in assets if str(item.get("name") or "") == MONTH_INDEX_NAME),
        None,
    )
    if asset is None:
        return None, True
    read_json_asset = getattr(client, "read_json_asset", None)
    if callable(read_json_asset):
        try:
            payload = read_json_asset(asset)
            if isinstance(payload, dict):
                return payload, True
        except Exception as error:  # noqa: BLE001 - fall back to HTTP download
            log(f"source check: could not read {MONTH_INDEX_NAME} from client: {error}")
    url = str(asset.get("browser_download_url") or asset.get("url") or "")
    candidates = [url]
    if asset.get("url") and asset.get("url") != url:
        candidates.append(str(asset["url"]))
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for candidate in candidates:
        if not candidate:
            continue
        request_headers = dict(headers)
        if candidate == asset.get("url"):
            request_headers["Accept"] = "application/octet-stream"
        try:
            response = requests.get(candidate, headers=request_headers, timeout=60)
        except requests.RequestException as error:
            log(f"source check: could not download {MONTH_INDEX_NAME}: {error}")
            continue
        if response.status_code == 200:
            try:
                payload = response.json()
            except ValueError:
                continue
            if isinstance(payload, dict):
                return payload, True
    log(f"source check: {MONTH_INDEX_NAME} in {tag} could not be read")
    return None, True


def _describe_changes(changed_sources: dict[str, dict[str, Any]]) -> str:
    parts: list[str] = []
    for source, diff in sorted(changed_sources.items()):
        counts = []
        if diff.get("added"):
            counts.append(f"+{len(diff['added'])} new")
        if diff.get("changed"):
            counts.append(f"~{len(diff['changed'])} changed")
        if diff.get("removed"):
            counts.append(f"-{len(diff['removed'])} gone")
        if not counts and diff.get("snapshot_only"):
            counts.append("snapshot data changed")
        parts.append(f"{source} ({', '.join(counts) or 'changed'})")
    return "; ".join(parts)


def run_source_check(
    out_dir: Path | str = "data",
    month: str | None = None,
    *,
    repository: str | None = None,
    token: str | None = None,
    api_url: str = API_URL,
    sources: tuple[str, ...] | list[str] | None = None,
    listings: dict[str, Any] | None = None,
    client: GitHubReleaseClient | None = None,
    publish: bool = True,
    log: Callable[[str], None] = print,
    manifest_path: Path | str | None = None,
    options: Options | None = None,
) -> dict[str, Any]:
    """Check listings/snapshot and optionally refresh the month release."""
    out_path = Path(out_dir)
    month_value = validate_month(month or utc_now()[:7])
    tag = month_release_tag(month_value)
    manifest_file = Path(manifest_path) if manifest_path else manifest_path_for(out_path)
    probed_sources = tuple(sources or CHECK_SOURCES)
    if listings is None:
        current_listings = collect_listings(
            probed_sources, out_path, options=options, log=log
        )
    else:
        current_listings = normalise_listings(listings)
    previous = load_manifest(manifest_file)
    previous_sources = (
        previous.get("sources") if isinstance(previous, dict) else {}
    ) or {}
    previous_exists = bool(previous_sources)

    current_snapshot_fp = snapshot_data_fingerprint(out_path)
    resolved_repository = (
        repository
        or (getattr(client, "repository", None) if client is not None else None)
        or default_repository()
    )
    resolved_token = token if token is not None else default_token()
    owns_client = False
    active_client = client
    if active_client is None and resolved_token:
        try:
            active_client = GitHubReleaseClient(
                resolved_repository,
                resolved_token,
                api_url=api_url,
                log=log,
            )
            owns_client = True
        except StorageError as error:
            log(f"source check: GitHub release client not available: {error}")
    try:
        release_index: dict[str, Any] | None = None
        release_exists = False
        if active_client is not None:
            release_index, release_exists = _read_month_index(
                active_client,
                month_value,
                token=resolved_token,
                log=log,
            )
        release_fp = (
            str(release_index.get("snapshot_fingerprint") or "")
            if isinstance(release_index, dict)
            else ""
        )

        # Compare each probed source with the stored manifest.
        prepared: dict[str, dict[str, Any]] = {}
        changed_sources: dict[str, dict[str, Any]] = {}
        changed_source_names: list[str] = []
        for source, current in current_listings.items():
            previous_entry = previous_sources.get(source)
            if not isinstance(previous_entry, dict):
                prepared[source] = current
                continue
            carried = _carry_forward(
                list(previous_entry.get("files") or []),
                list(current.get("files") or []),
            )
            entry = {**current, "files": carried, "fingerprint": listing_fingerprint(carried)}
            prepared[source] = entry
            diff = diff_source(previous_entry, entry)
            if diff["new_or_changed"]:
                changed_sources[source] = diff
                changed_source_names.append(source)

        any_listing_changed = bool(changed_sources)
        if previous_exists:
            previous_fp = str(previous.get("snapshot_fingerprint") or "")
            snapshot_changed = bool(previous_fp) and current_snapshot_fp != previous_fp
            if not any_listing_changed and not snapshot_changed:
                action = "no_change"
            elif any_listing_changed and not snapshot_changed:
                action = "wait_for_collect"
            else:
                action = "publish"
            if snapshot_changed and not any_listing_changed:
                changed_sources["snapshot"] = {
                    "added": [],
                    "changed": [],
                    "removed": [],
                    "snapshot_only": True,
                }
        else:
            snapshot_changed = bool(release_fp) and release_fp != current_snapshot_fp
            if active_client is None:
                # No GitHub client (for example a manual local check): record
                # a baseline and let the next run compare against it.
                action = "baseline"
            elif not release_exists:
                action = "publish"
            elif release_fp and snapshot_changed:
                action = "publish"
            else:
                # Existing release without a stored fingerprint: record the
                # baseline first instead of re-uploading ~54 GB on day one.
                action = "baseline"

        result: dict[str, Any] = {
            "action": action,
            "changed": action in ("publish", "wait_for_collect"),
            "needs_collect": action == "wait_for_collect",
            "published": False,
            "manifest_updated": False,
            "month": month_value,
            "release_tag": tag,
            "snapshot_fingerprint": current_snapshot_fp,
            "changed_sources": {
                source: {
                    "added": diff.get("added") or [],
                    "changed": diff.get("changed") or [],
                    "removed": diff.get("removed") or [],
                    "incomplete": bool(diff.get("incomplete")),
                    "snapshot_only": bool(diff.get("snapshot_only")),
                }
                for source, diff in changed_sources.items()
            },
            "sources": {
                source: {
                    "fingerprint": entry.get("fingerprint"),
                    "files": len(entry.get("files") or []),
                    "incomplete": bool(entry.get("incomplete")),
                    "errors": entry.get("errors") or [],
                    "notes": entry.get("notes") or [],
                }
                for source, entry in prepared.items()
            },
        }

        now = utc_now()
        if action == "no_change":
            last_checked = str((previous or {}).get("checked_at") or "the last refresh")
            result["summary"] = (
                f"No new data. Source listings are unchanged since {last_checked}. "
                f"Check time: {now}. No release was rebuilt and nothing was committed."
            )
            return result

        if action == "wait_for_collect":
            description = _describe_changes(changed_sources)
            result["summary"] = (
                f"New source files found ({description}), but the committed data snapshot "
                "has not changed since the last release. No stale release was published. "
                "The daily collection will download the files, then the refresh will publish them."
            )
            return result

        merged_sources: dict[str, Any] = {}
        for source, entry in previous_sources.items():
            if source not in prepared and isinstance(entry, dict):
                merged_sources[source] = entry
        for source, entry in prepared.items():
            merged_sources[source] = entry

        def build_manifest(*, release_updated_at: str = "") -> dict[str, Any]:
            return {
                "version": 1,
                "checked_at": now,
                "month": month_value,
                "release_tag": tag,
                "snapshot_fingerprint": current_snapshot_fp,
                "release": {
                    "tag": tag,
                    "updated_at": release_updated_at,
                },
                "sources": merged_sources,
            }

        if action == "baseline":
            _write_json(manifest_file, build_manifest())
            result["manifest_updated"] = True
            result["action"] = "baseline"
            result["summary"] = (
                f"No new data to publish. Recorded the source listing baseline for "
                f"{len(prepared)} source(s) at {now}. No release was rebuilt."
            )
            return result

        # action == "publish"
        if not publish:
            description = _describe_changes(changed_sources)
            result["summary"] = (
                f"New data found ({description or 'snapshot data changed'}). "
                f"Month release {tag} would be rebuilt from the committed snapshot."
            )
            return result

        built = build_month_snapshot(
            out_path,
            month_value,
            repository=resolved_repository,
            token=resolved_token,
            api_url=api_url,
            replace=True,
            log=log,
            client=active_client,
        )
        result["published"] = not bool(built.get("skipped"))
        result["release"] = built
        _write_json(
            manifest_file,
            build_manifest(release_updated_at=str(built.get("updated_at") or now)),
        )
        result["manifest_updated"] = True
        description = _describe_changes(changed_sources) or "snapshot data changed"
        result["summary"] = (
            f"New data found ({description}). Rebuilt month release {tag} in place from "
            f"the committed snapshot and refreshed its date to {str(built.get('updated_at') or now)}."
        )
        return result
    finally:
        if owns_client and active_client is not None:
            active_client.close()


def markdown_summary(result: dict[str, Any]) -> str:
    lines = [
        "## Daily source check",
        "",
        str(result.get("summary") or ""),
        "",
        f"- Action: `{result.get('action')}`",
        f"- Month release: `{result.get('release_tag')}`",
        f"- Rebuilt and published: `{'yes' if result.get('published') else 'no'}`",
        f"- Stored manifest updated: `{'yes' if result.get('manifest_updated') else 'no'}`",
    ]
    changed = result.get("changed_sources") or {}
    if changed:
        lines.extend(["", "### New or changed source files", ""])
        for source, diff in sorted(changed.items()):
            added = diff.get("added") or []
            changed_files = diff.get("changed") or []
            removed = diff.get("removed") or []
            if diff.get("snapshot_only"):
                lines.append(f"- `{source}`: committed snapshot data changed")
                continue
            lines.append(
                f"- `{source}`: {len(added)} new, {len(changed_files)} changed, "
                f"{len(removed)} removed"
                + (" (listing probe incomplete)" if diff.get("incomplete") else "")
            )
            for label, values in (
                ("new", added),
                ("changed", changed_files),
                ("removed", removed),
            ):
                for url in values[:5]:
                    lines.append(f"  - {label}: `{url}`")
    incomplete = [
        source
        for source, info in (result.get("sources") or {}).items()
        if isinstance(info, dict) and info.get("incomplete")
    ]
    if incomplete:
        lines.extend(
            [
                "",
                "Listing probes incomplete for: " + ", ".join(f"`{name}`" for name in incomplete),
            ]
        )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m nhs_public_data.source_check",
        description=(
            "Check source listings cheaply and refresh the current month release "
            "only when the listings and committed snapshot show new data."
        ),
    )
    parser.add_argument("--out-dir", default="data", help="snapshot output folder")
    parser.add_argument("--month", default=None, help="month YYYY-MM (default: current UTC month)")
    parser.add_argument("--repository", default=None, help="GitHub repo owner/name")
    parser.add_argument("--token", default=None, help="GitHub token (default: GITHUB_TOKEN)")
    parser.add_argument("--api-url", default=None, help="GitHub API base URL (mirrors/tests)")
    parser.add_argument(
        "--sources",
        default="",
        help="comma-separated source subset for a manual check (default: all sources)",
    )
    parser.add_argument("--manifest", default=None, help=f"stored manifest path (default: OUT_DIR/{MANIFEST_NAME})")
    parser.add_argument(
        "--no-publish",
        action="store_true",
        help="run the check only; do not rebuild any release or write the manifest",
    )
    parser.add_argument("--save-listings", default=None, help="write probed source listings to this JSON file")
    parser.add_argument("--apply", default=None, help="use saved source listings instead of probing again")
    parser.add_argument("--json-out", default=None, help="write the check result summary JSON here")
    return parser


def _append_step_summary(result: dict[str, Any]) -> None:
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if not target:
        return
    try:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(markdown_summary(result))
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    sources = tuple(item.strip() for item in str(args.sources or "").split(",") if item.strip()) or None
    listings: dict[str, Any] | None = None
    if args.apply:
        payload = json.loads(Path(args.apply).read_text(encoding="utf-8"))
        listings = payload.get("sources") if isinstance(payload, dict) and "sources" in payload else payload
        if not isinstance(listings, dict):
            raise SystemExit(f"{args.apply} does not hold source listings")
        if sources is None:
            sources = tuple(listings)
    else:
        listings = collect_listings(sources, args.out_dir)
        if args.save_listings:
            _write_json(
                Path(args.save_listings),
                {
                    "version": 1,
                    "saved_at": utc_now(),
                    "sources": listings,
                },
            )
    result = run_source_check(
        args.out_dir,
        args.month,
        repository=args.repository,
        token=args.token,
        api_url=args.api_url or API_URL,
        sources=sources,
        listings=listings,
        publish=not args.no_publish,
        log=lambda message: print(message, flush=True),
        manifest_path=args.manifest,
    )
    print(result["summary"], flush=True)
    if args.json_out:
        _write_json(Path(args.json_out), result)
    _append_step_summary(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
