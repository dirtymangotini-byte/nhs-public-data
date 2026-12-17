"""Facts and Dimensions catalogue coverage checklist.

The catalogue is a vendor list of public health and care tables.  This module
matches each catalogue entry to the datasets already collected by the pipeline
and records why an entry is out of scope or not yet collected.  It never
downloads from the vendor: source URLs point at the original public publisher.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

CATALOGUE_PATH = Path("data/reference/facts_and_dimensions_catalogue.json")
COVERAGE_PATH = Path("data/reference/facts_and_dimensions_coverage.json")

NON_ENGLAND_DOMAINS = {
    "isd.digital.nhs.uk",
    "publichealthscotland.scot",
    "stats.gov.wales",
    "dhcw.nhs.wales",
    "www.health-ni.gov.uk",
    "www.nisra.gov.uk",
    "www.ine.pt",
    "transparencia.sns.gov.pt",
    "www.nrscotland.gov.uk",
    "www.datadictionary.wales.nhs.uk",
    "www.gov.wales",
    "www.scotland.gov.uk",
    "www.health-ni.gov.uk",
}
DATA_DICTIONARY_DOMAINS = {
    "www.datadictionary.nhs.uk",
    "www.datadictionary.wales.nhs.uk",
    "datadictionary.nhs.uk",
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


def _walk_report(value: object, urls: set[str], names: set[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str):
                if key in {
                    "url", "page_url", "area_url", "api_url", "source_url",
                    "link", "href", "file_url",
                }:
                    urls.add(_norm_url(item))
                if key in {
                    "dataset", "file_name", "slug", "name", "title",
                    "work_area", "series", "package", "source", "area",
                }:
                    names.add(_norm_name(item))
            else:
                _walk_report(item, urls, names)
    elif isinstance(value, list):
        for item in value:
            _walk_report(item, urls, names)


def collected_index(report: dict[str, object]) -> tuple[set[str], set[str]]:
    urls: set[str] = set()
    names: set[str] = set()
    _walk_report(report.get("sources") or [], urls, names)
    _walk_report(report.get("files") or [], urls, names)
    urls.discard("")
    names.discard("")
    return urls, names


def _url_matches(source_url: str, collected_urls: set[str]) -> bool:
    target = _norm_url(source_url)
    if not target:
        return False
    if target in collected_urls:
        return True
    target_host = urlparse(target).netloc
    target_path = urlparse(target).path.rstrip("/")
    for url in collected_urls:
        if urlparse(url).netloc != target_host:
            continue
        path = urlparse(url).path.rstrip("/")
        if target_path and path and (path.startswith(target_path + "/") or target_path.startswith(path + "/")):
            return True
    return False


def _name_matches(name: str, collected_names: set[str]) -> bool:
    target = _norm_name(name)
    if not target:
        return False
    if target in collected_names:
        return True
    target_tokens = _tokens(name)
    if len(target_tokens) < 2:
        return False
    for candidate in collected_names:
        if target_tokens <= _tokens(candidate):
            return True
    return False


def classify_entry(entry: dict[str, object]) -> tuple[str, str]:
    """Return (status, reason) for a catalogue entry before matching."""
    if entry.get("discontinued"):
        return "cannot_collect", "discontinued table"
    url = str(entry.get("source_url") or "")
    host = urlparse(url).netloc.lower()
    if host in DATA_DICTIONARY_DOMAINS or "datadictionary" in host:
        return "cannot_collect", "NHS Data Dictionary entry (definition, not data)"
    if host in NON_ENGLAND_DOMAINS:
        return "cannot_collect", "non-England geography"
    if not url:
        return "cannot_collect", "no source URL in catalogue"
    return "active", ""


def build_coverage(
    catalogue: Iterable[dict[str, object]],
    report: dict[str, object],
) -> dict[str, object]:
    collected_urls, collected_names = collected_index(report)
    entries: list[dict[str, object]] = []
    counts: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    for raw in catalogue:
        entry = dict(raw)
        name = str(entry.get("name") or "")
        source_url = str(entry.get("source_url") or "")
        status, reason = classify_entry(entry)
        matched_by = ""
        if status == "active":
            if _url_matches(source_url, collected_urls):
                status = "covered"
                matched_by = "source_url"
            elif _name_matches(name, collected_names):
                status = "covered"
                matched_by = "name"
            else:
                status = "not_covered"
                reason = "active England/UK public table not yet collected"
        counts[status] += 1
        if reason:
            reasons[reason] += 1
        entries.append(
            {
                "name": name,
                "source_url": source_url,
                "discontinued": bool(entry.get("discontinued")),
                "status": status,
                "reason": reason,
                "matched_by": matched_by,
            }
        )
    discontinued_total = sum(1 for item in entries if item["discontinued"])
    active_total = len(entries) - discontinued_total
    active_cannot_collect = sum(
        1 for item in entries if item["status"] == "cannot_collect" and not item["discontinued"]
    )
    summary = {
        "catalogue_entries": len(entries),
        "active_entries": active_total,
        "discontinued_entries": discontinued_total,
        "covered_active": counts["covered"],
        "not_covered_active": counts["not_covered"],
        "cannot_collect": active_cannot_collect,
        "out_of_scope_reasons": dict(sorted(reasons.items())),
        "covered_by": dict(
            Counter(item["matched_by"] for item in entries if item["matched_by"])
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
        f"- Covered active tables: {summary.get('covered_active', 0):,}",
        f"- Active tables not yet covered: {summary.get('not_covered_active', 0):,}",
        f"- Cannot collect: {summary.get('cannot_collect', 0):,}",
        f"- Discontinued entries: {summary.get('discontinued_entries', 0):,}",
        "",
        "Out-of-scope reasons:",
    ]
    for reason, count in (summary.get("out_of_scope_reasons") or {}).items():
        lines.append(f"- {reason}: {count:,}")
    return "\n".join(lines) + "\n"


def write_coverage(
    catalogue_path: Path,
    coverage_path: Path,
    report: dict[str, object],
) -> dict[str, object] | None:
    if not catalogue_path.exists():
        return None
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    coverage = build_coverage(catalogue, report)
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    coverage_path.write_text(json.dumps(coverage, indent=1), encoding="utf-8")
    return coverage
