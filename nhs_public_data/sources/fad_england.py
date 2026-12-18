"""Collect additional England health-related pages listed by Facts and Dimensions.

The existing sources cover the main statistical work areas.  This source walks
the remaining official England/UK source pages selected from the F&D catalogue
and discovers direct data files on them.  Files are downloaded through the
shared cache and parsed with the one long schema.  A page with no file, a block,
or an oversized file is recorded in the report instead of being dropped.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import requests

from ..core import Collector
from ..http import FetchError, url_filename
from ..periods import parse_period

PAGES_PATH = Path(__file__).resolve().parent.parent / "fad_pages.json"
DATA_EXTENSIONS = (".csv", ".xlsx", ".xls", ".ods", ".zip")
MAX_FILES_PER_PAGE = 6
MAX_CANDIDATES_PER_PAGE = 16
MAX_PUBLICATION_PAGES = 2
MAX_FOLLOW_LINKS = 4
MAX_TOTAL_FILES = 900
HEAD_SIZE_LIMIT_BYTES = 20 * 1024 * 1024


def _slug(value: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return text or "page"


def _links(base_url: str, text: str) -> list[str]:
    links: list[str] = []
    for match in re.finditer(r"""(?:href|src)\s*=\s*["']([^"']+)["']""", text, re.I):
        raw = html.unescape(match.group(1)).strip()
        if not raw or raw.startswith(("javascript:", "mailto:", "#")):
            continue
        absolute = urljoin(base_url, raw)
        cleaned = absolute.split("#")[0].strip()
        if cleaned and cleaned not in links:
            links.append(cleaned)
    return links


def _is_data_url(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if any(path.endswith(ext) for ext in DATA_EXTENSIONS):
        return True
    uri = (parse_qs(parsed.query).get("uri") or [""])[0].lower()
    return any(uri.endswith(ext) for ext in DATA_EXTENSIONS)


def _period_sort(url: str) -> tuple[int, int, int]:
    name = url_filename(url)
    period = parse_period(name)
    if period is not None:
        end, start, weight = period.sort_key()
        return (end.toordinal(), start.toordinal(), weight)
    return (0, 0, 0)


def _period_key(url: str) -> tuple[int, int, int, str]:
    name = url_filename(url)
    return (*_period_sort(url), name.lower())


def _select_files(urls: list[str], limit: int = MAX_CANDIDATES_PER_PAGE) -> list[str]:
    unique = [u for u in dict.fromkeys(urls) if _is_data_url(u)]
    unique.sort(key=_period_key, reverse=True)
    return unique[:limit]


def _head_size(collector: Collector, url: str) -> int | None:
    """Return Content-Length for archive/spreadsheet files before downloading."""
    try:
        response = collector.fetcher.session.head(
            url,
            headers={"User-Agent": "nhs-public-data/1.0 (open-data collection; OGL v3.0)"},
            timeout=collector.options.timeout,
            allow_redirects=True,
        )
        if response.status_code >= 400:
            return None
        length = response.headers.get("Content-Length")
        return int(length) if length is not None else None
    except (requests.RequestException, ValueError):
        return None


def _discover_ons(collector: Collector, url: str) -> tuple[list[str], list[str]]:
    html_text = collector.fetcher.get_text(url)
    files = [u for u in _links(url, html_text) if _is_data_url(u)]
    return _select_files(files), []


def _discover_html(collector: Collector, url: str) -> tuple[list[str], list[str]]:
    html_text = collector.fetcher.get_text(url)
    files = [u for u in _links(url, html_text) if _is_data_url(u)]
    return _select_files(files), []


def _govuk_attachments(payload: dict) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []

    def walk(value: object) -> None:
        if isinstance(value, dict):
            candidate = value.get("url")
            if isinstance(candidate, str) and _is_data_url(candidate):
                found.append(
                    {
                        "url": candidate,
                        "size": value.get("file_size"),
                        "title": value.get("title") or value.get("filename") or "",
                    }
                )
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(payload.get("details") or {})
    return found


def _discover_govuk(collector: Collector, url: str) -> tuple[list[str], list[str]]:
    parsed = urlparse(url)
    api_url = "https://www.gov.uk/api/content" + parsed.path.rstrip("/")
    payload = collector.fetcher.get_json(api_url)
    notes: list[str] = []
    # Follow redirects recorded by the content API.
    if payload.get("document_type") == "redirect":
        target = str(payload.get("redirect_url") or "")
        if target:
            target_path = urlparse(target).path.rstrip("/")
            if target_path:
                payload = collector.fetcher.get_json("https://www.gov.uk/api/content" + target_path)
                notes.append(f"followed GOV.UK redirect to {target_path}")
    attachments = _govuk_attachments(payload)
    if not attachments:
        documents = list((payload.get("links") or {}).get("documents") or [])
        documents.sort(key=lambda item: str(item.get("public_updated_at") or ""), reverse=True)
        for document in documents[:2]:
            base_path = str(document.get("base_path") or "")
            if not base_path:
                continue
            try:
                doc_payload = collector.fetcher.get_json(
                    "https://www.gov.uk/api/content" + base_path
                )
            except FetchError as error:
                notes.append(f"document {base_path}: {error}")
                continue
            attachments.extend(_govuk_attachments(doc_payload))
            if len(attachments) >= MAX_FILES_PER_PAGE:
                break
    seen: dict[str, dict[str, object]] = {}
    for item in attachments:
        seen[str(item["url"])] = item

    def govuk_key(item: dict[str, object]) -> tuple:
        period_key = _period_sort(str(item["url"]))
        size = item.get("size")
        try:
            size_value = int(size) if size is not None else 0
        except (TypeError, ValueError):
            size_value = 0
        return tuple(-value for value in period_key) + (size_value, str(item["url"]).lower())

    ordered = sorted(seen.values(), key=govuk_key)
    files = [str(item["url"]) for item in ordered[:MAX_CANDIDATES_PER_PAGE]]
    return files, notes


def _discover_england(collector: Collector, url: str) -> tuple[list[str], list[str]]:
    parsed = urlparse(url)
    slug = [part for part in parsed.path.split("/") if part][-1] if parsed.path.strip("/") else ""
    notes: list[str] = []
    if not slug:
        return [], ["NHS England URL has no page slug"]
    try:
        payload = collector.fetcher.get_json(
            "https://www.england.nhs.uk/wp-json/wp/v2/pages",
            params={"slug": slug, "per_page": 5, "_fields": "id,link,title,content"},
        )
    except FetchError as error:
        return [], [str(error)]
    if not payload:
        return [], [f"no NHS England page found for slug {slug}"]
    page = payload[0]
    content = str((page.get("content") or {}).get("rendered") or "")
    page_url = str(page.get("link") or url)
    files = [u for u in _links(page_url, content) if _is_data_url(u)]
    # Some landing pages link to subpages that hold the files.  Follow a few
    # same-section links when no direct file links are present.
    if not files:
        subpages = [
            link
            for link in _links(page_url, content)
            if urlparse(link).netloc == parsed.netloc
            and urlparse(link).path.startswith(parsed.path.rstrip("/") + "/")
            and link.rstrip("/") != url.rstrip("/")
        ]
        for sub_url in subpages[:MAX_FOLLOW_LINKS]:
            try:
                sub_html = collector.fetcher.get_text(sub_url)
            except FetchError as error:
                notes.append(f"subpage {sub_url}: {error}")
                continue
            files.extend(u for u in _links(sub_url, sub_html) if _is_data_url(u))
            if len(files) >= MAX_FILES_PER_PAGE:
                break
    return _select_files(files), notes


def _discover_nhsbsa_collection(collector: Collector, url: str) -> tuple[list[str], list[str]]:
    html_text = collector.fetcher.get_text(url)
    base_path = urlparse(url).path.rstrip("/")
    publications = []
    for link in _links(url, html_text):
        parsed = urlparse(link)
        path = parsed.path.rstrip("/")
        if parsed.netloc != urlparse(url).netloc:
            continue
        if path.startswith(base_path + "/") and path != base_path:
            publications.append(link.split("#")[0])
    publications = sorted(set(publications))
    # The publication slugs carry years and month names; newest last.
    publications = sorted(publications, key=lambda link: link.lower(), reverse=True)
    selected_publications = publications[:MAX_PUBLICATION_PAGES]
    notes: list[str] = []
    files: list[str] = []
    for publication in selected_publications:
        try:
            pub_html = collector.fetcher.get_text(publication)
        except FetchError as error:
            notes.append(f"publication {publication}: {error}")
            continue
        files.extend(u for u in _links(publication, pub_html) if _is_data_url(u))
        if len(files) >= MAX_FILES_PER_PAGE:
            break
    return _select_files(files), notes


_ADAPTERS = {
    "ons": _discover_ons,
    "govuk": _discover_govuk,
    "england": _discover_england,
    "nhsbsa_collection": _discover_nhsbsa_collection,
    "html": _discover_html,
}


def collect(collector: Collector, *, pages_path: Path | None = None) -> dict[str, object]:
    path = pages_path or PAGES_PATH
    payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"pages": []}
    definitions = list(payload.get("pages") or [])
    report: dict[str, object] = {
        "source": "fad-england",
        "status": "failed",
        "url": "multiple official England/UK source pages from the F&D catalogue",
        "method": "page discovery with plain HTTP and public APIs",
        "license": "Open Government Licence v3.0 (OGL)",
        "pages_total": len(definitions),
        "pages": [],
        "files": [],
        "rows": 0,
        "skipped_oversize": [],
        "notes": [],
        "error": None,
    }
    page_reports: list[dict[str, object]] = report["pages"]  # type: ignore[assignment]
    all_files: list[dict[str, object]] = report["files"]  # type: ignore[assignment]
    skipped_oversize: list[dict[str, object]] = report["skipped_oversize"]  # type: ignore[assignment]
    total_files = 0
    total_rows = 0
    ok_pages = 0
    empty_pages = 0
    failed_pages = 0
    for index, definition in enumerate(definitions, start=1):
        url = str(definition.get("url") or "")
        adapter = str(definition.get("adapter") or "html")
        page_slug = _slug(urlparse(url).path or url)
        entry: dict[str, object] = {
            "url": url,
            "adapter": adapter,
            "slug": page_slug,
            "catalogue_entries": int(definition.get("entries") or 0),
            "status": "empty",
            "rows": 0,
            "datasets": [],
            "files": [],
            "notes": [],
            "error": None,
        }
        page_reports.append(entry)
        if total_files >= MAX_TOTAL_FILES:
            entry["status"] = "skipped_budget"
            entry["notes"].append("global file budget reached")
            continue
        discover = _ADAPTERS.get(adapter, _discover_html)
        try:
            file_urls, notes = discover(collector, url)
            entry["notes"].extend(notes)  # type: ignore[union-attr]
        except Exception as error:  # noqa: BLE001 - one page must not stop the rest
            entry["status"] = "failed"
            entry["error"] = f"{type(error).__name__}: {error}"
            failed_pages += 1
            collector.log(f"fad-england {page_slug}: FAILED {entry['error']}")
            continue
        if not file_urls:
            entry["status"] = "no_data"
            empty_pages += 1
            entry["notes"].append("no direct CSV/XLSX/XLS/ODS/ZIP file link found")
            collector.log(f"fad-england {page_slug}: no data files")
            continue
        page_rows = 0
        page_files: list[dict[str, object]] = entry["files"]  # type: ignore[assignment]
        datasets: list[str] = entry["datasets"]  # type: ignore[assignment]
        processed = 0
        for file_url in file_urls:
            if total_files >= MAX_TOTAL_FILES:
                entry["notes"].append("global file budget reached during this page")
                break
            if processed >= MAX_FILES_PER_PAGE:
                entry["notes"].append("per-page file cap reached")
                break
            suffix = Path(url_filename(file_url)).suffix.lower()
            if suffix in {".zip", ".ods", ".xls", ".xlsx"}:
                size = _head_size(collector, file_url)
                if size is not None and size > HEAD_SIZE_LIMIT_BYTES:
                    skipped_oversize.append(
                        {
                            "url": file_url,
                            "file_name": url_filename(file_url),
                            "status": "skipped_oversize",
                            "error": f"file is {size} bytes, over the {HEAD_SIZE_LIMIT_BYTES} byte spreadsheet/archive parse guard",
                            "note": "listed as a gap; use the original URL for the full file",
                            "page_url": url,
                        }
                    )
                    skipped_entry = {
                        "url": file_url,
                        "file_name": url_filename(file_url),
                        "format": suffix.lstrip("."),
                        "status": "skipped_oversize",
                        "rows": 0,
                        "error": f"file is {size} bytes, over the {HEAD_SIZE_LIMIT_BYTES} byte spreadsheet/archive parse guard",
                        "note": "listed as a gap; use the original URL for the full file",
                        "dataset": Path(url_filename(file_url)).stem or page_slug,
                    }
                    page_files.append(skipped_entry)
                    all_files.append(skipped_entry)
                    continue
            period = parse_period(url_filename(file_url))
            period_label = period.label if period else "latest"
            dataset = Path(url_filename(file_url)).stem or page_slug
            file_entry = collector.process_download(
                source="fad-england",
                area=page_slug,
                dataset=dataset,
                period_label=period_label,
                url=file_url,
                period=period,
                area_url=url,
            )
            file_entry["dataset"] = dataset
            page_files.append(file_entry)
            all_files.append(file_entry)
            total_files += 1
            processed += 1
            page_rows += int(file_entry.get("rows") or 0)
            if file_entry.get("status") == "skipped_oversize":
                skipped_oversize.append(
                    {
                        "url": file_url,
                        "file_name": url_filename(file_url),
                        "status": "skipped_oversize",
                        "error": file_entry.get("error"),
                        "note": file_entry.get("note"),
                        "page_url": url,
                    }
                )
            if dataset not in datasets and int(file_entry.get("rows") or 0) > 0:
                datasets.append(dataset)
        entry["rows"] = page_rows
        total_rows += page_rows
        statuses = [str(item.get("status") or "") for item in page_files]
        if any(item.get("status") in ("ok", "partial") and int(item.get("rows") or 0) > 0 for item in page_files):
            entry["status"] = "ok"
            ok_pages += 1
        elif statuses and all(status == "skipped_oversize" for status in statuses):
            entry["status"] = "too_big"
            empty_pages += 1
        elif any(status == "failed" for status in statuses):
            entry["status"] = "failed"
            failed_pages += 1
        else:
            entry["status"] = "no_data"
            empty_pages += 1
        collector.log(
            f"fad-england {page_slug}: {entry['status']} {page_rows:,} rows, {len(page_files)} file(s)"
        )
    report["rows"] = total_rows
    report["files_total"] = total_files
    report["pages_ok"] = ok_pages
    report["pages_empty"] = empty_pages
    report["pages_failed"] = failed_pages
    report["datasets_recorded"] = len(collector.datasets)
    if ok_pages:
        report["status"] = "ok"
    elif failed_pages:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    return report
