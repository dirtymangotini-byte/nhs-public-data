"""NHS England Digital (NHS Digital) statistical publications.

digital.nhs.uk answers plain scripted HTTP requests with a Cloudflare browser
challenge. Discovery and downloads for this source therefore use one headless
Chromium session through Playwright. Every other source keeps the plain HTTP
fetcher, so the rest of the run stays fast.

The collector walks curated statistical work areas. For each series page it
follows the page's "Latest statistics" link (or the newest past publication
when a series has been discontinued), then reads the CSV, XLSX, XLS, ODS and
ZIP file links from the edition page and any "Data sets" chapter page. Files
are parsed into the shared long schema. Anything that cannot be read is
reported as a gap; no value is filled in.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urljoin, urlparse

import requests

from ..core import Collector
from ..http import USER_AGENT, FetchError, FileTooLarge, url_filename
from ..normalize import RowContext, process_file
from ..periods import Period, parse_period

BASE_URL = "https://digital.nhs.uk/data-and-information/publications/statistical"
DIGITAL_ORIGIN = "https://digital.nhs.uk"
# Public mirror run by OpenPrescribing for the NHS Digital site. It is only a
# fallback for series/edition pages when the direct Cloudflare challenge does
# not clear (for example from a hosted CI runner). File links stay direct on
# files.digital.nhs.uk and every recorded source URL is the canonical
# digital.nhs.uk URL.
DISCOVERY_PROXY_BASE = "https://nhsd-proxy.openprescribing.net"
DATA_EXTENSIONS = (".csv", ".xlsx", ".xls", ".ods", ".zip")
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kb|mb|gb)\b", re.I)
SIZE_FACTORS = {"kb": 1024, "mb": 1024 * 1024, "gb": 1024 * 1024 * 1024}
CHALLENGE_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "access denied",
    "checking your browser",
)
CHALLENGE_TEXT_MARKERS = (
    "verify you are human",
    "checking your browser",
    "enable javascript and cookies to continue",
    "cf-chl",
)
BLOCKED_STATUS = frozenset({401, 403, 407, 429, 451, 503})
DATA_SET_SLUGS = frozenset({"datasets", "data-sets", "data-files", "resources", "data"})
CHILD_PAGE_LIMIT = 8
CHALLENGE_WAIT_SECONDS = 20.0
NAVIGATION_ATTEMPTS = 4
# These series have moved to another publisher. The edition page is kept for
# history and points to the new publisher; no data files are expected there.
SERIES_NOTES = {
    "nhse-ae-attendances-and-emergency-admissions": (
        "NHS England publishes this monthly series at "
        "https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/ ; "
        "it is collected by the nhs-england source as area ae-waiting-times-and-activity. "
        "The NHS Digital edition page has no CSV/XLSX/XLS/ODS/ZIP data files."
    ),
}
WORK_AREAS = (
    "hospital-activity",
    "mental-health",
    "community-primary-care",
    "prescribing-medicines",
    "workforce-earnings",
    "adult-social-care",
    "quality-outcomes",
)

# Curated from the statistical work areas UKHF lists for NHS Digital. The
# edition itself is never hardcoded: it is selected from each series page.
SERIES: tuple[dict[str, str], ...] = (
    {
        "work_area": "hospital-activity",
        "slug": "hospital-admitted-patient-care-activity",
        "title": "Hospital Admitted Patient Care Activity",
        "update_rhythm": "annual",
    },
    {
        "work_area": "hospital-activity",
        "slug": "hospital-outpatient-activity",
        "title": "Hospital Outpatient Activity",
        "update_rhythm": "annual",
    },
    {
        "work_area": "hospital-activity",
        "slug": "hospital-accident--emergency-activity",
        "title": "Hospital Accident & Emergency Activity",
        "update_rhythm": "annual",
    },
    {
        "work_area": "hospital-activity",
        "slug": "nhse-ae-attendances-and-emergency-admissions",
        "title": "A&E Attendances and Emergency Admissions",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "mental-health",
        "slug": "mental-health-services-monthly-statistics",
        "title": "Mental Health Services Monthly Statistics",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "mental-health",
        "slug": "nhs-talking-therapies-monthly-statistics-including-employment-advisors",
        "title": "NHS Talking Therapies Monthly Statistics Including Employment Advisors",
        "update_rhythm": "monthly, with quarterly tables",
    },
    {
        "work_area": "mental-health",
        "slug": "out-of-area-placements-in-mental-health-services",
        "title": "Out of Area Placements in Mental Health Services",
        "update_rhythm": "discontinued; data moved to MHSDS",
    },
    {
        "work_area": "community-primary-care",
        "slug": "general-and-personal-medical-services",
        "title": "General Practice Workforce",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "community-primary-care",
        "slug": "appointments-in-general-practice",
        "title": "Appointments in General Practice",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "community-primary-care",
        "slug": "nhs-dental-statistics",
        "title": "NHS Dental Statistics",
        "update_rhythm": "annual; latest NHS Digital edition 2022-23, later data on NHSBSA",
    },
    {
        "work_area": "community-primary-care",
        "slug": "general-ophthalmic-services-activity-statistics",
        "title": "General Ophthalmic Services Activity Statistics",
        "update_rhythm": "annual; latest NHS Digital edition year ending March 2020",
    },
    {
        "work_area": "community-primary-care",
        "slug": "community-services-statistics-for-children-young-people-and-adults",
        "title": "Community Services Statistics",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "prescribing-medicines",
        "slug": "prescribing-costs-in-hospitals-and-the-community",
        "title": "Prescribing Costs in Hospitals and the Community",
        "update_rhythm": "annual; latest NHS Digital edition 2019-20",
    },
    {
        "work_area": "prescribing-medicines",
        "slug": "prescriptions-dispensed-in-the-community",
        "title": "Prescriptions Dispensed in the Community",
        "update_rhythm": "annual; latest NHS Digital edition 2007-2017",
    },
    {
        "work_area": "prescribing-medicines",
        "slug": "practice-level-prescribing-data",
        "title": "Practice Level Prescribing Data",
        "update_rhythm": "monthly; moved to NHSBSA after December 2019",
    },
    {
        "work_area": "workforce-earnings",
        "slug": "nhs-workforce-statistics",
        "title": "NHS Workforce Statistics",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "workforce-earnings",
        "slug": "nhs-staff-earnings-estimates",
        "title": "NHS Staff Earnings Estimates",
        "update_rhythm": "monthly",
    },
    {
        "work_area": "adult-social-care",
        "slug": "adult-social-care-activity-and-finance-report",
        "title": "Adult Social Care Activity and Finance Report",
        "update_rhythm": "annual; latest NHS Digital edition 2023-24, later reporting moved to DHSC",
    },
    {
        "work_area": "quality-outcomes",
        "slug": "quality-and-outcomes-framework-achievement-prevalence-and-exceptions-data",
        "title": "Quality and Outcomes Framework",
        "update_rhythm": "annual",
    },
    {
        "work_area": "quality-outcomes",
        "slug": "nhs-outcomes-framework",
        "title": "NHS Outcomes Framework",
        "update_rhythm": "annual; last updated February 2025",
    },
)


class BrowserError(FetchError):
    """The headless browser could not load a NHS Digital page or file."""


class BrowserBlocked(BrowserError):
    """A page or file was stopped by a browser challenge or access block."""


@dataclass
class FileLink:
    url: str
    text: str
    size_hint: int | None = None


def normalise_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed._replace(fragment="", query="").geturl().rstrip("/")


def clean_text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def proxy_page_url(url: str, proxy_base: str = DISCOVERY_PROXY_BASE) -> str:
    """Map a canonical digital.nhs.uk page URL to the public NHSD mirror."""
    parsed = urlparse(url)
    if parsed.hostname != "digital.nhs.uk" or not proxy_base:
        return url
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return proxy_base.rstrip("/") + path


def canonicalise_anchors(
    anchors: list[dict], proxy_base: str = DISCOVERY_PROXY_BASE
) -> list[dict]:
    """Rewrite mirror-host anchor URLs back to canonical digital.nhs.uk URLs."""
    proxy_host = urlparse(proxy_base).hostname
    if not proxy_host:
        return list(anchors or [])
    out: list[dict] = []
    for anchor in anchors or []:
        item = dict(anchor)
        parsed = urlparse(str(item.get("href") or ""))
        if parsed.hostname == proxy_host:
            href = DIGITAL_ORIGIN + (parsed.path or "/")
            if parsed.query:
                href += "?" + parsed.query
            if parsed.fragment:
                href += "#" + parsed.fragment
            item["href"] = href
        out.append(item)
    return out


def parse_size_hint(text: str) -> int | None:
    match = SIZE_RE.search(text or "")
    if not match:
        return None
    try:
        return int(float(match.group(1)) * SIZE_FACTORS[match.group(2).lower()])
    except (ValueError, KeyError):
        return None


def _slugify(value: str, fallback: str = "file") -> str:
    text = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return text[:120] or fallback


def _edition_candidates(anchors: list[dict], series_url: str) -> list[dict]:
    base = normalise_url(series_url)
    prefix = base + "/"
    candidates: list[dict] = []
    seen: set[str] = set()
    for anchor in anchors or []:
        href = normalise_url(urljoin(base, str(anchor.get("href") or "")))
        if not href.startswith(prefix):
            continue
        remainder = href[len(prefix) :]
        if not remainder or "/" in remainder:
            continue
        if "." in remainder and Path(remainder).suffix.lower() in DATA_EXTENSIONS + (".pdf",):
            continue
        if href in seen:
            continue
        seen.add(href)
        candidates.append(
            {
                "href": href,
                "text": clean_text(anchor.get("text")),
                "section": clean_text(anchor.get("section")),
            }
        )
    return candidates


def select_latest_edition(anchors: list[dict], series_url: str) -> tuple[dict | None, str]:
    """Pick the latest edition from the series page, never a hardcoded slug."""
    candidates = _edition_candidates(anchors, series_url)
    if not candidates:
        return None, "no edition link found under the series URL"
    for anchor in candidates:
        if "latest statistics" in anchor["section"].lower():
            return anchor, "selected from Latest statistics"
    for anchor in candidates:
        if "past publications" in anchor["section"].lower():
            return anchor, "no Latest statistics section; selected first Past publications edition"
    for anchor in candidates:
        if "upcoming" not in anchor["section"].lower():
            return anchor, "selected first edition link outside Upcoming publications"
    return None, "only Upcoming publications links were found"


def data_file_links(anchors: list[dict]) -> list[FileLink]:
    """Return CSV/XLSX/XLS/ODS/ZIP links on files.digital.nhs.uk."""
    links: list[FileLink] = []
    seen: set[str] = set()
    for anchor in anchors or []:
        url = str(anchor.get("href") or "").strip()
        if not url:
            continue
        parsed = urlparse(url)
        if parsed.hostname != "files.digital.nhs.uk":
            continue
        suffix = Path(unquote(parsed.path)).suffix.lower()
        if suffix not in DATA_EXTENSIONS:
            continue
        if url in seen:
            continue
        seen.add(url)
        text = clean_text(anchor.get("text"))
        links.append(FileLink(url=url, text=text, size_hint=parse_size_hint(text)))
    return links


def child_data_pages(anchors: list[dict], edition_url: str) -> list[str]:
    """Find one-level data-set chapter pages inside the same edition."""
    base = normalise_url(edition_url)
    prefix = base + "/"
    pages: list[str] = []
    seen: set[str] = set()
    for anchor in anchors or []:
        href = normalise_url(urljoin(base, str(anchor.get("href") or "")))
        if not href.startswith(prefix):
            continue
        remainder = href[len(prefix) :]
        if not remainder:
            continue
        text = clean_text(anchor.get("text"))
        last = remainder.rsplit("/", 1)[-1].lower()
        looks_like_data_page = (
            last in DATA_SET_SLUGS
            or bool(re.search(r"\bdata\s*sets?\b", text, re.I))
        )
        if not looks_like_data_page:
            continue
        if href in seen:
            continue
        seen.add(href)
        pages.append(href)
        if len(pages) >= CHILD_PAGE_LIMIT:
            break
    return pages


def edition_period(title: str, slug: str, page_text: str = "") -> Period | None:
    """Read the published period from the edition title or slug, never guessed."""
    for candidate in (title, slug.replace("-", " ")):
        period = parse_period(candidate)
        if period is not None:
            return period
    match = re.search(r"Date Range:\s*([^\n]+)", page_text or "", re.I)
    if match:
        return parse_period(match.group(1))
    return None


def dataset_name_from_file(url: str) -> str:
    stem = Path(unquote(urlparse(url).path)).stem
    return _slugify(stem)


def _challenge_page(data: dict, status: int) -> bool:
    title = clean_text(data.get("title")).lower()
    text = clean_text(data.get("text")).lower()
    if data.get("cf"):
        return True
    if any(marker in title for marker in CHALLENGE_TITLE_MARKERS):
        return True
    if any(marker in text for marker in CHALLENGE_TEXT_MARKERS):
        return True
    if status in BLOCKED_STATUS and not data.get("anchors") and not data.get("h1"):
        return True
    return False


class _PageHTMLParser(HTMLParser):
    """Extract title, h1, text and heading-scoped anchors from static HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.in_title = False
        self.heading_tag = ""
        self.heading_parts: list[str] = []
        self.h1 = ""
        self.section = ""
        self.anchor_href: str | None = None
        self.anchor_parts: list[str] = []
        self.anchors: list[dict[str, str]] = []
        self.text_parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        attributes = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag in ("h1", "h2", "h3", "h4"):
            self.heading_tag = tag
            self.heading_parts = []
        if tag == "a" and attributes.get("href") is not None:
            self.anchor_href = attributes.get("href") or ""
            self.anchor_parts = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() in ("script", "style", "noscript", "svg"):
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag == "title":
            self.in_title = False
        if tag in ("h1", "h2", "h3", "h4") and self.heading_tag == tag:
            self.section = clean_text(" ".join(self.heading_parts))
            if tag == "h1" and not self.h1:
                self.h1 = self.section
            self.heading_tag = ""
            self.heading_parts = []
        if tag == "a" and self.anchor_href is not None:
            text = clean_text(" ".join(self.anchor_parts))
            self.anchors.append(
                {"href": self.anchor_href, "text": text, "section": self.section}
            )
            self.anchor_href = None
            self.anchor_parts = []

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        if self.in_title:
            self.title_parts.append(data)
        if self.heading_tag:
            self.heading_parts.append(data)
        if self.anchor_href is not None:
            self.anchor_parts.append(data)
        self.text_parts.append(data)


def parse_page_html(html_text: str, page_url: str) -> dict:
    """Parse a static page into the same shape as the Playwright evaluator."""
    parser = _PageHTMLParser()
    try:
        parser.feed(html_text or "")
        parser.close()
    except Exception:  # noqa: BLE001 - keep whatever was parsed from a damaged page
        pass
    anchors: list[dict] = []
    for anchor in parser.anchors:
        href = str(anchor.get("href") or "").strip()
        if href:
            anchor = {**anchor, "href": urljoin(page_url, href)}
        anchors.append(anchor)
    lower = (html_text or "").lower()
    return {
        "title": clean_text(" ".join(parser.title_parts)),
        "h1": parser.h1,
        "text": clean_text(" ".join(parser.text_parts))[:200000],
        "anchors": anchors,
        "cf": "cf-chl" in lower or "_cf_chl_opt" in lower,
    }


def load_page_http(
    url: str,
    *,
    timeout: float = 30.0,
    proxy_base: str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict:
    """Load a discovery page with plain HTTP (used for the static NHSD mirror)."""
    last_error = ""
    for attempt in range(1, 3):
        try:
            response = requests.get(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml",
                },
                timeout=timeout,
            )
        except requests.RequestException as error:
            last_error = str(error)
            if attempt < 2:
                time.sleep(1.0)
                continue
            raise BrowserError(f"plain HTTP page failed for {url}: {last_error}") from error
        status = int(getattr(response, "status_code", 0) or 0)
        if status in BLOCKED_STATUS:
            raise BrowserBlocked(f"HTTP {status} for {url}")
        if status != 200:
            last_error = f"HTTP {status}"
            if attempt < 2 and status in (429, 500, 502, 503, 504):
                time.sleep(1.0)
                continue
            raise BrowserError(f"HTTP {status} for {url}")
        data = parse_page_html(str(getattr(response, "text", "") or ""), url)
        if _challenge_page(data, status):
            title = clean_text(data.get("title"))
            raise BrowserBlocked(
                f"Cloudflare/WAF challenge page for {url} (HTTP {status}, title {title!r})"
            )
        data["status"] = status
        if proxy_base:
            data["anchors"] = canonicalise_anchors(data.get("anchors") or [], proxy_base)
        if log:
            log(f"nhs-digital: loaded {url} over plain HTTP")
        return data
    raise BrowserError(f"plain HTTP page failed for {url}: {last_error or 'no response'}")


_PAGE_JS = """
() => {
  const out = [];
  const headings = Array.from(document.querySelectorAll('h1,h2,h3,h4'));
  for (const a of Array.from(document.querySelectorAll('a[href]'))) {
    let section = '';
    for (const h of headings) {
      const rel = h.compareDocumentPosition(a);
      if (rel & Node.DOCUMENT_POSITION_FOLLOWING) {
        section = (h.innerText || h.textContent || '').trim();
      } else {
        break;
      }
    }
    out.push({
      href: a.href,
      text: (a.innerText || a.textContent || '').trim(),
      section: section,
    });
  }
  const h1 = document.querySelector('h1');
  const html = document.documentElement ? document.documentElement.innerHTML : '';
  return {
    title: document.title || '',
    h1: h1 ? (h1.innerText || h1.textContent || '').trim() : '',
    text: (document.body ? (document.body.innerText || document.body.textContent || '') : '').slice(0, 200000),
    anchors: out,
    cf: Boolean(window._cf_chl_opt) || html.includes('cf-chl'),
  };
}
"""


class PlaywrightBrowser:
    """One headless Chromium page, used strictly one request at a time."""

    def __init__(
        self,
        *,
        timeout_ms: int = 60000,
        delay: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.timeout_ms = timeout_ms
        self.delay = delay
        self.sleep = sleep
        self.log = log or (lambda message: None)
        self.requests_made = 0
        self.proxy_base = DISCOVERY_PROXY_BASE
        self.use_proxy = False
        self.proxy_pages = 0
        self.proxy_http_pages = 0
        self._last_request = 0.0
        self._playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self._start()

    def _start(self) -> None:
        try:
            from playwright.sync_api import Error as PlaywrightError  # noqa: F401
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise BrowserError(
                "Playwright is not installed; run pip install playwright and "
                "playwright install --with-deps chromium"
            ) from error
        self._playwright = sync_playwright().start()
        launch_errors: list[str] = []
        for options in (
            {"headless": True, "channel": "chromium", "args": ["--no-sandbox", "--disable-dev-shm-usage"]},
            {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]},
        ):
            try:
                self.browser = self._playwright.chromium.launch(**options)
                break
            except Exception as error:  # noqa: BLE001 - try the bundled headless shell
                launch_errors.append(f"{options}: {error}")
        if self.browser is None:
            self._playwright.stop()
            self._playwright = None
            raise BrowserError("Chromium could not be launched: " + "; ".join(launch_errors))
        self.context = self.browser.new_context(
            viewport={"width": 1366, "height": 768},
            locale="en-GB",
            timezone_id="Europe/London",
        )
        self.page = self.context.new_page()
        self.page.set_default_navigation_timeout(self.timeout_ms)
        self.page.set_default_timeout(self.timeout_ms)

    def _pause(self) -> None:
        if self.delay <= 0:
            return
        wait = self._last_request + self.delay - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last_request = time.monotonic()

    def _mirror_page(self, url: str, *, direct_error: BrowserBlocked | None = None) -> dict:
        mirror_url = proxy_page_url(url, self.proxy_base)
        errors: list[str] = []
        try:
            data = load_page_http(
                mirror_url,
                timeout=max(10.0, min(30.0, self.timeout_ms / 1000.0)),
                proxy_base=self.proxy_base,
                log=self.log,
            )
            self.proxy_http_pages += 1
            return data
        except BrowserError as http_error:
            errors.append(f"plain HTTP mirror failed: {http_error}")
        try:
            data = self._load_page(mirror_url, proxy_base=self.proxy_base)
            return data
        except BrowserError as mirror_error:
            errors.append(f"browser mirror failed: {mirror_error}")
            prefix = f"{direct_error}; " if direct_error is not None else ""
            raise BrowserBlocked(prefix + "; ".join(errors)) from mirror_error

    def get_page(self, url: str) -> dict:
        """Load a page, falling back to the public NHSD mirror if challenged."""
        direct_digital = urlparse(url).hostname == "digital.nhs.uk"
        if self.use_proxy and self.proxy_base and direct_digital:
            data = self._mirror_page(url)
            self.proxy_pages += 1
            return data
        try:
            return self._load_page(url)
        except BrowserBlocked as error:
            if not self.proxy_base or not direct_digital:
                raise
            self.log(
                "nhs-digital: direct challenge did not clear; reading "
                f"{url} through NHSD mirror {self.proxy_base}"
            )
            data = self._mirror_page(url, direct_error=error)
            self.use_proxy = True
            self.proxy_pages += 1
            return data

    def _load_page(self, url: str, *, proxy_base: str | None = None) -> dict:
        """Load one page and return its title, h1, text and anchors with headings."""
        last_error: Exception | None = None
        for attempt in range(1, NAVIGATION_ATTEMPTS + 1):
            self._pause()
            self.requests_made += 1
            try:
                response = self.page.goto(
                    url, wait_until="domcontentloaded", timeout=self.timeout_ms
                )
            except Exception as error:  # noqa: BLE001 - report a clear browser error
                last_error = error
                if attempt < NAVIGATION_ATTEMPTS:
                    self.log(
                        f"nhs-digital: navigation attempt {attempt} failed for {url}; retrying"
                    )
                    self.sleep(min(30.0, float(2 ** attempt)))
                    continue
                raise BrowserError(f"browser navigation failed for {url}: {error}") from error
            status = response.status if response is not None else 0
            deadline = time.monotonic() + CHALLENGE_WAIT_SECONDS
            while True:
                try:
                    data = self.page.evaluate(_PAGE_JS)
                except Exception as error:  # noqa: BLE001 - page changed during challenge
                    data = {"title": self.page.title(), "h1": "", "text": "", "anchors": [], "cf": True}
                    last_error = error
                if isinstance(data, dict) and not _challenge_page(data, status):
                    if status >= 400 and not (data.get("anchors") or data.get("h1")):
                        message = f"HTTP {status} for {url}"
                        if status in BLOCKED_STATUS:
                            raise BrowserBlocked(message)
                        raise BrowserError(message)
                    data["status"] = status
                    if proxy_base:
                        data["anchors"] = canonicalise_anchors(
                            data.get("anchors") or [], proxy_base
                        )
                    return data
                if time.monotonic() >= deadline:
                    title = clean_text((data or {}).get("title"))
                    raise BrowserBlocked(
                        f"Cloudflare/WAF browser challenge did not clear for {url} "
                        f"(HTTP {status}, title {title!r})"
                    )
                self.sleep(1.5)
        raise BrowserError(f"browser navigation failed for {url}: {last_error}")

    def close(self) -> None:
        try:
            if self.context is not None:
                self.context.close()
            if self.browser is not None:
                self.browser.close()
        except Exception:  # noqa: BLE001 - cleanup must not hide the run result
            pass
        finally:
            if self._playwright is not None:
                try:
                    self._playwright.stop()
                except Exception:  # noqa: BLE001
                    pass
                self._playwright = None


class BrowserFetcher:
    """File downloader that uses the Chromium context's request client."""

    RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})

    def __init__(self, browser: PlaywrightBrowser, *, attempts: int = 4) -> None:
        self.browser = browser
        self.requests_made = 0
        self.attempts = max(1, int(attempts))
        self.backoff = 2.0
        # Large files need more than the page navigation timeout.
        self.download_timeout_ms = max(self.browser.timeout_ms, 300000)

    def _request(self, url: str, *, method: str = "GET", headers: dict[str, str] | None = None):
        last_error: object = "no response"
        for attempt in range(1, self.attempts + 1):
            self.browser._pause()
            self.browser.requests_made += 1
            self.requests_made += 1
            timeout = self.download_timeout_ms if method != "HEAD" else self.browser.timeout_ms
            try:
                response = self.browser.context.request.fetch(
                    url,
                    method=method,
                    headers=headers or {"Accept": "*/*"},
                    timeout=timeout,
                    fail_on_status_code=False,
                )
                status = int(getattr(response, "status", 0) or 0)
            except Exception as error:  # noqa: BLE001 - retry a failed browser request
                last_error = error
                if attempt < self.attempts:
                    self.browser.sleep(min(30.0, self.backoff ** attempt))
                    continue
                raise BrowserError(f"browser request failed for {url}: {error}") from error
            if status in self.RETRYABLE_STATUS and attempt < self.attempts:
                retry_after = self._headers(response).get("retry-after")
                wait = min(30.0, self.backoff ** attempt)
                if retry_after:
                    try:
                        wait = max(wait, min(60.0, float(retry_after)))
                    except ValueError:
                        pass
                dispose = getattr(response, "dispose", None)
                if callable(dispose):
                    try:
                        dispose()
                    except Exception:  # noqa: BLE001 - cleanup only
                        pass
                self.browser.sleep(wait)
                last_error = f"HTTP {status}"
                continue
            return response
        raise BrowserError(f"browser request failed for {url}: {last_error}")

    @staticmethod
    def _headers(response) -> dict[str, str]:
        return {str(key).lower(): str(value) for key, value in (response.headers or {}).items()}

    @staticmethod
    def _size_from_headers(headers: dict[str, str]) -> int | None:
        try:
            return int(headers.get("content-length", ""))
        except ValueError:
            return None

    def _head_size(self, url: str) -> int | None:
        try:
            response = self._request(url, method="HEAD")
        except Exception:  # noqa: BLE001 - a missing HEAD is fine, GET still checks the limit
            return None
        headers = self._headers(response)
        if int(getattr(response, "status", 0) or 0) != 200:
            return None
        return self._size_from_headers(headers)

    def _raise_status(self, response, url: str) -> None:
        status = int(getattr(response, "status", 0) or 0)
        if status in (200, 304):
            return
        body = b""
        try:
            body = response.body()[:2000]
        except Exception:  # noqa: BLE001
            pass
        lower = body.decode("utf-8", errors="replace").lower()
        if status in BLOCKED_STATUS or any(
            marker in lower for marker in ("just a moment", "cf-chl", "access denied")
        ):
            raise BrowserBlocked(f"HTTP {status} browser challenge or access block for {url}")
        raise FetchError(f"HTTP {status} for {url}")

    def _write_target(self, target: Path, payload: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        part.write_bytes(payload)
        os.replace(part, target)

    def download(self, url: str, target: Path, *, max_bytes: int | None = None) -> dict[str, object]:
        if max_bytes:
            size = self._head_size(url)
            if size is not None and size > max_bytes:
                raise FileTooLarge(url, size, max_bytes)
        response = self._request(url)
        self._raise_status(response, url)
        headers = self._headers(response)
        length = self._size_from_headers(headers)
        if max_bytes and length is not None and length > max_bytes:
            raise FileTooLarge(url, length, max_bytes)
        try:
            payload = response.body()
        except Exception as error:  # noqa: BLE001 - report a body read failure cleanly
            raise BrowserError(f"browser download body failed for {url}: {error}") from error
        if not payload:
            raise FetchError(f"empty response for {url}")
        if max_bytes and len(payload) > max_bytes:
            raise FileTooLarge(url, len(payload), max_bytes)
        self._write_target(target, payload)
        return {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
            "etag": headers.get("etag"),
            "last_modified": headers.get("last-modified"),
        }

    def download_conditional(
        self,
        url: str,
        target: Path,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        max_bytes: int | None = None,
    ) -> tuple[int, dict[str, object] | None]:
        headers_in = {"Accept": "*/*"}
        if etag:
            headers_in["If-None-Match"] = etag
        if last_modified:
            headers_in["If-Modified-Since"] = last_modified
        response = self._request(url, headers=headers_in)
        status = int(getattr(response, "status", 0) or 0)
        if status == 304:
            return 304, None
        self._raise_status(response, url)
        headers = self._headers(response)
        length = self._size_from_headers(headers)
        if max_bytes and length is not None and length > max_bytes:
            raise FileTooLarge(url, length, max_bytes)
        try:
            payload = response.body()
        except Exception as error:  # noqa: BLE001 - report a body read failure cleanly
            raise BrowserError(f"browser download body failed for {url}: {error}") from error
        if not payload:
            raise FetchError(f"empty response for {url}")
        if max_bytes and len(payload) > max_bytes:
            raise FileTooLarge(url, len(payload), max_bytes)
        self._write_target(target, payload)
        return 200, {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
            "etag": headers.get("etag"),
            "last_modified": headers.get("last-modified"),
        }


class FallbackFileFetcher:
    """Use the browser download first; fall back to plain HTTP for file host errors."""

    def __init__(self, primary, fallback, *, log: Callable[[str], None] | None = None, enabled: bool = True) -> None:
        self.primary = primary
        self.fallback = fallback
        self.log = log or (lambda message: None)
        self.enabled = enabled
        self.fallback_urls: list[str] = []
        self.fallback_reasons: dict[str, str] = {}
        self.requests_made = 0

    def _can_fallback(self, url: str) -> bool:
        return self.enabled and urlparse(url).hostname == "files.digital.nhs.uk"

    def _record(self, url: str, error: Exception) -> None:
        if url not in self.fallback_reasons:
            self.fallback_urls.append(url)
        self.fallback_reasons[url] = str(error)

    def download(self, url: str, target: Path, *, max_bytes: int | None = None) -> dict[str, object]:
        try:
            return self.primary.download(url, target, max_bytes=max_bytes)
        except FileTooLarge:
            raise
        except (BrowserError, FetchError, OSError) as error:
            if not self._can_fallback(url):
                raise
            self.log(
                f"nhs-digital: browser download failed for {url} ({error}); "
                "retrying with the plain HTTP streaming fallback"
            )
            try:
                result = self.fallback.download(url, target, max_bytes=max_bytes)
            except Exception as fallback_error:  # noqa: BLE001
                raise BrowserBlocked(
                    f"{error}; plain HTTP fallback failed: {fallback_error}"
                ) from fallback_error
            self._record(url, error)
            return result

    def download_conditional(
        self,
        url: str,
        target: Path,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        max_bytes: int | None = None,
    ) -> tuple[int, dict[str, object] | None]:
        try:
            return self.primary.download_conditional(
                url,
                target,
                etag=etag,
                last_modified=last_modified,
                max_bytes=max_bytes,
            )
        except FileTooLarge:
            raise
        except (BrowserError, FetchError, OSError) as error:
            if not self._can_fallback(url):
                raise
            self.log(
                f"nhs-digital: browser download failed for {url} ({error}); "
                "retrying with the plain HTTP streaming fallback"
            )
            try:
                result = self.fallback.download_conditional(
                    url,
                    target,
                    etag=etag,
                    last_modified=last_modified,
                    max_bytes=max_bytes,
                )
            except Exception as fallback_error:  # noqa: BLE001
                raise BrowserBlocked(
                    f"{error}; plain HTTP fallback failed: {fallback_error}"
                ) from fallback_error
            self._record(url, error)
            return result


def collect(
    collector: Collector,
    *,
    url: str = BASE_URL,
    browser=None,
    series: tuple[dict[str, str], ...] | list[dict[str, str]] | None = None,
) -> dict[str, object]:
    definitions = list(series or SERIES)
    report: dict[str, object] = {
        "source": "nhs-digital",
        "status": "failed",
        "url": url,
        "method": "playwright-chromium",
        "license": "Open Government Licence v3.0 (OGL)",
        "update_rhythm": "varies by series (monthly, quarterly and annual)",
        "series": [],
        "work_areas": [],
        "files": [],
        "blocked": [],
        "fallback_downloads": [],
        "rows": 0,
        "discovery_proxy": {"base": "", "pages": 0},
        "notes": [],
        "error": None,
        "browser_requests": 0,
    }
    report_series: list[dict[str, object]] = report["series"]  # type: ignore[assignment]
    blocked: list[dict[str, object]] = report["blocked"]  # type: ignore[assignment]
    fallback_downloads: list[dict[str, object]] = report["fallback_downloads"]  # type: ignore[assignment]
    notes: list[str] = report["notes"]  # type: ignore[assignment]
    owns_browser = browser is None
    browser_obj = browser
    try:
        if browser_obj is None:
            browser_obj = PlaywrightBrowser(
                timeout_ms=max(1, int(collector.options.timeout)) * 1000,
                delay=max(0.0, float(collector.options.delay)),
                log=collector.log,
            )
        fetcher_obj = getattr(browser_obj, "fetcher", None)
        if fetcher_obj is None:
            fetcher_obj = BrowserFetcher(
                browser_obj,
                attempts=max(1, int(getattr(collector.options, "attempts", 4) or 4)),
            )
        if not isinstance(fetcher_obj, FallbackFileFetcher):
            fetcher_obj = FallbackFileFetcher(
                fetcher_obj,
                collector.fetcher,
                log=collector.log,
                enabled=bool(getattr(collector.options, "nhs_digital_http_fallback", True)),
            )
    except BrowserError as error:
        message = str(error)
        report["error"] = message
        notes.append(f"Browser could not start: {message}")
        for spec in definitions:
            report_series.append(
                {
                    "work_area": spec["work_area"],
                    "slug": spec["slug"],
                    "title": spec["title"],
                    "series_url": f"{url.rstrip('/')}/{spec['slug']}",
                    "update_rhythm": spec.get("update_rhythm", ""),
                    "status": "failed",
                    "rows": 0,
                    "files": [],
                    "notes": [],
                    "error": message,
                    "blocked": True,
                }
            )
            blocked.append(
                {
                    "kind": "browser",
                    "series": spec["slug"],
                    "url": f"{url.rstrip('/')}/{spec['slug']}",
                    "reason": message,
                }
            )
        collector.log(f"nhs-digital: FAILED {message}")
        return report

    pending: list[dict[str, object]] = []
    rows_total = 0
    try:
        # Discover every series -> latest edition -> data file links.
        for series_index, spec in enumerate(definitions):
            slug = spec["slug"]
            series_url = f"{url.rstrip('/')}/{slug}"
            entry: dict[str, object] = {
                "work_area": spec["work_area"],
                "slug": slug,
                "title": spec["title"],
                "series_url": series_url,
                "edition_url": "",
                "edition_title": "",
                "period": "",
                "update_rhythm": spec.get("update_rhythm", ""),
                "status": "empty",
                "rows": 0,
                "files": [],
                "child_pages": [],
                "notes": [],
                "error": None,
                "blocked": False,
            }
            entry_notes: list[str] = entry["notes"]  # type: ignore[assignment]
            report_series.append(entry)
            try:
                series_page = browser_obj.get_page(series_url)
            except BrowserBlocked as error:
                entry["status"] = "failed"
                entry["blocked"] = True
                entry["error"] = str(error)
                blocked.append(
                    {"kind": "series", "series": slug, "url": series_url, "reason": str(error)}
                )
                collector.log(f"nhs-digital {slug}: BLOCKED {error}")
                continue
            except BrowserError as error:
                entry["status"] = "failed"
                entry["error"] = str(error)
                collector.log(f"nhs-digital {slug}: FAILED {error}")
                continue
            edition, selection_note = select_latest_edition(
                series_page.get("anchors") or [], series_url
            )
            if edition is None:
                entry["status"] = "empty"
                entry_notes.append(selection_note)
                collector.log(f"nhs-digital {slug}: EMPTY {selection_note}")
                continue
            edition_url = str(edition["href"])
            edition_title = clean_text(edition.get("text")) or clean_text(series_page.get("h1"))
            entry["edition_url"] = edition_url
            entry["edition_title"] = edition_title
            edition_slug = edition_url.rstrip("/").rsplit("/", 1)[-1]
            period = edition_period(edition_title, edition_slug)
            period_label = period.label if period else ""
            entry["period"] = period_label
            entry_notes.append(selection_note)
            try:
                edition_page = browser_obj.get_page(edition_url)
            except BrowserBlocked as error:
                entry["status"] = "failed"
                entry["blocked"] = True
                entry["error"] = str(error)
                blocked.append(
                    {"kind": "series", "series": slug, "url": edition_url, "reason": str(error)}
                )
                collector.log(f"nhs-digital {slug}: BLOCKED edition {error}")
                continue
            except BrowserError as error:
                entry["status"] = "failed"
                entry["error"] = str(error)
                collector.log(f"nhs-digital {slug}: FAILED edition {error}")
                continue
            if period is None:
                period = edition_period(
                    edition_title, edition_slug, str(edition_page.get("text") or "")
                )
                period_label = period.label if period else ""
                entry["period"] = period_label
            anchors = list(edition_page.get("anchors") or [])
            links = data_file_links(anchors)
            child_pages = child_data_pages(anchors, edition_url)
            for child_url in child_pages:
                try:
                    child_page = browser_obj.get_page(child_url)
                except BrowserBlocked as error:
                    entry_notes.append(f"Data sets page blocked: {child_url}: {error}")
                    blocked.append(
                        {
                            "kind": "series",
                            "series": slug,
                            "url": child_url,
                            "reason": str(error),
                        }
                    )
                    continue
                except BrowserError as error:
                    entry_notes.append(f"Data sets page failed: {child_url}: {error}")
                    continue
                entry["child_pages"].append(child_url)  # type: ignore[union-attr]
                links.extend(data_file_links(child_page.get("anchors") or []))
            unique_links: list[FileLink] = []
            seen_urls: set[str] = set()
            for link in links:
                if link.url in seen_urls:
                    continue
                seen_urls.add(link.url)
                unique_links.append(link)
            entry["files_found"] = len(unique_links)
            if not unique_links:
                if slug in SERIES_NOTES:
                    entry_notes.append(SERIES_NOTES[slug])
                else:
                    entry_notes.append(
                        "no CSV/XLSX/XLS/ODS/ZIP file links on the latest edition page"
                    )
                collector.log(f"nhs-digital {slug}: EMPTY no data file links")
                continue
            for file_index, link in enumerate(unique_links):
                pending.append(
                    {
                        "series_index": series_index,
                        "file_index": file_index,
                        "order": (series_index, file_index),
                        "series": entry,
                        "work_area": spec["work_area"],
                        "series_slug": slug,
                        "url": link.url,
                        "title": link.text,
                        "size_hint": link.size_hint,
                        "period": period,
                        "period_label": period_label,
                        "dataset": dataset_name_from_file(link.url),
                        "edition_url": edition_url,
                    }
                )

        # Process small files first across all series so every work area gets
        # a chance to contribute before the source row cap is reached.
        pending.sort(
            key=lambda item: (
                int(item["size_hint"]) if item["size_hint"] is not None else 10**15,
                int(item["order"][0]),  # type: ignore[index]
                int(item["order"][1]),  # type: ignore[index]
            )
        )
        max_mb = collector.options.nhs_digital_max_file_mb
        for item in pending:
            series_entry = item["series"]
            assert isinstance(series_entry, dict)
            series_files_tmp = series_entry.setdefault("_files_tmp", [])
            url_file = str(item["url"])
            file_name = url_filename(url_file)
            suffix = Path(file_name).suffix.lower()
            file_entry: dict[str, object] = {
                "url": url_file,
                "file_name": file_name,
                "format": suffix.lstrip("."),
                "status": "ok",
                "series": item["series_slug"],
                "work_area": item["work_area"],
                "dataset": item["dataset"],
                "link_text": item["title"],
                "size_hint": item.get("size_hint"),
                "sha256": "",
                "bytes": 0,
                "from_cache": False,
                "fetched_at": "",
                "rows": 0,
                "rows_in": 0,
                "gaps": {},
                "metrics": 0,
                "note": "",
                "error": None,
                "blocked": False,
            }
            if collector.dry_run:
                file_entry["status"] = "discovered"
                series_files_tmp.append((item["order"], file_entry))  # type: ignore[union-attr]
                continue
            try:
                cached = collector.download(
                    "nhs-digital",
                    url_file,
                    fetcher=fetcher_obj,
                    max_file_mb=max_mb,
                )
            except FileTooLarge as error:
                note = (
                    f"over the {max_mb:g} MB NHS Digital file guard; listed as a gap ({error})"
                )
                file_entry.update(
                    {"status": "skipped_oversize", "error": str(error), "note": note}
                )
                collector.record_file(
                    source="nhs-digital",
                    area=str(item["series_slug"]),
                    dataset=str(item["dataset"]),
                    period_label=str(item["period_label"]),
                    url=url_file,
                    area_url=str(item["edition_url"]),
                    status="skipped_oversize",
                    note=note,
                )
                series_files_tmp.append((item["order"], file_entry))  # type: ignore[union-attr]
                collector.log(f"nhs-digital {item['series_slug']}/{file_name}: SKIPPED oversize")
                continue
            except BrowserBlocked as error:
                file_entry.update(
                    {
                        "status": "failed",
                        "blocked": True,
                        "error": str(error),
                        "note": "blocked; recorded as a gap",
                    }
                )
                blocked.append(
                    {
                        "kind": "file",
                        "series": item["series_slug"],
                        "url": url_file,
                        "reason": str(error),
                    }
                )
                collector.record_file(
                    source="nhs-digital",
                    area=str(item["series_slug"]),
                    dataset=str(item["dataset"]),
                    period_label=str(item["period_label"]),
                    url=url_file,
                    area_url=str(item["edition_url"]),
                    status="failed",
                    note=str(error),
                )
                series_files_tmp.append((item["order"], file_entry))  # type: ignore[union-attr]
                collector.log(f"nhs-digital {item['series_slug']}/{file_name}: BLOCKED {error}")
                continue
            except (FetchError, OSError) as error:
                file_entry.update(
                    {"status": "failed", "error": str(error), "note": "download failed"}
                )
                collector.record_file(
                    source="nhs-digital",
                    area=str(item["series_slug"]),
                    dataset=str(item["dataset"]),
                    period_label=str(item["period_label"]),
                    url=url_file,
                    area_url=str(item["edition_url"]),
                    status="failed",
                    note=str(error),
                )
                series_files_tmp.append((item["order"], file_entry))  # type: ignore[union-attr]
                collector.log(f"nhs-digital {item['series_slug']}/{file_name}: FAILED {error}")
                continue
            file_entry.update(
                {
                    "sha256": cached.sha256,
                    "bytes": cached.bytes,
                    "from_cache": cached.from_cache,
                    "fetched_at": cached.fetched_at,
                }
            )
            route = "playwright-chromium"
            fallback_reason = ""
            if isinstance(fetcher_obj, FallbackFileFetcher) and url_file in fetcher_obj.fallback_reasons:
                route = "http-fallback"
                fallback_reason = fetcher_obj.fallback_reasons[url_file]
                file_entry["download_note"] = (
                    f"browser download failed ({fallback_reason}); plain HTTP fallback worked"
                )
                fallback_downloads.append(
                    {
                        "series": item["series_slug"],
                        "url": url_file,
                        "reason": fallback_reason,
                    }
                )
            file_entry["download_route"] = route
            period = item["period"]
            context = RowContext(
                source="nhs-digital",
                area=str(item["series_slug"]),
                dataset=str(item["dataset"]),
                period=period if isinstance(period, Period) else None,
                source_url=url_file,
                sha256=cached.sha256,
                fetched_at=cached.fetched_at,
            )
            result = process_file(cached.path, context, collector.emit)
            rows_total += result.rows_out
            if result.error:
                status = "partial" if result.rows_out else "failed"
            elif result.rows_out == 0:
                status = "empty"
            else:
                status = "ok"
            note = "; ".join(result.notes)
            if status == "empty" and not result.error:
                empty_note = (
                    "downloaded and parsed; no numeric metric columns "
                    "(metadata or reference file, not a fetch failure)"
                )
                note = f"{note}; {empty_note}" if note else empty_note
            file_entry.update(
                {
                    "status": status,
                    "rows": result.rows_out,
                    "rows_in": result.rows_in,
                    "gaps": result.gaps,
                    "metrics": len(result.metrics),
                    "note": note,
                    "error": result.error,
                }
            )
            collector.record_file(
                source="nhs-digital",
                area=str(item["series_slug"]),
                dataset=str(item["dataset"]),
                period_label=str(item["period_label"]),
                url=url_file,
                area_url=str(item["edition_url"]),
                cached=cached,
                result=result,
                status=status if status != "ok" else None,
                note=note,
            )
            series_files_tmp.append((item["order"], file_entry))  # type: ignore[union-attr]
            collector.log(
                f"nhs-digital {item['series_slug']}/{file_name}: {status} "
                f"{result.rows_out:,} rows"
            )
    except BrowserError as error:
        report["error"] = str(error)
        notes.append(f"Browser stopped early: {error}")
        blocked.append({"kind": "browser", "series": "", "url": url, "reason": str(error)})
    finally:
        if owns_browser and browser_obj is not None:
            close = getattr(browser_obj, "close", None)
            if callable(close):
                close()

    # Finalise series entries and flatten files in configured order.
    flat_files: list[dict[str, object]] = []
    all_files: list[dict[str, object]] = []
    failed_series = 0
    blocked_series = 0
    empty_series = 0
    for entry in report_series:
        tmp = entry.pop("_files_tmp", [])
        tmp_sorted = sorted(tmp, key=lambda pair: pair[0])
        files = [pair[1] for pair in tmp_sorted]
        entry["files"] = files
        entry["files_found"] = int(entry.get("files_found") or len(files))
        series_rows = sum(int(file.get("rows") or 0) for file in files)
        entry["rows"] = series_rows
        if entry.get("blocked"):
            blocked_series += 1
        if series_rows > 0:
            entry["status"] = "ok"
        elif entry.get("error"):
            entry["status"] = "failed"
            failed_series += 1
        elif files and any(file.get("status") == "failed" for file in files):
            entry["status"] = "failed"
            failed_series += 1
        else:
            entry["status"] = "empty"
            empty_series += 1
        for file in files:
            flat_files.append(file)
            all_files.append(file)

    report["files"] = flat_files
    report["rows"] = rows_total
    report["series_ok"] = sum(1 for entry in report_series if entry.get("status") == "ok")
    report["series_failed"] = sum(1 for entry in report_series if entry.get("status") == "failed")
    report["series_empty"] = sum(1 for entry in report_series if entry.get("status") == "empty")
    report["series_blocked"] = blocked_series
    report["files_blocked"] = sum(1 for item in all_files if item.get("blocked"))
    report["files_empty"] = sum(1 for item in all_files if item.get("status") == "empty")
    report["file_size_guard_mb"] = float(collector.options.nhs_digital_max_file_mb)
    report["browser_requests"] = int(getattr(browser_obj, "requests_made", 0) or 0)
    proxy_pages = int(getattr(browser_obj, "proxy_pages", 0) or 0)
    proxy_base = str(getattr(browser_obj, "proxy_base", "") or "")
    report["discovery_proxy"] = {"base": proxy_base if proxy_pages else "", "pages": proxy_pages}
    report["work_areas"] = [
        {
            "work_area": work_area,
            "series": sum(1 for entry in report_series if entry.get("work_area") == work_area),
            "series_ok": sum(
                1
                for entry in report_series
                if entry.get("work_area") == work_area and entry.get("status") == "ok"
            ),
            "rows": sum(
                int(entry.get("rows") or 0)
                for entry in report_series
                if entry.get("work_area") == work_area
            ),
            "datasets": sum(
                len(entry.get("files") or [])
                for entry in report_series
                if entry.get("work_area") == work_area
            ),
        }
        for work_area in WORK_AREAS
    ]
    notes.append(
        "Discovery and downloads use one headless Chromium session (Playwright); "
        "other sources keep the plain HTTP fetcher."
    )
    notes.append("Data is published under the Open Government Licence v3.0 (OGL).")
    notes.append("No source row cap and no per-file row cap.")
    if fallback_downloads:
        notes.append(
            f"{len(fallback_downloads)} file(s) were downloaded through the plain "
            "HTTP streaming fallback after the browser download failed; see "
            "fallback_downloads."
        )
    if proxy_pages:
        notes.append(
            "The direct Cloudflare challenge did not clear; discovery read "
            f"{proxy_pages} page(s) through the public NHSD mirror {proxy_base} "
            "in the same Chromium session. Recorded source URLs remain "
            "digital.nhs.uk URLs."
        )
    if blocked:
        notes.append(f"{len(blocked)} blocked item(s) recorded; see blocked list and docs/sources.md.")
    if collector.capped_rows.get("nhs-digital"):
        notes.append(
            f"row cap reached; {collector.capped_rows['nhs-digital']:,} rows were not added"
        )
    if rows_total > 0:
        report["status"] = "ok"
    elif any(entry.get("status") == "failed" for entry in report_series) or report.get("error"):
        report["status"] = "failed"
    elif collector.dry_run and any(entry.get("files_found") for entry in report_series):
        report["status"] = "ok"
    else:
        report["status"] = "empty"
    if report["status"] != "ok" and report.get("error"):
        collector.log(f"nhs-digital: {report['status']} ({report['error']})")
    else:
        collector.log(
            f"nhs-digital: {report['status']} {rows_total:,} rows across "
            f"{report['series_ok']} series; {len(blocked)} blocked item(s)"
        )
    return report
