"""Collect England health-related pages listed by Facts and Dimensions.

The existing sources cover the main statistical work areas.  This source walks
the remaining official England/UK source pages selected from the F&D catalogue
and discovers direct data files on them.  Files are downloaded through the
shared cache and parsed with the one long schema.  A page with no file, a block,
or an oversized file is recorded in the report instead of being dropped.

Very large files (over 300 MB, or compressed workbooks/archives over 20 MB) are
not dropped: the page report queues them with URL, size and metadata for the
scheduled big-file workflow.
"""

from __future__ import annotations

import html
import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import requests

from ..core import Collector
from ..http import FetchError, url_filename
from ..periods import parse_period

PAGES_PATH = Path(__file__).resolve().parent.parent / "fad_pages.json"
DATA_EXTENSIONS = (".csv", ".xlsx", ".xls", ".ods", ".zip")
COMPRESSED_EXTENSIONS = {".zip", ".ods", ".xls", ".xlsx"}
# Files above these sizes are moved to the scheduled big-file workflow so the
# main collection stays inside the GitHub Actions job time limit.  They are
# queued, not dropped.
ROUTE_FILE_BYTES = 300 * 1024 * 1024
ROUTE_COMPRESSED_BYTES = 20 * 1024 * 1024
MIRROR_BASE = "https://nhsd-proxy.openprescribing.net"
GOVUK_API = "https://www.gov.uk/api"
USER_AGENT = "nhs-public-data/1.0 (open-data collection; OGL v3.0)"
FOLLOW_LINK_LIMIT = 25
SUB_PAGE_LIMIT = 15
API_RESULT_LIMIT = 5


def _slug(value: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return text or "page"


def _links(base_url: str, text: str) -> list[str]:
    links: list[str] = []
    for match in re.finditer(
        r"""(?:href|src|data-href|data-src|data-url)\s*=\s*["']([^"']+)["']""",
        text,
        re.I,
    ):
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


def _head_size(collector: Collector, url: str) -> int | None:
    """Return Content-Length before downloading a file, when the server gives it."""
    try:
        response = collector.fetcher.session.head(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=min(collector.options.timeout, 30),
            allow_redirects=True,
        )
        if response.status_code >= 400:
            return None
        length = response.headers.get("Content-Length")
        return int(length) if length is not None else None
    except (requests.RequestException, ValueError):
        return None


def _item(
    url: str,
    *,
    file_name: str = "",
    dataset: str = "",
    period_label: str = "",
    format_hint: str = "",
    download_url: str = "",
) -> dict[str, Any]:
    return {
        "url": url,
        "file_name": file_name,
        "dataset": dataset,
        "period_label": period_label,
        "format_hint": format_hint,
        "download_url": download_url,
    }


def _normalise_items(
    raw: list[Any],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in raw:
        item = dict(value) if isinstance(value, dict) else _item(str(value))
        url = str(item.get("url") or "")
        if not url or url in seen:
            continue
        seen.add(url)
        items.append(item)
    items.sort(key=lambda item: _period_key(str(item.get("url") or "")), reverse=True)
    return items


def _data_links(base_url: str, text: str) -> list[str]:
    return [url for url in _links(base_url, text) if _is_data_url(url)]


# --------------------------------------------------------------------------- #
# Discovery adapters
# --------------------------------------------------------------------------- #


def _discover_ons(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    html_text = collector.fetcher.get_text(url)
    files = _data_links(url, html_text)
    notes: list[str] = []
    if not files:
        # ONS release and dataset pages sometimes link to an intermediate page
        # that holds the download links.  Follow a few same-host data-ish links.
        followed = 0
        for link in _links(url, html_text):
            parsed = urlparse(link)
            if parsed.netloc != urlparse(url).netloc or link.rstrip("/") == url.rstrip("/"):
                continue
            if any(Path(parsed.path).suffix.lower() == ext for ext in DATA_EXTENSIONS + (".pdf", ".html")):
                continue
            lower = link.lower()
            if not any(
                word in lower
                for word in ("/dataset", "/datasets/", "download", "/file", "/edition", "/versions/", "/filter")
            ):
                continue
            followed += 1
            if followed > SUB_PAGE_LIMIT:
                notes.append(f"stopped following ONS subpages after {SUB_PAGE_LIMIT}")
                break
            try:
                sub_html = collector.fetcher.get_text(link)
            except FetchError as error:
                notes.append(f"subpage {link}: {error}")
                continue
            files.extend(_data_links(link, sub_html))
    return [_item(u) for u in files], notes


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


def _govuk_content(collector: Collector, base_path: str, notes: list[str]) -> dict:
    payload = collector.fetcher.get_json(f"{GOVUK_API}/content{base_path}")
    if isinstance(payload, dict) and payload.get("document_type") == "redirect":
        target = str(payload.get("redirect_url") or "")
        target_path = urlparse(target).path.rstrip("/") if target else ""
        if target_path:
            payload = collector.fetcher.get_json(f"{GOVUK_API}/content{target_path}")
            notes.append(f"followed GOV.UK redirect {base_path} -> {target_path}")
    return payload if isinstance(payload, dict) else {}


def _discover_govuk(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    notes: list[str] = []
    found: list[dict[str, object]] = []
    if path.startswith("/search") or path.startswith("/government/search"):
        params = parse_qs(parsed.query)
        query = (
            (params.get("keywords") or params.get("q") or params.get("query") or [""])[0]
        ).strip()
        if not query:
            return [], ["GOV.UK search URL has no query"]
        search = collector.fetcher.get_json(
            f"{GOVUK_API}/search.json",
            params={"q": query, "count": 10, "fields": "link,title,public_timestamp,format"},
        )
        results = (search.get("results") if isinstance(search, dict) else None) or []
        for index, result in enumerate(results[:10]):
            link = str(result.get("link") or "")
            if not link:
                continue
            try:
                payload = _govuk_content(collector, link, notes)
            except FetchError as error:
                notes.append(f"search result {link}: {error}")
                continue
            found.extend(_govuk_attachments(payload))
            if index >= 4 and found:
                break
        return _govuk_item_list(found), notes

    payload = _govuk_content(collector, path, notes)
    attachments = _govuk_attachments(payload)
    if not attachments:
        documents = list((payload.get("links") or {}).get("documents") or [])
        if not documents:
            documents = list((payload.get("details") or {}).get("documents") or [])
        documents.sort(key=lambda item: str(item.get("public_updated_at") or ""), reverse=True)
        if len(documents) > FOLLOW_LINK_LIMIT:
            notes.append(f"followed the newest {FOLLOW_LINK_LIMIT} of {len(documents)} GOV.UK documents")
        for document in documents[:FOLLOW_LINK_LIMIT]:
            base_path = str(document.get("base_path") or "")
            if not base_path:
                continue
            try:
                doc_payload = _govuk_content(collector, base_path, notes)
            except FetchError as error:
                notes.append(f"document {base_path}: {error}")
                continue
            attachments.extend(_govuk_attachments(doc_payload))
    return _govuk_item_list(attachments), notes


_MONTH_WORDS = (
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
)
_MONTH_PATTERN = "|".join(_MONTH_WORDS)
_PERIOD_TOKEN_RE = re.compile(
    r"(?i)\b(?:19|20)\d{2}[-_/]\d{1,2}[-_/]\d{1,2}\b"
    r"|\b(?:19|20)\d{2}[-_/]\d{2}\b"
    r"|\b\d{1,2}[-_/ ]?(?:" + _MONTH_PATTERN + r")[-_/ ]?(?:19|20)\d{4}\b"
    r"|\b\d{1,2}[-_/ ]?(?:" + _MONTH_PATTERN + r")[-_/ ]?(?:19|20)\d{2}\b"
    r"|\b(?:" + _MONTH_PATTERN + r")[-_/ ]?(?:19|20)\d{2}\b"
    r"|\b(?:19|20)\d{2}[-_/ ]?(?:" + _MONTH_PATTERN + r")\b"
    r"|\b(?:19|20)\d{6}\b"
    r"|\b(?:19|20)\d{2}\s*[-_/]\s*\d{2}\b"
    r"|\b(?:19|20)\d{2}\b"
    r"|\b\d{1,2}[-_/]\d{1,2}[-_/](?:\d{4}|\d{2})\b"
    r"|\b(?:q[1-4]|quarter\s*[1-4])\b"
    r"|\b(?:" + _MONTH_PATTERN + r")\b"
)
_FORMAT_RANK = {".csv": 0, ".xlsx": 1, ".ods": 2, ".xls": 3, ".zip": 4}


def _series_key(url: str) -> str:
    stem = Path(url_filename(url)).stem.lower().replace("_", " ")
    text = _PERIOD_TOKEN_RE.sub(" ", stem)
    text = re.sub(r"(?i)(?:revised|final|provisional|updated|update|v\d+)", " ", text)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _govuk_period_rank(url: str) -> tuple[int, int, int]:
    name = url_filename(url)
    period = parse_period(name)
    if period is not None:
        end, start, weight = period.sort_key()
        return (end.toordinal(), start.toordinal(), weight)
    stem = Path(name).stem
    match = re.search(r"\b((?:19|20)\d{2})(\d{2})(\d{2})\b", stem)
    if match:
        try:
            value = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            return (value.toordinal(), value.toordinal(), 0)
        except ValueError:
            pass
    match = re.search(r"\b((?:19|20)\d{2})(\d{2})\b", stem)
    if match and 1 <= int(match.group(2)) <= 12:
        try:
            value = date(int(match.group(1)), int(match.group(2)), 1)
            return (value.toordinal(), value.toordinal(), 0)
        except ValueError:
            pass
    match = re.search(rf"(?i)(\d{{1,2}})\s*({_MONTH_PATTERN})\s*((?:19|20)\d{{2}})", stem)
    if match:
        month = _MONTH_NUMBERS.get(match.group(2).lower())
        if month:
            try:
                value = date(int(match.group(3)), month, int(match.group(1)))
                return (value.toordinal(), value.toordinal(), 0)
            except ValueError:
                pass
    match = re.search(r"(?i)\b(?:19|20)\d{2}\b", stem)
    if match:
        value = date(int(match.group(0)), 12, 31)
        return (value.toordinal(), value.toordinal(), 0)
    return (0, 0, 0)


_MONTH_NUMBERS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _newest_per_series(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the newest published edition of each GOV.UK table series.

    Older editions stay on GOV.UK (their links are in the report notes); every
    historical edition of long-running collections would be thousands of
    duplicate tables and blow both the run time limit and the repository size.
    """
    dated_groups: dict[str, list[dict[str, Any]]] = {}
    undated: list[dict[str, Any]] = []
    seen_undated: set[str] = set()
    for item in items:
        url = str(item.get("url") or "")
        rank = _govuk_period_rank(url)
        if rank == (0, 0, 0):
            key = url_filename(url).lower()
            if key in seen_undated:
                continue
            seen_undated.add(key)
            undated.append(item)
            continue
        key = _series_key(url) or url_filename(url).lower()
        dated_groups.setdefault(key, []).append(item)
    kept: list[dict[str, Any]] = list(undated)
    for group in dated_groups.values():
        group.sort(
            key=lambda item: (
                tuple(-value for value in _govuk_period_rank(str(item.get("url") or ""))),
                _FORMAT_RANK.get(Path(urlparse(str(item.get("url") or "")).path).suffix.lower(), 9),
                str(item.get("url") or ""),
            )
        )
        newest = _govuk_period_rank(str(group[0].get("url") or ""))
        for item in group:
            if _govuk_period_rank(str(item.get("url") or "")) == newest:
                kept.append(item)
    kept.sort(
        key=lambda item: (
            tuple(-value for value in _govuk_period_rank(str(item.get("url") or ""))),
            str(item.get("url") or "").lower(),
        )
    )
    return kept


def _govuk_item_list(attachments: list[dict[str, object]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    seen_urls: set[str] = set()
    for item in attachments:
        url = str(item.get("url") or "")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        name = url_filename(url).lower()
        # Documents arrive newest first, so the first file with a given name
        # is the newest edition of that table.
        if name in seen_names:
            continue
        seen_names.add(name)
        items.append(
            _item(
                url,
                file_name=url_filename(url),
                dataset=Path(url_filename(url)).stem,
            )
        )
    return _newest_per_series(items)


def _wp_page_by_slug(collector: Collector, slug: str, subtype: str = "pages") -> dict | None:
    try:
        payload = collector.fetcher.get_json(
            f"https://www.england.nhs.uk/wp-json/wp/v2/{subtype}",
            params={"slug": slug, "per_page": 5, "_fields": "id,link,title,content"},
        )
    except FetchError:
        return None
    if isinstance(payload, list) and payload:
        return payload[0] if isinstance(payload[0], dict) else None
    return None


def _discover_england(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    notes: list[str] = []
    contents: list[tuple[str, str]] = []
    if params.get("s"):
        query = (params.get("s") or [""])[0]
        try:
            results = collector.fetcher.get_json(
                "https://www.england.nhs.uk/wp-json/wp/v2/search",
                params={"search": query, "per_page": 5},
            )
        except FetchError as error:
            return [], [str(error)]
        for result in results if isinstance(results, list) else []:
            subtype = str(result.get("subtype") or "page")
            plural = {"page": "pages", "document": "documents", "post": "posts"}.get(subtype, subtype + "s")
            item_url = str(result.get("url") or "")
            page = _wp_page_by_slug(collector, item_url.rstrip("/").rsplit("/", 1)[-1], plural)
            if page:
                content = str((page.get("content") or {}).get("rendered") or "")
                contents.append((str(page.get("link") or item_url), content))
        if not contents:
            return [], [f"no NHS England search result content for {query}"]
    else:
        slug = [part for part in parsed.path.split("/") if part][-1] if parsed.path.strip("/") else ""
        if not slug:
            return [], ["NHS England URL has no page slug"]
        page = _wp_page_by_slug(collector, slug, "pages")
        if page is None:
            page = _wp_page_by_slug(collector, slug, "documents")
        if page is None:
            try:
                results = collector.fetcher.get_json(
                    "https://www.england.nhs.uk/wp-json/wp/v2/search",
                    params={"search": slug.replace("-", " "), "per_page": 3},
                )
            except FetchError as error:
                return [], [str(error)]
            for result in results if isinstance(results, list) else []:
                subtype = str(result.get("subtype") or "page")
                plural = {"page": "pages", "document": "documents", "post": "posts"}.get(subtype, subtype + "s")
                item_url = str(result.get("url") or "")
                found = _wp_page_by_slug(collector, item_url.rstrip("/").rsplit("/", 1)[-1], plural)
                if found:
                    contents.append((str(found.get("link") or item_url), str((found.get("content") or {}).get("rendered") or "")))
        else:
            contents.append((str(page.get("link") or url), str((page.get("content") or {}).get("rendered") or "")))
        if not contents:
            return [], [f"no NHS England page found for slug {slug}"]
    files: list[str] = []
    for page_url, content in contents:
        direct = _data_links(page_url, content)
        files.extend(direct)
        if not direct:
            subpages = [
                link
                for link in _links(page_url, content)
                if urlparse(link).netloc == parsed.netloc
                and link.rstrip("/") != url.rstrip("/")
            ]
            followed = 0
            for sub_url in subpages:
                if followed >= SUB_PAGE_LIMIT:
                    break
                sub_slug = sub_url.rstrip("/").rsplit("/", 1)[-1]
                if not sub_slug or "." in sub_slug:
                    continue
                sub_page = _wp_page_by_slug(collector, sub_slug, "pages") or _wp_page_by_slug(collector, sub_slug, "documents")
                if not sub_page:
                    continue
                followed += 1
                sub_content = str((sub_page.get("content") or {}).get("rendered") or "")
                files.extend(_data_links(str(sub_page.get("link") or sub_url), sub_content))
    return [_item(u) for u in files], notes


def _discover_nhs_digital(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    mirror_url = url
    if parsed.hostname == "digital.nhs.uk":
        mirror_url = MIRROR_BASE + (parsed.path or "/")
        if parsed.query:
            mirror_url += "?" + parsed.query
    notes: list[str] = []
    html_text = ""
    try:
        html_text = collector.fetcher.get_text(mirror_url)
        if parsed.hostname != "digital.nhs.uk":
            notes.append("read through public NHSD page route")
    except FetchError as error:
        if mirror_url != url:
            try:
                html_text = collector.fetcher.get_text(url)
                notes.append(f"mirror page failed ({error}); direct page worked")
            except FetchError as direct_error:
                return [], [f"direct page: {direct_error}; mirror page: {error}"]
        else:
            return [], [str(error)]
    base = mirror_url if parsed.hostname == "digital.nhs.uk" else url
    links = _links(base, html_text)
    files: list[dict[str, Any]] = []
    for link in links:
        link_parsed = urlparse(link)
        if link_parsed.hostname == urlparse(MIRROR_BASE).hostname:
            canonical = "https://digital.nhs.uk" + (link_parsed.path or "/")
            if link_parsed.query:
                canonical += "?" + link_parsed.query
            download_url = link if link_parsed.path.startswith("/binaries") or "/media" in link_parsed.path else canonical
            target = canonical
        else:
            download_url = link
            target = link
        if not _is_data_url(target):
            continue
        files.append(
            _item(
                target,
                file_name=url_filename(target),
                dataset=Path(url_filename(target)).stem,
                download_url=download_url,
                format_hint=Path(urlparse(target).path).suffix.lower().lstrip("."),
            )
        )
    if not files:
        # Some landing pages link to subpages with the data files.
        followed = 0
        for link in links:
            if not link.startswith(MIRROR_BASE) or any(_is_data_url(link) for _ in [link]):
                continue
            path = urlparse(link).path
            if any(Path(path).suffix.lower() == ext for ext in DATA_EXTENSIONS + (".pdf",)):
                continue
            if not any(word in path.lower() for word in ("report", "statistic", "download", "data", "publication", "guidance")):
                continue
            followed += 1
            if followed > SUB_PAGE_LIMIT:
                break
            try:
                sub_html = collector.fetcher.get_text(link)
            except FetchError as error:
                notes.append(f"subpage {link}: {error}")
                continue
            for sub_link in _links(link, sub_html):
                sub_parsed = urlparse(sub_link)
                if sub_parsed.hostname == urlparse(MIRROR_BASE).hostname:
                    canonical = "https://digital.nhs.uk" + (sub_parsed.path or "/")
                    if sub_parsed.query:
                        canonical += "?" + sub_parsed.query
                    dl = sub_link if sub_parsed.path.startswith("/binaries") or "/media" in sub_parsed.path else canonical
                    target = canonical
                else:
                    dl = sub_link
                    target = sub_link
                if _is_data_url(target):
                    files.append(
                        _item(
                            target,
                            file_name=url_filename(target),
                            dataset=Path(url_filename(target)).stem,
                            download_url=dl,
                            format_hint=Path(urlparse(target).path).suffix.lower().lstrip("."),
                        )
                    )
    return files, notes


def _geoportal_csv_item(item_id: str, title: str, host: str = "https://geoportal.statistics.gov.uk") -> dict[str, Any]:
    dataset = _slug(title)
    period = parse_period(title)
    download_url = f"{host}/api/download/v1/items/{item_id}/csv?layers=0"
    return _item(
        download_url,
        file_name=f"{dataset}.csv",
        dataset=dataset,
        period_label=period.label if period else "",
        format_hint="csv",
    )


def _discover_geoportal(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    notes: list[str] = []
    host = f"{parsed.scheme}://{parsed.netloc}"
    api = f"{host}/api/search/v1/collections/dataset/items"
    if parsed.path.startswith("/search") or not parsed.path.startswith("/datasets/"):
        params = parse_qs(parsed.query)
        query = (params.get("q") or [""])[0].strip()
        if not query:
            tags = (params.get("tags") or params.get("categories") or [""])[0]
            query = unquote(tags).replace("/", " ").replace(",", " ").strip()
        if not query:
            return [], ["geoportal search URL has no query"]
        payload = collector.fetcher.get_json(api, params={"q": query, "limit": API_RESULT_LIMIT})
        features = (payload.get("features") if isinstance(payload, dict) else None) or []
        items = []
        for feature in features[:API_RESULT_LIMIT]:
            properties = feature.get("properties") or {}
            title = str(properties.get("title") or properties.get("name") or "")
            item_id = str(feature.get("id") or properties.get("id") or "")
            if not title or not item_id:
                continue
            items.append(_geoportal_csv_item(item_id, title, host))
        if not items:
            notes.append(f"geoportal search returned no dataset for query {query!r}")
        return items, notes

    html_text = collector.fetcher.get_text(url)
    item_id = ""
    title = ""
    match = re.search(r'window\.__SITE="([^"]+)"', html_text)
    if match:
        try:
            site = json.loads(unquote(match.group(1)))
            item = ((site.get("site") or {}).get("item") or site.get("item") or {})
            item_id = str(item.get("id") or "")
            title = str(item.get("title") or item.get("name") or "")
        except (ValueError, json.JSONDecodeError):
            pass
    if not item_id:
        slug = parsed.path.rstrip("/").rsplit("/", 1)[-1]
        query = " ".join(
            word for word in re.split(r"[-_]+", unquote(slug)) if word and word not in {"ons", "explore"}
        )
        try:
            payload = collector.fetcher.get_json(api, params={"q": query, "limit": 3})
            features = (payload.get("features") if isinstance(payload, dict) else None) or []
            if features:
                feature = features[0]
                item_id = str(feature.get("id") or "")
                properties = feature.get("properties") or {}
                title = str(properties.get("title") or properties.get("name") or query)
        except FetchError as error:
            notes.append(str(error))
    if not item_id:
        return [], ["geoportal dataset page has no readable item id"]
    if not title:
        title = urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    return [_geoportal_csv_item(item_id, title, host)], notes


def _discover_arcgis_hub(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    query = (params.get("q") or params.get("query") or [""])[0].strip()
    if not query:
        return [], ["ArcGIS Hub search URL has no query"]
    host = "https://hub.arcgis.com"
    if parsed.path.startswith("/datasets"):
        query = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    try:
        payload = collector.fetcher.get_json(
            f"{host}/api/search/v1/collections/dataset/items",
            params={"q": query, "limit": API_RESULT_LIMIT},
        )
    except FetchError as error:
        return [], [str(error)]
    features = (payload.get("features") if isinstance(payload, dict) else None) or []
    items: list[dict[str, Any]] = []
    for feature in features[:API_RESULT_LIMIT]:
        properties = feature.get("properties") or {}
        title = str(properties.get("title") or properties.get("name") or "")
        item_id = str(feature.get("id") or properties.get("id") or "")
        if not item_id or not title:
            continue
        dataset = _slug(title)
        period = parse_period(title)
        download_url = f"{host}/api/download/v1/items/{item_id}/csv?layers=0"
        items.append(
            _item(
                download_url,
                file_name=f"{dataset}.csv",
                dataset=dataset,
                period_label=period.label if period else "",
                format_hint="csv",
            )
        )
    return items, []


def _discover_obr(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    html_text = collector.fetcher.get_text(url)
    links: list[str] = []
    for link in _links(url, html_text):
        if "/download/" in link and link not in links:
            links.append(link.split("?")[0])
    items: list[dict[str, Any]] = []
    notes: list[str] = []
    for link in links:
        try:
            response = collector.fetcher.session.head(
                link,
                headers={"User-Agent": USER_AGENT},
                timeout=min(collector.options.timeout, 30),
                allow_redirects=True,
            )
        except requests.RequestException as error:
            notes.append(f"OBR {link}: {error}")
            continue
        final = str(getattr(response, "url", "") or link)
        content_type = str(response.headers.get("Content-Type") or "").lower()
        ext = Path(urlparse(final).path).suffix.lower()
        if not (_is_data_url(final) or ext in DATA_EXTENSIONS or any(
            marker in content_type for marker in ("spreadsheet", "excel", "csv", "zip")
        )):
            continue
        file_name = url_filename(final) if _is_data_url(final) else url_filename(link)
        items.append(
            _item(
                final,
                file_name=file_name,
                dataset=Path(file_name).stem or "obr-data",
                period_label="",
                format_hint=Path(urlparse(final).path).suffix.lower().lstrip("."),
            )
        )
    if not items:
        notes.append("OBR data page links resolve to no CSV/XLSX/XLS/ODS/ZIP file")
    return items, notes


def _nomis_factor(name: str, dataset_id: str) -> dict[str, Any]:
    period = parse_period(name)
    download_url = (
        f"https://www.nomisweb.co.uk/api/v01/dataset/{dataset_id}.data.csv"
        "?time=latest&measures=20100"
    )
    return _item(
        download_url,
        file_name=f"{dataset_id}.csv",
        dataset=_slug(name),
        period_label=period.label if period else "latest",
        format_hint="csv",
    )


def _nomis_datasets(collector: Collector) -> list[dict]:
    cached = getattr(collector, "_nomis_datasets", None)
    if cached is not None:
        return cached
    payload = collector.fetcher.get_json(
        "https://www.nomisweb.co.uk/api/v01/dataset/def.sdmx.json"
    )
    keyfamilies = (((payload or {}).get("structure") or {}).get("keyfamilies") or {}).get("keyfamily") or []
    datasets = [item for item in keyfamilies if isinstance(item, dict) and item.get("id")]
    setattr(collector, "_nomis_datasets", datasets)
    return datasets


def _nomis_resolve_slug(collector: Collector, slug: str) -> tuple[str, str]:
    slug = slug.lower()
    token = re.sub(r"^c2021", "", slug)
    token_upper = token.upper()
    page_title = ""
    try:
        html_text = collector.fetcher.get_text(f"https://www.nomisweb.co.uk/datasets/{slug}")
        match = re.search(r"<title>([^<]+)</title>", html_text, re.I)
        if match:
            page_title = html.unescape(match.group(1)).strip()
        meta = re.search(r'<div class="meta-content">(.*?)</div>', html_text, re.I | re.S)
        if meta:
            page_title = re.sub(r"<[^>]+>", " ", meta.group(1)).strip() or page_title
    except FetchError:
        pass
    try:
        datasets = _nomis_datasets(collector)
    except FetchError:
        datasets = []
    # Direct token match, for example TS037 or RM057.
    if token_upper:
        for item in datasets:
            name = str((item.get("name") or {}).get("value") if isinstance(item.get("name"), dict) else item.get("name") or "")
            upper = name.upper()
            if upper.startswith(token_upper + " ") or upper.startswith(token_upper + "-") or upper.startswith(token_upper + " -"):
                return str(item["id"]), name
    # Title / slug word match against Nomis dataset names.
    words = [
        word
        for word in re.findall(r"[a-z0-9]+", f"{slug} {page_title}".lower())
        if len(word) > 3 and word not in {"nomis", "official", "labour", "market", "statistics", "dataset", "census"}
    ]
    if words:
        best: tuple[int, str, str] | None = None
        for item in datasets:
            name = str((item.get("name") or {}).get("value") if isinstance(item.get("name"), dict) else item.get("name") or "")
            lower = name.lower()
            score = sum(1 for word in words if word in lower)
            if score and (best is None or score > best[0]):
                best = (score, str(item["id"]), name)
        if best and best[0] >= min(2, len(words)):
            return best[1], best[2]
    return "", page_title or slug


def _discover_nomis(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    notes: list[str] = []
    items: list[dict[str, Any]] = []
    if params.get("dataset"):
        number = (params.get("dataset") or [""])[0]
        if number.isdigit():
            dataset_id = f"NM_{number}_1"
            items.append(_nomis_factor(f"nomis-dataset-{number}", dataset_id))
            return items, notes
    if parsed.path.startswith("/datasets/"):
        slug = parsed.path.rstrip("/").rsplit("/", 1)[-1]
        dataset_id, name = _nomis_resolve_slug(collector, slug)
        if dataset_id:
            items.append(_nomis_factor(name, dataset_id))
        else:
            notes.append(f"no Nomis API dataset id found for {slug}")
        return items, notes
    # Listing pages: follow dataset links for the page.
    html_text = collector.fetcher.get_text(url)
    slugs: list[str] = []
    for link in _links(url, html_text):
        match = re.search(r"/datasets/([a-z0-9_]+)", link, re.I)
        if match and match.group(1).lower() not in slugs:
            slugs.append(match.group(1).lower())
    for slug in slugs[:FOLLOW_LINK_LIMIT]:
        dataset_id, name = _nomis_resolve_slug(collector, slug)
        if dataset_id:
            items.append(_nomis_factor(name, dataset_id))
    if len(slugs) > FOLLOW_LINK_LIMIT:
        notes.append(f"followed {FOLLOW_LINK_LIMIT} of {len(slugs)} Nomis datasets on the listing page")
    if not items:
        notes.append("Nomis listing page had no resolvable dataset links")
    return items, notes


def _discover_opendatasoft(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    match = re.search(r"/explore/dataset/([^/?#]+)", parsed.path)
    if not match:
        return [], ["OpenDataSoft URL has no dataset slug"]
    slug = match.group(1)
    host = f"{parsed.scheme}://{parsed.netloc}"
    download_url = f"{host}/api/explore/v2.1/catalog/datasets/{slug}/exports/csv?delimiter=%2C"
    period = parse_period(slug)
    return [
        _item(
            download_url,
            file_name=f"{slug}.csv",
            dataset=slug,
            period_label=period.label if period else "",
            format_hint="csv",
        )
    ], []


def _discover_ees(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    html_text = collector.fetcher.get_text(url)
    notes: list[str] = []
    ids = re.findall(r"/api/(?:releases|all-files)/([0-9a-f-]{36})", html_text)
    if not ids:
        # Data catalogue pages link to data-set pages; follow a few.
        for link in _links(url, html_text):
            if "/data-catalogue/data-set/" not in link:
                continue
            try:
                sub_html = collector.fetcher.get_text(link)
            except FetchError as error:
                notes.append(f"subpage {link}: {error}")
                continue
            ids.extend(re.findall(r"/api/(?:releases|all-files)/([0-9a-f-]{36})", sub_html))
            if ids:
                break
    if not ids:
        notes.append("no Explore Education Statistics release id found on the page")
        return [], notes
    release_id = ids[0]
    download_url = f"https://content.explore-education-statistics.service.gov.uk/api/all-files/{release_id}/v1"
    return [
        _item(
            download_url,
            file_name=f"ees-{release_id}.zip",
            dataset=_slug(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]),
            format_hint="zip",
        )
    ], notes


def _discover_ckan(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    notes: list[str] = []
    base = "https://ckan.publishing.service.gov.uk/api/3/action"
    items: list[dict[str, Any]] = []
    match = re.search(r"/dataset/([^/?#]+)", parsed.path)
    if match:
        name = unquote(match.group(1))
        try:
            payload = collector.fetcher.get_json(f"{base}/package_show", params={"id": name})
        except FetchError as error:
            return [], [str(error)]
        result = (payload or {}).get("result") if isinstance(payload, dict) else None
        if isinstance(result, dict):
            package_is_open = True
            for resource in result.get("resources") or []:
                resource_url = str(resource.get("url") or "")
                if not _is_data_url(resource_url):
                    continue
                file_name = str(resource.get("name") or url_filename(resource_url))
                if not any(file_name.lower().endswith(ext) for ext in DATA_EXTENSIONS):
                    file_name = url_filename(resource_url)
                period = parse_period(file_name)
                items.append(
                    _item(
                        resource_url,
                        file_name=file_name,
                        dataset=_slug(file_name.rsplit(".", 1)[0]),
                        period_label=period.label if period else "",
                        format_hint=Path(url_filename(resource_url)).suffix.lower().lstrip("."),
                    )
                )
            if not items:
                notes.append(f"CKAN package {name} has no CSV/XLSX/XLS/ODS/ZIP resource")
            return items, notes
    # Search pages.
    params = parse_qs(parsed.query)
    query = (
        params.get("q")
        or params.get("query")
        or params.get("keywords")
        or [""]
    )[0].strip()
    if not query:
        return [], ["CKAN URL has no dataset or search query"]
    payload = collector.fetcher.get_json(f"{base}/package_search", params={"q": query, "rows": 5})
    result = (payload or {}).get("result") if isinstance(payload, dict) else None
    packages = (result or {}).get("results") or []
    for package in packages[:5]:
        for resource in package.get("resources") or []:
            resource_url = str(resource.get("url") or "")
            if not _is_data_url(resource_url):
                continue
            file_name = str(resource.get("name") or url_filename(resource_url))
            if not any(file_name.lower().endswith(ext) for ext in DATA_EXTENSIONS):
                file_name = url_filename(resource_url)
            period = parse_period(file_name)
            items.append(
                _item(
                    resource_url,
                    file_name=file_name,
                    dataset=_slug(file_name.rsplit(".", 1)[0]),
                    period_label=period.label if period else "",
                    format_hint=Path(url_filename(resource_url)).suffix.lower().lstrip("."),
                )
            )
    if not items:
        notes.append(f"CKAN search returned no data files for {query!r}")
    return items, notes


def _discover_nhsbsa_opendata(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    from .nhsbsa import bsa_period_from_name

    parsed = urlparse(url)
    match = re.search(r"/dataset/([^/?#]+)", parsed.path)
    if not match:
        return [], ["NHSBSA open data URL has no dataset slug"]
    slug = match.group(1)
    api = "https://opendata.nhsbsa.net/api/3/action"
    try:
        payload = collector.fetcher.get_json(f"{api}/package_show", params={"id": slug})
    except FetchError as error:
        return [], [str(error)]
    result = (payload or {}).get("result") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        return [], [f"no CKAN package found for {slug}"]
    resources = [
        resource for resource in (result.get("resources") or [])
        if str(resource.get("format") or "").upper() == "CSV" and resource.get("url")
    ]
    if not resources:
        return [], [f"NHSBSA package {slug} has no CSV resource"]
    # Pick the newest resource per table family.  Historical monthly files
    # stay on the publisher; collecting all of them would be hundreds of GB.
    groups: dict[str, list[dict]] = {}
    for resource in resources:
        name = str(resource.get("name") or "")
        group = re.sub(r"^(.*?)(?:\d{4,6}.*)?$", r"\1", name) or name or "dataset"
        groups.setdefault(group, []).append(resource)

    def resource_order(resource: dict) -> tuple:
        period = bsa_period_from_name(str(resource.get("name") or "")) or bsa_period_from_name(
            Path(urlparse(str(resource.get("url") or "")).path).stem
        )
        return (
            period.sort_key() if period else (0, 0, 0),
            str(resource.get("last_modified") or resource.get("modified") or ""),
            str(resource.get("name") or ""),
        )

    selected: list[dict] = []
    for group in groups.values():
        group.sort(key=resource_order, reverse=True)
        selected.append(group[0])
    selected.sort(key=resource_order, reverse=True)
    notes: list[str] = []
    if len(selected) > 12:
        selected = selected[:12]
        notes.append("newest resource per table family; capped at 12 files for this page")
    items: list[dict[str, Any]] = []
    for resource in selected:
        resource_url = str(resource.get("url") or "")
        name = str(resource.get("name") or Path(urlparse(resource_url).path).stem)
        period = bsa_period_from_name(name)
        items.append(
            _item(
                resource_url,
                file_name=url_filename(resource_url),
                dataset=name,
                period_label=period.label if period else "",
                format_hint="csv",
            )
        )
    return items, notes


def _discover_osdatahub(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    parsed = urlparse(url)
    host = f"{parsed.scheme}://{parsed.netloc}"
    notes: list[str] = []
    products: list[str] = []
    match = re.search(r"/downloads/open/([A-Za-z0-9_%-]+)", parsed.path)
    if match:
        products = [unquote(match.group(1))]
    else:
        # The old products page redirects to the OS Data Hub open downloads
        # catalogue.  Open Names has a CSV download (zipped), which covers the
        # page without downloading every multi-GB geometry product.
        products = ["OpenNames"]
        notes.append("read the OS Data Hub open product list; collected the Open Names CSV download")
    items: list[dict[str, Any]] = []
    for product in products:
        try:
            downloads = collector.fetcher.get_json(
                f"https://api.os.uk/downloads/v1/products/{product}/downloads"
            )
        except FetchError as error:
            notes.append(f"OS product {product}: {error}")
            continue
        for entry in downloads if isinstance(downloads, list) else []:
            fmt = str(entry.get("format") or "").upper()
            file_name = str(entry.get("fileName") or "")
            if fmt not in {"CSV"} and not file_name.lower().endswith(".csv"):
                continue
            dl_url = str(entry.get("url") or "")
            if not dl_url:
                continue
            items.append(
                _item(
                    dl_url,
                    file_name=file_name or f"{product}.csv",
                    dataset=_slug(product),
                    format_hint="zip" if file_name.lower().endswith(".zip") else "csv",
                )
            )
    return items, notes


def _discover_nhsbsa_collection(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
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
    selected_publications = publications[:3]
    notes: list[str] = []
    files: list[str] = []
    for publication in selected_publications:
        try:
            pub_html = collector.fetcher.get_text(publication)
        except FetchError as error:
            notes.append(f"publication {publication}: {error}")
            continue
        files.extend(_data_links(publication, pub_html))
    if len(publications) > 3:
        notes.append(f"read the newest 3 of {len(publications)} publication pages on the collection")
    return [_item(u) for u in files], notes


def _discover_html(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    if _is_data_url(url):
        return [_item(url)], []
    html_text = collector.fetcher.get_text(url)
    files = _data_links(url, html_text)
    notes: list[str] = []
    if not files:
        # Follow a few same-host pages that look like publications, downloads,
        # document libraries or spending pages.
        keywords = (
            "download", "document", "publication", "spend", "expenditure", "finance",
            "report", "transparency", "resource", "data", "statistic", "publication",
        )
        candidates: list[str] = []
        for link in _links(url, html_text):
            parsed = urlparse(link)
            if parsed.netloc != urlparse(url).netloc:
                continue
            if link.rstrip("/") == url.rstrip("/"):
                continue
            suffix = Path(parsed.path).suffix.lower()
            if suffix in DATA_EXTENSIONS + (".pdf", ".jpg", ".jpeg", ".png", ".css", ".js", ".svg", ".ico"):
                continue
            lower = link.lower()
            if any(word in lower for word in keywords):
                candidates.append(link)
        if len(candidates) > FOLLOW_LINK_LIMIT:
            notes.append(f"followed the first {FOLLOW_LINK_LIMIT} of {len(candidates)} candidate subpages")
        for link in candidates[:FOLLOW_LINK_LIMIT]:
            try:
                sub_html = collector.fetcher.get_text(link)
            except FetchError as error:
                notes.append(f"subpage {link}: {error}")
                continue
            files.extend(_data_links(link, sub_html))
    return [_item(u) for u in files], notes


def _discover_fingertips(collector: Collector, url: str) -> tuple[list[Any], list[str]]:
    return [], [
        "Fingertips profile pages are JavaScript dashboards; profiles listed in ohid-fingertips are collected by that API source"
    ]


_ADAPTERS = {
    "ons": _discover_ons,
    "govuk": _discover_govuk,
    "england": _discover_england,
    "nhs_digital": _discover_nhs_digital,
    "geoportal": _discover_geoportal,
    "arcgis_hub": _discover_arcgis_hub,
    "obr": _discover_obr,
    "nomis": _discover_nomis,
    "opendatasoft": _discover_opendatasoft,
    "ees": _discover_ees,
    "ckan": _discover_ckan,
    "nhsbsa_opendata": _discover_nhsbsa_opendata,
    "osdatahub": _discover_osdatahub,
    "nhsbsa_collection": _discover_nhsbsa_collection,
    "fingertips": _discover_fingertips,
    "html": _discover_html,
}


def _file_format(item: dict[str, Any]) -> str:
    if item.get("format_hint"):
        return str(item["format_hint"]).lower().lstrip(".")
    name = str(item.get("file_name") or url_filename(str(item.get("url") or "")))
    suffix = Path(name).suffix.lower().lstrip(".")
    if suffix:
        return suffix
    parsed = urlparse(str(item.get("url") or ""))
    uri = (parse_qs(parsed.query).get("uri") or [""])[0]
    return Path(uri).suffix.lower().lstrip(".")


def _select_page_definitions(definitions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply adapter filters and optional deterministic page sharding."""
    include = {item.strip() for item in os.environ.get("FAD_PAGE_ADAPTERS", "").split(",") if item.strip()}
    exclude = {item.strip() for item in os.environ.get("FAD_PAGE_EXCLUDE", "").split(",") if item.strip()}
    if include:
        definitions = [item for item in definitions if str(item.get("adapter") or "html") in include]
    if exclude:
        definitions = [item for item in definitions if str(item.get("adapter") or "html") not in exclude]
    total_raw = os.environ.get("FAD_PAGE_SHARD_TOTAL", "").strip()
    index_raw = os.environ.get("FAD_PAGE_SHARD_INDEX", "").strip()
    if not total_raw and not index_raw:
        return definitions
    try:
        total = int(total_raw)
        index = int(index_raw)
    except ValueError as error:
        raise ValueError("FAD_PAGE_SHARD_TOTAL and FAD_PAGE_SHARD_INDEX must be integers") from error
    if total < 1 or index < 0 or index >= total:
        raise ValueError(f"invalid page shard index {index} of {total}")
    return [item for position, item in enumerate(definitions) if position % total == index]


def collect(
    collector: Collector,
    *,
    pages_path: Path | None = None,
    source_name: str = "fad-england",
) -> dict[str, object]:
    path = pages_path or PAGES_PATH
    payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"pages": []}
    definitions = _select_page_definitions(list(payload.get("pages") or []))
    report: dict[str, object] = {
        "source": source_name,
        "status": "failed",
        "url": "multiple official England/UK source pages from the F&D catalogue",
        "method": "page discovery with plain HTTP and public APIs",
        "license": "Open Government Licence v3.0 (OGL)",
        "pages_total": len(definitions),
        "pages": [],
        "files": [],
        "rows": 0,
        "queued_bigfiles": [],
        "skipped_oversize": [],
        "notes": [],
        "error": None,
    }
    page_reports: list[dict[str, object]] = report["pages"]  # type: ignore[assignment]
    all_files: list[dict[str, object]] = report["files"]  # type: ignore[assignment]
    queued_all: list[dict[str, object]] = report["queued_bigfiles"]  # type: ignore[assignment]
    skipped_oversize: list[dict[str, object]] = report["skipped_oversize"]  # type: ignore[assignment]
    total_rows = 0
    ok_pages = 0
    empty_pages = 0
    failed_pages = 0
    for definition in definitions:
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
        try:
            if _is_data_url(url):
                raw_items: list[Any] = [_item(url)]
                notes: list[str] = []
            else:
                discover = _ADAPTERS.get(adapter, _discover_html)
                raw_items, notes = discover(collector, url)
            entry["notes"].extend(notes)  # type: ignore[union-attr]
        except Exception as error:  # noqa: BLE001 - one page must not stop the rest
            entry["status"] = "failed"
            entry["error"] = f"{type(error).__name__}: {error}"
            failed_pages += 1
            collector.log(f"{source_name} {page_slug}: FAILED {entry['error']}")
            continue
        items = _normalise_items(raw_items)
        if not items:
            entry["status"] = "no_data"
            empty_pages += 1
            entry["notes"].append("no direct CSV/XLSX/XLS/ODS/ZIP file link found")  # type: ignore[union-attr]
            collector.log(f"{source_name} {page_slug}: no data files")
            continue
        page_rows = 0
        page_files: list[dict[str, object]] = entry["files"]  # type: ignore[assignment]
        datasets: list[str] = entry["datasets"]  # type: ignore[assignment]
        for item in items:
            file_url = str(item.get("url") or "")
            download_url = str(item.get("download_url") or file_url)
            file_name = str(item.get("file_name") or url_filename(file_url))
            fmt = _file_format(item)
            suffix = "." + fmt if fmt else Path(urlparse(file_url).path).suffix.lower()
            dataset = str(item.get("dataset") or Path(file_name).stem or page_slug)
            period = parse_period(str(item.get("period_label") or "") or file_name) or parse_period(dataset)
            period_label = str(item.get("period_label") or (period.label if period else "latest"))
            size = _head_size(collector, download_url)
            if size is not None and (
                size > ROUTE_FILE_BYTES
                or (suffix in COMPRESSED_EXTENSIONS and size > ROUTE_COMPRESSED_BYTES)
            ):
                queue_entry = {
                    "origin": source_name,
                    "url": file_url,
                    "download_url": download_url,
                    "file_name": file_name,
                    "size": size,
                    "area": page_slug,
                    "dataset": dataset,
                    "period_label": period_label,
                    "format_hint": fmt,
                    "area_url": url,
                    "page_url": url,
                }
                queued_all.append(queue_entry)
                queued_file = {
                    "url": file_url,
                    "file_name": file_name,
                    "format": fmt,
                    "status": "queued_bigfiles",
                    "rows": 0,
                    "error": f"file is {size} bytes; queued for the scheduled big-file workflow",
                    "note": "queued, not dropped; the big-file workflow downloads and parses it",
                    "dataset": dataset,
                }
                page_files.append(queued_file)
                all_files.append(queued_file)
                continue
            file_entry = collector.process_download(
                source=source_name,
                area=page_slug,
                dataset=dataset,
                period_label=period_label,
                url=file_url,
                period=period,
                area_url=url,
                download_url=download_url if download_url != file_url else None,
                file_name=file_name,
                format_hint=fmt or None,
            )
            file_entry["dataset"] = dataset
            if file_entry.get("status") == "skipped_oversize":
                # The HEAD did not give a size and the download guard fired.
                queue_entry = {
                    "origin": source_name,
                    "url": file_url,
                    "download_url": download_url,
                    "file_name": file_name,
                    "size": int(file_entry.get("bytes") or 0),
                    "area": page_slug,
                    "dataset": dataset,
                    "period_label": period_label,
                    "format_hint": fmt,
                    "area_url": url,
                    "page_url": url,
                }
                queued_all.append(queue_entry)
                file_entry["status"] = "queued_bigfiles"
                file_entry["error"] = f"over the main-run routing guard ({file_entry.get('error')})"
                file_entry["note"] = "queued for the scheduled big-file workflow, not dropped"
            page_files.append(file_entry)
            all_files.append(file_entry)
            page_rows += int(file_entry.get("rows") or 0)
            if file_entry.get("status") in ("ok", "partial") and int(file_entry.get("rows") or 0) > 0:
                if dataset not in datasets:
                    datasets.append(dataset)
        entry["rows"] = page_rows
        total_rows += page_rows
        statuses = [str(item.get("status") or "") for item in page_files]
        if any(item.get("status") in ("ok", "partial") and int(item.get("rows") or 0) > 0 for item in page_files):
            entry["status"] = "ok"
            ok_pages += 1
        elif statuses and all(status == "queued_bigfiles" for status in statuses):
            entry["status"] = "queued"
            empty_pages += 1
        elif any(status == "failed" for status in statuses):
            entry["status"] = "failed"
            failed_pages += 1
        else:
            entry["status"] = "no_data"
            empty_pages += 1
        collector.log(
            f"{source_name} {page_slug}: {entry['status']} {page_rows:,} rows, {len(page_files)} file(s)"
        )
    report["rows"] = total_rows
    report["files_total"] = len(all_files)
    report["pages_ok"] = ok_pages
    report["pages_empty"] = empty_pages
    report["pages_failed"] = failed_pages
    report["datasets_recorded"] = len(collector.datasets)
    report["queued_bigfiles_total"] = len(queued_all)
    if ok_pages:
        report["status"] = "ok"
    elif failed_pages:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    return report
