"""Facts and Dimensions catalogue coverage checklist.

The catalogue is a vendor list of public health and care tables.  This module
matches each catalogue entry to the datasets collected by the pipeline and
records why an England/UK entry is out of scope, not yet collected, too large,
or has no source.  It never downloads from the vendor: source URLs point at the
original public publisher.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

CATALOGUE_PATH = Path("data/reference/facts_and_dimensions_catalogue.json")
COVERAGE_PATH = Path("data/reference/facts_and_dimensions_coverage.json")
COVERAGE_CSV_PATH = Path("data/reference/facts_and_dimensions_coverage.csv")
COVERAGE_MD_PATH = Path("data/reference/facts_and_dimensions_coverage.md")

NON_ENGLAND_DOMAINS = {
    "publichealthscotland.scot",
    "www.publichealthscotland.scot",
    "stats.gov.wales",
    "dhcw.nhs.wales",
    "www.health-ni.gov.uk",
    "www.nisra.gov.uk",
    "data.nisra.gov.uk",
    "www.ine.pt",
    "transparencia.sns.gov.pt",
    "www.nrscotland.gov.uk",
    "www.datadictionary.wales.nhs.uk",
    "www.gov.wales",
    "www.scotland.gov.uk",
    "www.gov.scot",
    "www.ndc.scot.nhs.uk",
    "nwssp.nhs.wales",
    "www.opendata.nhs.scot",
    "www.opendatani.gov.uk",
    "www.nhs.wales",
    "databank.worldbank.org",
    "data.unicef.org",
    "www.ine.pt",
    "www.who.int",
    "data.oecd.org",
    "ec.europa.eu",
    "www.nutracheck.co.uk",
    "www.neso.energy",
    "www.data.gov.my",
    "psa.gov.ph",
    "www.accessdata.fda.gov",
    "hcup-us.ahrq.gov",
    "www.ihpa.gov.au",
    "www.loc.gov",
    "zenodo.org",
    "ourworldindata.org",
    "docs.google.com",
    "osf.io",
    "download.hl7.de",
    "data.gov.my",
}
DATA_DICTIONARY_DOMAINS = {
    "www.datadictionary.nhs.uk",
    "www.datadictionary.wales.nhs.uk",
    "datadictionary.nhs.uk",
}
NON_ENGLAND_PATTERN = re.compile(
    r"(?:\.gov\.wales|\.gov\.scot|\.nhs\.wales|\.nhs\.scot|\.gov\.my|\.gov\.ph|"
    r"\.gov\.au|\.gov\.uk\b.*(?:wales|scotland|northern-ireland)|"
    r"worldbank|unicef|ine\.pt|sns\.gov\.pt|ourworldindata|data\.oecd|who\.int)",
    re.I,
)
URL_IN_TEXT_RE = re.compile(r"https?://[^\s\]\)>,;\"']+")
VENDOR_INTERNAL_MARKERS = (
    "Release_Details.",
    "Play.",
    "ODS.",
    "dbo.",
    "Ordnance_Survey.",
    "ONS_Codes.",
    "National_Cost_Collection.",
    "cdc.",
    "Data Fed by UKHF",
    "dictionary",
)
NO_URL_REASONS = {
    "All_Codes": "no source URL: ODS schema internal lookup, not a published statistical table",
    "BranchSurgery_GPPractice_Purchaser_Hierarchy": "no source URL: vendor-derived join of NHS Digital ODS SCD tables, no standalone public table",
    "GP_GPPractice_Purchaser_Hierarchy": "no source URL: vendor-derived join of NHS Digital ODS SCD tables, no standalone public table",
    "GP_Practice_Map": "no source URL: vendor-generated GP practice map built from UKHF and Ordnance Survey tables",
    "HRG4_Chapter": "no source URL: sheet 3 of the PbR tariff workbook, not a standalone published dataset",
    "HRG4_SubChapter": "no source URL: sheet 4 of the PbR tariff workbook, not a standalone published dataset",
}
NO_URL_FOUND_REASONS = {
    "Test_Status_And_Coverage_By_Region": (
        "https://digital.nhs.uk/data-and-information/publications/statistical/breast-screening-programme/",
        "source URL found in catalogue description",
    ),
    "Uptake_Of_Invitations_By_Region": (
        "https://digital.nhs.uk/data-and-information/publications/statistical/breast-screening-programme/",
        "source URL found in catalogue description",
    ),
    "Elements_Info": (
        "https://isd.digital.nhs.uk/trud3/user/guest/group/0/pack/36",
        "NHS Digital TRUD terminology release page; a terminology pack, not a statistical table",
    ),
}


def _norm_url(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if not parsed.scheme:
        return raw.lower().rstrip("/")
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = (parsed.path or "/").rstrip("/").lower()
    return f"{parsed.scheme.lower()}://{host}{path}"


def _norm_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _tokens(value: str) -> set[str]:
    return {token for token in _norm_name(value).split() if len(token) > 2}


def _walk_report(
    value: object,
    urls: set[str],
    names: set[str],
    details: dict[str, dict[str, object]],
) -> None:
    if isinstance(value, dict):
        node_urls: list[str] = []
        for key, item in value.items():
            if isinstance(item, str):
                if key in {
                    "url", "page_url", "area_url", "api_url", "source_url",
                    "link", "href", "file_url",
                }:
                    norm = _norm_url(item)
                    urls.add(norm)
                    if norm:
                        node_urls.append(norm)
                if key in {
                    "dataset", "file_name", "slug", "name", "title",
                    "work_area", "series", "package", "source", "area", "profile",
                }:
                    names.add(_norm_name(item))
            else:
                _walk_report(item, urls, names, details)
        files = value.get("files")
        if node_urls and (files is not None or "rows" in value):
            datasets: list[str] = []
            rows = int(value.get("rows") or 0)
            if isinstance(files, list):
                for file in files:
                    if not isinstance(file, dict):
                        continue
                    name = str(file.get("dataset") or file.get("file_name") or "")
                    if name and name not in datasets:
                        datasets.append(name)
            for node_url in node_urls:
                current = details.setdefault(
                    node_url,
                    {"datasets": [], "rows": 0, "datasets_added": [], "rows_added": 0},
                )
                for name in datasets:
                    if name not in current["datasets"]:  # type: ignore[union-attr]
                        current["datasets"].append(name)  # type: ignore[union-attr]
                current["rows"] = max(int(current.get("rows") or 0), rows)
    elif isinstance(value, list):
        for item in value:
            _walk_report(item, urls, names, details)


def collected_index(
    report: dict[str, object],
) -> tuple[set[str], set[str], dict[str, dict[str, object]]]:
    urls: set[str] = set()
    names: set[str] = set()
    details: dict[str, dict[str, object]] = {}
    sources = report.get("sources") or []
    generic_sources = [
        source for source in sources
        if not (isinstance(source, dict) and source.get("source") in ("fad-england", "fad-open", "fad-bigfiles"))
    ]
    _walk_report(generic_sources, urls, names, details)
    ok_files = [
        item for item in (report.get("files") or [])
        if isinstance(item, dict) and item.get("status") in {"ok", "partial"}
    ]
    _walk_report(ok_files, urls, names, details)
    for source in sources:
        if not isinstance(source, dict):
            continue
        if source.get("source") in ("fad-england", "fad-open"):
            for page in source.get("pages") or []:
                if not isinstance(page, dict):
                    continue
                if page.get("status") != "ok" or int(page.get("rows") or 0) <= 0:
                    continue
                page_url = str(page.get("url") or "")
                if not page_url:
                    continue
                norm_page = _norm_url(page_url)
                urls.add(norm_page)
                page_datasets = [
                    str(item) for item in (page.get("datasets") or []) if item
                ]
                for dataset in page_datasets:
                    names.add(_norm_name(dataset))
                current = details.setdefault(
                    norm_page,
                    {"datasets": [], "rows": 0, "datasets_added": [], "rows_added": 0},
                )
                for dataset in page_datasets:
                    if dataset not in current["datasets"]:  # type: ignore[union-attr]
                        current["datasets"].append(dataset)  # type: ignore[union-attr]
                current["rows"] = max(int(current.get("rows") or 0), int(page.get("rows") or 0))
                for file in page.get("files") or []:
                    if not isinstance(file, dict):
                        continue
                    if file.get("status") not in {"ok", "partial"} or int(file.get("rows") or 0) <= 0:
                        continue
                    file_url = str(file.get("url") or "")
                    if file_url:
                        norm_file = _norm_url(file_url)
                        urls.add(norm_file)
                        file_dataset = str(file.get("dataset") or file.get("file_name") or "")
                        if file_dataset:
                            names.add(_norm_name(file_dataset))
                        file_detail = details.setdefault(
                            norm_file,
                            {"datasets": [], "rows": 0, "datasets_added": [], "rows_added": 0},
                        )
                        if file_dataset and file_dataset not in file_detail["datasets"]:  # type: ignore[union-attr]
                            file_detail["datasets"].append(file_dataset)  # type: ignore[union-attr]
                        file_detail["rows"] = max(
                            int(file_detail.get("rows") or 0), int(file.get("rows") or 0)
                        )
        if source.get("source") == "ohid-fingertips":
            for profile in source.get("profiles") or []:
                key = str(profile.get("profile") or "")
                if key:
                    urls.add(_norm_url(f"https://fingertips.phe.org.uk/profile/{key}"))
    urls.discard("")
    names.discard("")
    return urls, names, details


def _url_matches(source_url: str, collected_urls: set[str], paths_by_host: dict[str, list[str]] | None = None) -> bool:
    target = _norm_url(source_url)
    if not target:
        return False
    if target in collected_urls:
        return True
    target_host = urlparse(target).netloc
    target_path = urlparse(target).path.rstrip("/")
    if not target_path:
        return False
    paths = paths_by_host.get(target_host, []) if paths_by_host is not None else [
        urlparse(url).path.rstrip("/") for url in collected_urls if urlparse(url).netloc == target_host
    ]
    for path in paths:
        if path and (path.startswith(target_path + "/") or target_path.startswith(path + "/")):
            return True
    return False


def _name_matches(name: str, collected_names: set[str], names_by_token: dict[str, set[str]] | None = None) -> bool:
    target = _norm_name(name)
    if not target:
        return False
    if target in collected_names:
        return True
    target_tokens = _tokens(name)
    if len(target_tokens) < 2:
        return False
    if names_by_token is not None:
        candidates: set[str] | None = None
        for token in target_tokens:
            token_names = names_by_token.get(token)
            if not token_names:
                return False
            candidates = set(token_names) if candidates is None else candidates & token_names
            if not candidates:
                return False
        return any(target_tokens <= _tokens(candidate) for candidate in candidates or [])
    for candidate in collected_names:
        if target_tokens <= _tokens(candidate):
            return True
    return False


def _is_non_england(url: str) -> bool:
    host = urlparse(str(url or "")).netloc.lower().removeprefix("www.")
    if host in {item.removeprefix("www.") for item in NON_ENGLAND_DOMAINS}:
        return True
    if any(item.removeprefix("www.") in host for item in DATA_DICTIONARY_DOMAINS):
        return False
    return bool(NON_ENGLAND_PATTERN.search(host or str(url or "")))


def _is_dictionary_entry(entry: dict[str, object]) -> bool:
    url = str(entry.get("source_url") or "")
    host = urlparse(url).netloc.lower()
    if host in DATA_DICTIONARY_DOMAINS or "datadictionary" in host:
        return True
    desc = str(entry.get("desc") or "")
    name = str(entry.get("name") or "")
    if "datadictionary.nhs.uk" in desc.lower():
        return True
    if desc.startswith("See table All_Attribute"):
        return True
    if name.endswith("_SCD") and ("dictionary" in desc.lower() or "definition" in desc.lower() or not url):
        return True
    return False


def classify_entry(entry: dict[str, object]) -> tuple[str, str, str]:
    """Return (status, reason, source_url) for a catalogue entry before matching."""
    if entry.get("discontinued"):
        return "cannot_collect", "discontinued table", str(entry.get("source_url") or "")
    if _is_dictionary_entry(entry):
        return "cannot_collect", "NHS Data Dictionary entry (definition, not data)", str(entry.get("source_url") or "")
    url = str(entry.get("source_url") or "").strip()
    if not url:
        desc = str(entry.get("desc") or "")
        name = str(entry.get("name") or "")
        embedded = URL_IN_TEXT_RE.search(desc)
        if embedded:
            url = embedded.group(0).rstrip(".,);")
        elif name in NO_URL_FOUND_REASONS:
            url, _ = NO_URL_FOUND_REASONS[name]
        elif name in NO_URL_REASONS:
            return "cannot_collect", NO_URL_REASONS[name], ""
        if url:
            if _is_non_england(url):
                return "cannot_collect", "non-England geography", url
            host = urlparse(url).netloc.lower().removeprefix("www.")
            if host in {"hscic.gov.uk", "hscic.kahootz.com"}:
                return "cannot_collect", "legacy HSCIC URL (now NHS Digital); no live source page", url
            if host in {"isd.digital.nhs.uk", "isd.hscic.gov.uk"}:
                return "cannot_collect", "NHS Digital terminology/standards release (TRUD), not a statistical dataset", url
            return "active", "", url
        if any(marker.lower() in desc.lower() for marker in VENDOR_INTERNAL_MARKERS) or "dictionary" in desc.lower():
            return "cannot_collect", "definition or vendor internal table, no public dataset", url
        return "cannot_collect", "no source URL and no official source found by name search", url
    if _is_non_england(url):
        return "cannot_collect", "non-England geography", url
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if host in {"hscic.gov.uk", "hscic.kahootz.com"}:
        return "cannot_collect", "legacy HSCIC URL (now NHS Digital); no live source page", url
    if host in {"isd.digital.nhs.uk", "isd.hscic.gov.uk"}:
        return "cannot_collect", "NHS Digital terminology/standards release (TRUD), not a statistical dataset", url
    return "active", "", url


def build_coverage(
    catalogue: list[dict[str, object]] | dict[str, object],
    report: dict[str, object],
    previous: dict[str, object] | None = None,
) -> dict[str, object]:
    if isinstance(catalogue, dict):
        catalogue = list(catalogue.get("entries") or [])
    collected_urls, collected_names, details = collected_index(report)
    paths_by_host: dict[str, list[str]] = {}
    for url in collected_urls:
        paths_by_host.setdefault(urlparse(url).netloc, []).append(urlparse(url).path.rstrip("/"))
    names_by_token: dict[str, set[str]] = {}
    for item in collected_names:
        for token in _tokens(item):
            names_by_token.setdefault(token, set()).add(item)
    previous_entries: dict[tuple[str, str], dict[str, object]] = {}
    if previous:
        for item in previous.get("entries") or []:
            if isinstance(item, dict):
                previous_entries[(str(item.get("name") or ""), _norm_url(str(item.get("source_url") or "")))] = item
    page_status: dict[str, dict[str, object]] = {}
    oversize_urls: set[str] = set()
    gap_files: list[dict[str, object]] = []
    for source in report.get("sources") or []:
        if not isinstance(source, dict):
            continue
        if source.get("source") in ("fad-england", "fad-open"):
            for page in source.get("pages") or []:
                if isinstance(page, dict) and page.get("url"):
                    page_status[_norm_url(str(page["url"]))] = page
            for item in source.get("skipped_oversize") or []:
                if isinstance(item, dict):
                    gap_files.append(
                        {
                            "url": str(item.get("url") or ""),
                            "file_name": str(item.get("file_name") or ""),
                            "size": item.get("error") or item.get("note") or "",
                            "reason": "over the file guard",
                            "source": str(source.get("source") or "fad-england"),
                        }
                    )
                    oversize_urls.add(_norm_url(str(item.get("url") or "")))
                    page_url = _norm_url(str(item.get("page_url") or ""))
                    if page_url and page_url in page_status:
                        page_status[page_url].setdefault("_oversize", 0)
                        page_status[page_url]["_oversize"] = int(page_status[page_url].get("_oversize") or 0) + 1
        if source.get("source") == "nhsbsa":
            for package in source.get("packages") or []:
                for item in package.get("skipped_resources") or []:
                    reason = str(item.get("reason") or "")
                    if "over the file guard" not in reason:
                        continue
                    url = str(item.get("url") or "")
                    oversize_urls.add(_norm_url(url))
                    gap_files.append(
                        {
                            "url": url,
                            "file_name": str(item.get("name") or ""),
                            "size": reason.replace("size ", "").replace(" bytes is over the file guard", ""),
                            "reason": reason,
                            "source": "nhsbsa",
                        }
                    )
        if source.get("source") in ("fad-england", "fad-open", "nhsbsa", "fad-bigfiles"):
            queued = list(source.get("queued_bigfiles") or [])
            for package in source.get("packages") or []:
                queued.extend(package.get("queued_bigfiles") or [])
            for page in source.get("pages") or []:
                if isinstance(page, dict):
                    for item in page.get("files") or []:
                        if isinstance(item, dict) and item.get("status") == "queued_bigfiles":
                            queued.append(item)
            for item in queued:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "")
                if not url or _norm_url(url) in collected_urls:
                    continue
                if any(gap.get("url") == url for gap in gap_files):
                    continue
                gap_files.append(
                    {
                        "url": url,
                        "file_name": str(item.get("file_name") or item.get("name") or ""),
                        "size": str(item.get("size") or item.get("error") or ""),
                        "reason": "queued for the scheduled big-file workflow",
                        "source": str(item.get("origin") or source.get("source") or ""),
                    }
                )
    counts: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    entries: list[dict[str, object]] = []
    for entry in catalogue:
        name = str(entry.get("name") or "")
        source_url = str(entry.get("source_url") or "")
        status, reason, resolved_url = classify_entry(entry)
        matched_by = ""
        if not source_url and resolved_url:
            source_url = resolved_url
        previous_entry = previous_entries.get((name, _norm_url(source_url)))
        was_covered = bool(previous_entry and previous_entry.get("status") in {"covered", "collected_now", "already_held"})
        page = page_status.get(_norm_url(source_url))
        detail = details.get(_norm_url(source_url)) or {}
        if status == "active":
            if _url_matches(source_url, collected_urls, paths_by_host) or _name_matches(name, collected_names, names_by_token):
                matched_by = "source_url" if _url_matches(source_url, collected_urls, paths_by_host) else "name"
                status = "already_held" if was_covered else "collected_now"
            elif page:
                page_state = str(page.get("status") or "")
                queued_urls = [
                    _norm_url(str(item.get("url") or ""))
                    for item in (page.get("files") or [])
                    if isinstance(item, dict) and item.get("status") == "queued_bigfiles"
                ]
                queued_collected = any(url and url in collected_urls for url in queued_urls)
                if page_state == "ok" or (page_state == "queued" and queued_collected):
                    matched_by = "bigfile" if page_state == "queued" else "page"
                    status = "collected_now" if not was_covered else "already_held"
                elif page_state == "queued":
                    status = "too_big"
                    reason = "data files queued for the scheduled big-file workflow; see gap_files"
                elif page_state == "too_big" or (
                    page_state in {"no_data", "empty"} and int(page.get("_oversize") or 0) > 0
                ):
                    status = "too_big"
                    reason = "all reachable data files on this page are over the file guard; see gap_files"
                elif page_state in {"no_data", "empty"}:
                    status = "no_data_found"
                    reason = "source page visited; no downloadable data file or numeric table found"
                elif page_state == "failed":
                    status = "no_data_found"
                    reason = f"source page fetch failed: {page.get('error') or 'unknown error'}"
                else:
                    status = "open"
                    reason = "source page discovered but not parsed in this run"
            elif _url_matches(source_url, oversize_urls, None):
                status = "too_big"
                reason = "file over the file guard; see gap_files"
            else:
                status = "open"
                reason = "active England/UK public table not yet collected"
        counts[status] += 1
        if reason:
            reasons[reason] += 1
        if status in {"collected_now", "already_held"} and not detail and page:
            detail = {
                "datasets": list(page.get("datasets") or []),
                "rows": int(page.get("rows") or 0),
            }
        datasets = [str(item) for item in (detail.get("datasets") or [])]
        rows = int(detail.get("rows") or 0)
        entries.append(
            {
                "name": name,
                "source_url": source_url,
                "domain": urlparse(source_url).netloc.lower() if source_url else "",
                "discontinued": bool(entry.get("discontinued")),
                "status": status,
                "reason": reason,
                "matched_by": matched_by,
                "datasets_added": datasets if status == "collected_now" else [],
                "rows_added": rows if status == "collected_now" else 0,
                "datasets_held": datasets,
                "total_rows": rows,
            }
        )
    discontinued_total = sum(1 for item in entries if item["discontinued"])
    active_total = len(entries) - discontinued_total
    definition_count = sum(
        1 for item in entries if item["status"] == "cannot_collect" and item["reason"].startswith("NHS Data Dictionary")
    )
    non_england_count = sum(
        1 for item in entries if item["status"] == "cannot_collect" and item["reason"] == "non-England geography"
    )
    national_cannot = sum(
        1
        for item in entries
        if item["status"] == "cannot_collect"
        and not item["discontinued"]
        and not item["reason"].startswith("NHS Data Dictionary")
        and item["reason"] != "non-England geography"
    )
    covered = counts["collected_now"] + counts["already_held"]
    england_health = active_total - definition_count - non_england_count
    summary = {
        "catalogue_entries": len(entries),
        "active_entries": active_total,
        "discontinued_entries": discontinued_total,
        "england_health_entries": england_health,
        "covered_entries": covered,
        "covered_active": covered,
        "collected_now": counts["collected_now"],
        "already_held": counts["already_held"],
        "no_data_found": counts["no_data_found"],
        "too_big": counts["too_big"],
        "open": counts["open"],
        "cannot_collect": definition_count + non_england_count + national_cannot,
        "out_of_scope_reasons": dict(sorted(reasons.items())),
        "covered_by": dict(
            Counter(item["matched_by"] for item in entries if item["matched_by"])
        ),
        "gap_files": gap_files,
        "rows_added_new_datasets": sum(
            {
                _norm_url(str(item.get("source_url") or "")): int(item.get("rows_added") or 0)
                for item in entries
                if item.get("status") == "collected_now" and int(item.get("rows_added") or 0) > 0
            }.values()
        ),
    }
    return {"summary": summary, "entries": entries}


def coverage_markdown(coverage: dict[str, object]) -> str:
    summary = coverage.get("summary") or {}
    lines = [
        "",
        "## Facts and Dimensions coverage checklist",
        "",
        f"- Catalogue entries: {summary.get('catalogue_entries', 0):,}",
        f"- Active entries: {summary.get('active_entries', 0):,}",
        f"- England health-related active entries: {summary.get('england_health_entries', 0):,}",
        f"- Covered England health entries: {summary.get('covered_entries', 0):,}",
        f"  - Collected now: {summary.get('collected_now', 0):,}",
        f"  - Already held: {summary.get('already_held', 0):,}",
        f"- Still open: {summary.get('open', 0):,}",
        f"- No data found: {summary.get('no_data_found', 0):,}",
        f"- Too big: {summary.get('too_big', 0):,}",
        f"- Cannot collect: {summary.get('cannot_collect', 0):,}",
        f"- Discontinued entries: {summary.get('discontinued_entries', 0):,}",
        "",
        "Out-of-scope reasons:",
    ]
    for reason, count in (summary.get("out_of_scope_reasons") or {}).items():
        lines.append(f"- {reason}: {count:,}")
    gap_files = summary.get("gap_files") or []
    if gap_files:
        lines.append("")
        lines.append(f"Oversized files listed as gaps: {len(gap_files):,}")
        for item in gap_files[:20]:
            lines.append(f"- `{item.get('url')}` ({item.get('reason') or item.get('size')})")
        if len(gap_files) > 20:
            lines.append(f"- ... and {len(gap_files) - 20:,} more in the JSON report")
    return "\n".join(lines) + "\n"


def write_coverage(
    catalogue_path: Path,
    coverage_path: Path,
    report: dict[str, object],
) -> dict[str, object] | None:
    if not catalogue_path.exists():
        return None
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    previous = None
    if coverage_path.exists():
        try:
            previous = json.loads(coverage_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = None
    coverage = build_coverage(catalogue, report, previous)
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    coverage_path.write_text(json.dumps(coverage, indent=1), encoding="utf-8")
    # Per-entry CSV is easier to filter in a spreadsheet.
    csv_path = coverage_path.with_suffix(".csv")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "name", "source_url", "domain", "status", "reason", "matched_by",
                "datasets_added", "rows_added", "datasets_held", "total_rows",
            ]
        )
        for item in coverage.get("entries") or []:
            writer.writerow(
                [
                    item.get("name", ""),
                    item.get("source_url", ""),
                    item.get("domain", ""),
                    item.get("status", ""),
                    item.get("reason", ""),
                    item.get("matched_by", ""),
                    "; ".join(item.get("datasets_added") or []),
                    item.get("rows_added", 0),
                    "; ".join(item.get("datasets_held") or []),
                    item.get("total_rows", 0),
                ]
            )
    md_path = coverage_path.with_suffix(".md")
    md_path.write_text(coverage_markdown(coverage).lstrip("\n"), encoding="utf-8")
    return coverage
