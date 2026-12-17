"""NHS England statistical work areas source.

Discovery uses the statistics WordPress JSON index because the HTML pages
answer scripted reads with an AWS WAF challenge. Page bodies come back as HTML
inside the JSON, so file links and periods are read the same way. The seed list
in work_area_overrides.json is used only when the index cannot be read.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse

from ..core import Collector, dataset_name_from_url
from ..http import FetchError
from ..normalize import clean
from ..periods import MONTH_ABBR, MONTHS, Period, latest_period, parse_period

SITE_BASE = "https://www.england.nhs.uk"
INDEX_PATH = "/statistics/statistical-work-areas/"
REST_PATH = "/statistics/wp-json/wp/v2/pages"
REST_FIELDS = "id,link,title,parent,content"
REST_FIELDS_LIST = "id,link,title,parent"
DATA_SUFFIXES = (".csv", ".xlsx", ".xls", ".ods", ".zip")
MAX_PAGES_PER_AREA = 12
OVERRIDES_PATH = Path(__file__).resolve().parent.parent / "work_area_overrides.json"


class _AnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href = ""
        self._text: list[str] = []
        self._in_anchor = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._in_anchor = True
            self._href = dict(attrs).get("href") or ""
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_anchor:
            self._in_anchor = False
            if self._href:
                self.links.append((self._href, clean("".join(self._text))))

    def handle_data(self, data: str) -> None:
        if self._in_anchor:
            self._text.append(data)


def anchors(html: str, page_url: str) -> list[tuple[str, str]]:
    parser = _AnchorParser()
    parser.feed(html or "")
    return [
        (urljoin(page_url, href), text)
        for href, text in parser.links
        if not href.strip().lower().startswith(("javascript:", "mailto:", "#"))
    ]


def page_title(html: str) -> str:
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", html or "")
    if not match:
        return ""
    title = clean(re.sub(r"<[^>]+>", " ", match.group(1)))
    return re.sub(r"(?i)^statistics\s*[»>|-]\s*", "", title)


def is_data_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(DATA_SUFFIXES)


def area_slug_for(url: str) -> str:
    path = urlparse(url).path
    if not path.startswith(INDEX_PATH):
        return ""
    rest = path[len(INDEX_PATH) :].strip("/")
    return rest if rest and "/" not in rest else ""


def period_from_filename(name: str) -> Period | None:
    """Period from a file name, preferring month tokens over random dates.

    NHS England file names often carry both the reference month and a
    publication or revision date (for example ``Apr_26_2026-06-05``). The month
    token is the reporting period, so it is read first.
    """
    base = Path(urlparse(name).path).name
    stem = re.sub(r"(?i)\.(csv|xlsx|xls|ods|zip)$", "", base)
    text = stem.replace("_", " ").replace("-", " ").lower()
    month_re = "|".join(sorted(list(MONTHS) + list(MONTH_ABBR), key=len, reverse=True))
    match = re.search(rf"\b({month_re})\.?\s*(20\d{{2}}|\d{{2}})\b", text)
    if match:
        year = int(match.group(2))
        if year < 100:
            year += 2000
        if 2000 <= year <= 2035:
            return parse_period(f"{match.group(1)} {year}")
    match = re.search(r"\bq([1-4])\s*(?:fy)?\s*(20\d{2})\s*(?:(\d{2}|20\d{2}))?\b", text)
    if match:
        return parse_period(match.group(0))
    match = re.search(r"\bq([1-4])\s*(?:fy)?\s*[- ]?(\d{2})\s*[- ]\s*(\d{2})\b", text)
    if match:
        return parse_period(f"Q{match.group(1)} {match.group(2)}-{match.group(3)}")
    return parse_period(stem)


@dataclass
class WorkArea:
    slug: str
    name: str
    url: str


@dataclass
class FileLink:
    url: str
    text: str
    page_url: str
    page_title: str
    period: Period | None


@dataclass
class Override:
    skip: bool = False
    reason: str = ""
    file_pattern: str | None = None
    dataset: str | None = None
    keep_periods: list[str] | None = None


@dataclass
class RestPage:
    id: int
    link: str
    title: str
    parent: int
    content: str = ""


class RestReader:
    """Reader for the statistics section's WordPress JSON index."""

    def __init__(self, fetcher, base: str = SITE_BASE) -> None:
        self.fetcher = fetcher
        self.url = urljoin(base, REST_PATH)

    def _list(self, params: dict) -> list[dict]:
        payload = self.fetcher.get_json(self.url, params=params)
        if not isinstance(payload, list):
            raise FetchError(f"the JSON index answered with {type(payload).__name__}")
        return payload

    @staticmethod
    def _page(item: dict) -> RestPage:
        from html import unescape

        title = item.get("title")
        if isinstance(title, dict):
            title = title.get("rendered")
        return RestPage(
            id=int(item.get("id") or 0),
            link=str(item.get("link") or ""),
            title=unescape(clean(title)),
            parent=int(item.get("parent") or 0),
            content=str((item.get("content") or {}).get("rendered") or ""),
        )

    def page_by_slug(self, slug: str) -> RestPage | None:
        items = self._list({"slug": slug, "_fields": REST_FIELDS, "per_page": 1})
        return self._page(items[0]) if items else None

    def page_by_id(self, page_id: int) -> RestPage | None:
        try:
            payload = self.fetcher.get_json(f"{self.url}/{page_id}", params={"_fields": REST_FIELDS})
        except FetchError:
            return None
        if not isinstance(payload, dict) or not payload.get("id"):
            return None
        return self._page(payload)

    def children(self, page_id: int, max_pages: int = 5) -> list[RestPage]:
        pages: list[RestPage] = []
        for page_number in range(1, max_pages + 1):
            try:
                items = self._list(
                    {
                        "parent": page_id,
                        "_fields": REST_FIELDS_LIST,
                        "per_page": 100,
                        "page": page_number,
                    }
                )
            except FetchError:
                if page_number == 1:
                    raise
                break
            pages.extend(self._page(item) for item in items)
            if len(items) < 100:
                break
        return pages

    def discover_areas(self) -> list[WorkArea]:
        index = self.page_by_slug("statistical-work-areas")
        if index is None:
            raise FetchError("the JSON index has no statistical-work-areas page")
        areas: dict[str, WorkArea] = {}
        for child in self.children(index.id):
            slug = area_slug_for(child.link)
            if not slug or slug in areas:
                continue
            name = child.title or slug.replace("-", " ").capitalize()
            areas[slug] = WorkArea(slug=slug, name=name, url=child.link.rstrip("/") + "/")
        return [areas[key] for key in sorted(areas)]


def load_seeds(path: Path | None = None) -> list[str]:
    path = path or OVERRIDES_PATH
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [str(item) for item in payload.get("seeds") or [] if str(item).strip()]


def load_overrides(path: Path | None = None) -> dict[str, Override]:
    path = path or OVERRIDES_PATH
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    overrides: dict[str, Override] = {}
    for key, value in (payload.get("areas") or {}).items():
        overrides[key] = Override(
            skip=bool(value.get("skip")),
            reason=value.get("reason") or "",
            file_pattern=value.get("file_pattern"),
            dataset=value.get("dataset"),
            keep_periods=[str(item) for item in (value.get("keep_periods") or [])] or None,
        )
    return overrides


def seed_areas(seeds: Iterable[str]) -> list[WorkArea]:
    areas: list[WorkArea] = []
    for url in seeds:
        path = urlparse(url).path
        slug = path.rstrip("/").split("/")[-1] if path else ""
        if not slug:
            continue
        areas.append(WorkArea(slug=slug, name=slug.replace("-", " ").capitalize(), url=url.rstrip("/") + "/"))
    return sorted(areas, key=lambda item: item.slug)


@dataclass
class AreaCrawl:
    area: WorkArea
    pages: list[str] = field(default_factory=list)
    files: list[FileLink] = field(default_factory=list)
    error: str | None = None
    notes: list[str] = field(default_factory=list)


def _add_files(
    files: dict[str, FileLink],
    html: str,
    page_url: str,
    title: str,
    page_period: Period | None,
) -> int:
    added = 0
    for href, text in anchors(html, page_url):
        if not is_data_url(href):
            continue
        cleaned = href.split("?")[0].split("#")[0]
        if cleaned in files:
            continue
        period = (
            parse_period(text)
            or period_from_filename(cleaned)
            or page_period
        )
        files[cleaned] = FileLink(
            url=cleaned, text=text, page_url=page_url, page_title=title, period=period
        )
        added += 1
    return added


def _period_in_title(text: str) -> Period | None:
    return parse_period(text)


def crawl_area(
    rest: RestReader,
    area: WorkArea,
    *,
    max_pages: int = MAX_PAGES_PER_AREA,
) -> AreaCrawl:
    """Read the area page, its newest year pages and one level below."""
    result = AreaCrawl(area=area)
    try:
        page = rest.page_by_slug(area.slug)
    except FetchError as error:
        result.error = str(error)
        return result
    if page is None:
        result.error = f"the JSON index has no page for {area.slug}"
        return result
    if not page.content:
        page = rest.page_by_id(page.id) or page
    result.pages.append(page.link)
    title = page.title
    page_period = _period_in_title(title) or parse_period(urlparse(area.url).path.replace("/", " "))
    files: dict[str, FileLink] = {}
    _add_files(files, page.content, page.link, title, page_period)

    try:
        children = [child for child in rest.children(page.id) if area_slug_for(child.link) == area.slug or child.link.startswith(area.url.rstrip("/"))]
    except FetchError:
        children = []
    # Direct children only: pages nested under a child belong to a year or collection.
    direct = []
    for child in children:
        child_path = urlparse(child.link).path.rstrip("/")
        area_path = urlparse(area.url).path.rstrip("/")
        if child_path.count("/") <= area_path.count("/") + 1:
            direct.append(child)
    dated: list[tuple[Period, RestPage]] = []
    undated: list[RestPage] = []
    for child in direct:
        period = _period_in_title(child.title) or parse_period(urlparse(child.link).path.replace("/", " "))
        if period is not None:
            dated.append((period, child))
        else:
            undated.append(child)
    dated.sort(key=lambda pair: pair[0].sort_key(), reverse=True)
    targets = [child for _, child in dated[:2]] + undated[:4]

    for child in targets:
        if len(result.pages) >= max_pages:
            break
        detail = rest.page_by_id(child.id)
        if detail is None:
            continue
        result.pages.append(detail.link)
        child_period = _period_in_title(detail.title) or parse_period(urlparse(detail.link).path.replace("/", " "))
        before = len(files)
        _add_files(files, detail.content, detail.link, detail.title, child_period)
        if len(files) > before:
            continue
        # One level deeper: VTE keeps files on quarter pages under a year page.
        try:
            grandchildren = rest.children(detail.id)
        except FetchError:
            continue
        grand_dated: list[tuple[Period, RestPage]] = []
        for grand in grandchildren:
            if not grand.link.startswith(area.url.rstrip("/")):
                continue
            gperiod = _period_in_title(grand.title) or parse_period(urlparse(grand.link).path.replace("/", " "))
            if gperiod is not None:
                grand_dated.append((gperiod, grand))
        grand_dated.sort(key=lambda pair: pair[0].sort_key(), reverse=True)
        for _, grand in grand_dated[:2]:
            if len(result.pages) >= max_pages:
                break
            deep = rest.page_by_id(grand.id)
            if deep is None:
                continue
            result.pages.append(deep.link)
            deep_period = _period_in_title(deep.title) or parse_period(urlparse(deep.link).path.replace("/", " "))
            _add_files(files, deep.content, deep.link, deep.title, deep_period)
    result.files = list(files.values())
    return result


NON_DATA_FILE = re.compile(
    r"(?i)(technical[-_ ]?note|methodology|guidance|specification|privacy[-_ ]?notice|faq)"
)


def select_latest(
    files: list[FileLink], override: Override | None = None
) -> tuple[Period | None, list[FileLink], list[str], list[FileLink]]:
    """Pick the newest period and the files for it. Returns period, chosen, notes, skipped."""
    notes: list[str] = []
    skipped: list[FileLink] = []
    candidates = files
    non_data = [item for item in candidates if NON_DATA_FILE.search(Path(urlparse(item.url).path).name)]
    if non_data:
        notes.append(
            f"{len(non_data)} guidance/technical-note file(s) skipped, not data tables: "
            + ", ".join(Path(urlparse(item.url).path).name for item in non_data[:4])
        )
        skipped.extend(non_data)
        candidates = [item for item in candidates if item not in non_data]
    if override and override.file_pattern:
        pattern = re.compile(override.file_pattern)
        matched = [item for item in files if pattern.search(Path(urlparse(item.url).path).name)]
        if matched:
            skipped.extend(item for item in files if item not in matched)
            candidates = matched
        else:
            notes.append(f"file_pattern '{override.file_pattern}' matched no file; every file was considered")
    dated = [item for item in candidates if item.period is not None]
    if not dated:
        if candidates:
            notes.append("No published period is stated on these files or their pages; they are skipped, not given a date.")
        return None, [], notes, skipped
    if override and override.keep_periods:
        wanted = set(override.keep_periods)
        kept = [item for item in dated if item.period is not None and item.period.label in wanted]
        if kept:
            latest = latest_period([item.period for item in kept])
            chosen = kept
            older = [item for item in candidates if item not in chosen]
            if older:
                notes.append(
                    f"kept {len(chosen)} file(s) for selected period(s) "
                    f"{', '.join(sorted({item.period.label for item in kept if item.period}))}; "
                    f"{len(older)} other file(s) were skipped."
                )
                skipped.extend(older)
            undated = [item for item in candidates if item.period is None]
            if undated:
                notes.append(
                    f"{len(undated)} file(s) have no stated or page period and were skipped: "
                    + ", ".join(Path(urlparse(item.url).path).name for item in undated[:4])
                )
                skipped.extend(undated)
            return latest, chosen, notes, skipped
    latest = latest_period([item.period for item in dated])
    if latest is None:
        return None, [], notes, skipped
    chosen = [item for item in candidates if item.period is not None and item.period.key == latest.key]
    older = [item for item in candidates if item.period is not None and item.period.key != latest.key]
    if older:
        notes.append(f"{len(older)} file(s) from an older period were skipped.")
        skipped.extend(older)
    undated = [item for item in candidates if item.period is None]
    if undated:
        notes.append(
            f"{len(undated)} file(s) have no stated or page period and were skipped: "
            + ", ".join(Path(urlparse(item.url).path).name for item in undated[:4])
        )
        skipped.extend(undated)
    return latest, chosen, notes, skipped


def _stem_key(url: str) -> str:
    stem = Path(urlparse(url).path).stem.lower()
    stem = re.sub(r"(?i)(^|\d+)(kb|mb|gb)(?=$|\D)", " ", stem)
    stem = re.sub(r"(?i)(csv|xlsx|xls|ods|zip|final|finalised|revised|provisional|updated|update|data|file)", " ", stem)
    stem = re.sub(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\b", " ", stem)
    stem = re.sub(r"\b20\d{2}\b", " ", stem)
    stem = re.sub(r"\b\d{1,2}\b", " ", stem)
    stem = re.sub(r"[^a-z0-9]+", " ", stem).strip()
    tokens = stem.split()
    if tokens and re.search(r"[a-z]", tokens[-1]) and re.search(r"\d", tokens[-1]) and 5 <= len(tokens[-1]) <= 8:
        tokens = tokens[:-1]
    return " ".join(tokens)


def prefer_csv(files: list[FileLink]) -> tuple[list[FileLink], list[dict[str, str]]]:
    """Prefer CSV (or a ZIP of CSV) over XLSX/ODS when files cover the same table."""
    priority = {".csv": 0, ".zip": 1, ".ods": 2, ".xlsx": 3, ".xls": 4}
    groups: dict[tuple[str, str], list[FileLink]] = {}
    for item in files:
        period_key = item.period.label if item.period else ""
        groups.setdefault((period_key, _stem_key(item.url)), []).append(item)
    kept: list[FileLink] = []
    skipped: list[dict[str, str]] = []
    for key in sorted(groups):
        group = groups[key]
        group.sort(key=lambda item: (priority.get(Path(urlparse(item.url).path).suffix.lower(), 9), item.url))
        best_priority = priority.get(Path(urlparse(group[0].url).path).suffix.lower(), 9)
        kept_in_group = [item for item in group if priority.get(Path(urlparse(item.url).path).suffix.lower(), 9) == best_priority]
        kept.extend(kept_in_group)
        for item in group:
            if item in kept_in_group:
                continue
            skipped.append(
                {
                    "url": item.url,
                    "format": Path(urlparse(item.url).path).suffix.lower().lstrip("."),
                    "reason": f"CSV preferred: {Path(urlparse(kept_in_group[0].url).path).name}",
                }
            )
    kept.sort(key=lambda item: item.url)
    return kept, skipped


def collect(collector: Collector, *, base_url: str = SITE_BASE, overrides_path: Path | None = None) -> dict[str, object]:
    rest = RestReader(collector.fetcher, base_url)
    overrides = load_overrides(overrides_path)
    discovery = "rest"
    index_error: str | None = None
    try:
        areas = rest.discover_areas()
    except FetchError as error:
        index_error = str(error)
        areas = seed_areas(load_seeds(overrides_path))
        discovery = "seed"
    if collector.options.area_filter:
        needle = collector.options.area_filter.lower()
        areas = [area for area in areas if needle in area.slug.lower()]
    area_reports: list[dict[str, object]] = []
    notes: list[str] = []
    if index_error:
        notes.append(f"JSON index failed ({index_error}); used {len(areas)} seed area(s).")
    if discovery == "seed":
        notes.append("Discovery fell back to the seed list in work_area_overrides.json.")
    for area in areas:
        override = overrides.get(area.slug)
        entry: dict[str, object] = {
            "slug": area.slug,
            "name": area.name,
            "url": area.url,
            "status": "ok",
            "period": None,
            "files": [],
            "rows": 0,
            "notes": [],
            "skipped_files": [],
            "error": None,
        }
        if override and override.skip:
            entry["status"] = "skipped"
            entry["notes"].append(override.reason or "skipped by override")
            area_reports.append(entry)
            continue
        try:
            crawl = crawl_area(rest, area)
        except Exception as error:  # noqa: BLE001 - one area must not stop the rest
            crawl = AreaCrawl(area=area, error=f"{type(error).__name__}: {error}")
        entry["notes"].extend(crawl.notes)
        if crawl.error:
            entry["status"] = "failed"
            entry["error"] = crawl.error
            collector.record_file(
                source="nhs-england",
                area=area.slug,
                dataset=area.slug,
                period_label="",
                url=area.url,
                area_url=area.url,
                status="failed",
                note=crawl.error,
            )
            area_reports.append(entry)
            collector.log(f"nhs-england {area.slug}: FAILED {crawl.error}")
            continue
        if not crawl.files:
            entry["status"] = "empty"
            entry["notes"].append("No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages.")
            area_reports.append(entry)
            collector.log(f"nhs-england {area.slug}: empty (no data file links)")
            continue
        try:
            latest, chosen, select_notes, skipped_by_period = select_latest(crawl.files, override)
        except Exception as error:  # noqa: BLE001 - report the area, keep going
            entry["status"] = "failed"
            entry["error"] = f"period selection failed: {type(error).__name__}: {error}"
            area_reports.append(entry)
            collector.log(f"nhs-england {area.slug}: FAILED {entry['error']}")
            continue
        entry["notes"].extend(select_notes)
        entry["period"] = latest.as_dict() if latest else None
        entry["skipped_files"].extend(
            {
                "url": item.url,
                "file_name": Path(urlparse(item.url).path).name,
                "format": Path(urlparse(item.url).path).suffix.lower().lstrip("."),
                "status": "skipped",
                "note": "outside the latest period"
                if item.period is not None
                else "no published period",
            }
            for item in skipped_by_period
        )
        if not chosen:
            entry["status"] = "empty"
            entry["notes"].append("No file with a readable latest period was found.")
            area_reports.append(entry)
            collector.log(f"nhs-england {area.slug}: empty (no period on files)")
            continue
        preferred, duplicates = prefer_csv(chosen)
        if duplicates:
            entry["skipped_files"].extend(
                {"url": item["url"], "file_name": Path(urlparse(item["url"]).path).name, "status": "skipped", "note": item["reason"], **{"format": item["format"]}}
                for item in duplicates
            )
            entry["notes"].append(
                f"{len(duplicates)} non-CSV duplicate file(s) skipped in favour of CSV."
            )
        suffixes = {Path(urlparse(item.url).path).suffix.lower() for item in preferred}
        if suffixes == {".xlsx"}:
            entry["notes"].append(f"XLSX-only area: {len(preferred)} XLSX file(s), no CSV for this period.")
        elif ".xlsx" in suffixes and ".csv" not in suffixes and ".zip" not in suffixes:
            entry["notes"].append("XLSX files used where no CSV file covers the same table.")
        rows = 0
        failed_files = 0
        for item in preferred:
            period = item.period or latest
            period_label = period.label if period else ""
            dataset = (override.dataset if override and override.dataset else dataset_name_from_url(item.url, area.slug))
            file_entry = collector.process_download(
                source="nhs-england",
                area=area.slug,
                dataset=dataset,
                period_label=period_label,
                url=item.url,
                period=period,
                area_url=area.url,
            )
            entry["files"].append(file_entry)  # type: ignore[union-attr]
            rows += int(file_entry.get("rows") or 0)
            if file_entry.get("status") == "failed":
                failed_files += 1
        entry["rows"] = rows
        if rows > 0:
            entry["status"] = "ok"
        elif failed_files:
            entry["status"] = "failed"
            entry["error"] = "all selected files failed to download or parse"
        else:
            entry["status"] = "empty"
        area_reports.append(entry)
        collector.log(
            f"nhs-england {area.slug}: {entry['status']} {rows:,} rows, "
            f"{len(entry['files'])} file(s)"  # type: ignore[arg-type]
        )
    ok = sum(1 for item in area_reports if item["status"] == "ok")
    return {
        "source": "nhs-england",
        "status": "ok" if ok else "empty",
        "discovery": discovery,
        "index_error": index_error,
        "areas_total": len(area_reports),
        "areas_ok": ok,
        "areas_empty": sum(1 for item in area_reports if item["status"] == "empty"),
        "areas_failed": sum(1 for item in area_reports if item["status"] == "failed"),
        "areas_skipped": sum(1 for item in area_reports if item["status"] == "skipped"),
        "rows": sum(int(item["rows"]) for item in area_reports),
        "notes": notes,
        "areas": area_reports,
    }
