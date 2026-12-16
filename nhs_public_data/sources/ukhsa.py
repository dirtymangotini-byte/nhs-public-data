"""UKHSA and related health statistics published on GOV.UK.

The collector uses the public GOV.UK search and content APIs. It finds the
newest publication for each topic, keeps only data attachments (CSV, XLSX, XLS,
ODS or ZIP), and parses them into the shared long schema. Older editions and
older months are listed as skipped, never mixed into the latest snapshot.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from ..core import Collector
from ..http import FetchError, FileTooLarge, url_filename
from ..normalize import RowContext, process_file
from ..periods import parse_period

SEARCH_URL = "https://www.gov.uk/api/search.json"
CONTENT_URL = "https://www.gov.uk/api/content"
DATA_EXTENSIONS = (".csv", ".xlsx", ".xls", ".ods", ".zip")
MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
MONTH_RE = "|".join(MONTHS)
HCAI_ORGANISMS = ("e-coli", "klebsiella", "p-aeruginosa", "mrsa", "mssa", "cdi")

TOPICS: tuple[dict[str, object], ...] = (
    {
        "area": "healthcare-associated-infections",
        "dataset": "ukhsa-hcai-monthly",
        "query": "Gram-negative, MRSA, MSSA bacteraemia and C. difficile infections monthly data",
        "title_re": r"(mrsa|gram-negative|bacteraemia|c\.?\s*difficile)",
        "selector": "hcai",
        "max_files": 6,
    },
    {
        "area": "notifiable-diseases",
        "dataset": "ukhsa-notifiable-diseases-52-weeks",
        "query": "Notifiable diseases: last 52 weeks",
        "title_re": r"notifiable diseases.*last 52 weeks",
        "selector": "latest_year",
        "max_files": 1,
    },
    {
        "area": "vaccine-coverage-hpv",
        "dataset": "ukhsa-hpv-vaccine-coverage",
        "query": "Human papillomavirus (HPV) vaccine coverage in England",
        "title_re": r"hpv.*vaccine coverage",
        "selector": "latest_year",
        "max_files": 1,
    },
    {
        "area": "vaccine-coverage-td-ipv",
        "dataset": "ukhsa-td-ipv-vaccine-coverage",
        "query": "School leaver booster (Td/IPV): vaccine coverage estimates",
        "title_re": r"(td/ipv|school leaver booster).*coverage",
        "selector": "latest_year",
        "max_files": 1,
    },
    {
        "area": "vaccine-coverage-menacwy",
        "dataset": "ukhsa-menacwy-vaccine-coverage",
        "query": "Meningococcal ACWY immunisation programme: vaccine coverage estimates",
        "title_re": r"meningococcal acwy.*coverage",
        "selector": "latest_year",
        "max_files": 1,
    },
    {
        "area": "nhs-population-screening-kpis",
        "dataset": "ukhsa-screening-kpis",
        "query": "NHS screening programmes KPI reports",
        "title_re": r"screening programmes.*kpi",
        "selector": "latest_year",
        "max_files": 4,
    },
    {
        "area": "breastfeeding-statistics",
        "dataset": "ukhsa-breastfeeding",
        "query": "Breastfeeding at 6 to 8 weeks: data for",
        "title_re": r"breastfeeding at 6 to 8 weeks",
        "selector": "latest_year",
        "max_files": 1,
    },
    {
        "area": "child-development-outcomes",
        "dataset": "ukhsa-child-development",
        "query": "Child development outcomes: data for",
        "title_re": r"child development outcomes",
        "selector": "latest_year",
        "max_files": 2,
    },
    {
        "area": "oral-health-surveys",
        "dataset": "ukhsa-oral-health",
        "query": "oral health survey",
        "title_re": r"oral health survey",
        "selector": "latest_year",
        "max_files": 12,
    },
    {
        "area": "health-visitor-metrics",
        "dataset": "ukhsa-health-visitor",
        "query": "Health visitor service delivery metrics: data for",
        "title_re": r"health visitor service delivery metrics",
        "selector": "latest_year",
        "max_files": 1,
    },
)


def data_attachments(details: dict) -> list[dict]:
    """Return file attachments that can be parsed as data."""
    found: list[dict] = []
    for attachment in details.get("attachments") or []:
        if not isinstance(attachment, dict) or attachment.get("attachment_type") != "file":
            continue
        url = str(attachment.get("url") or "")
        filename = str(attachment.get("filename") or "")
        if not url:
            continue
        if not any(filename.lower().endswith(ext) or url.lower().split("?")[0].endswith(ext) for ext in DATA_EXTENSIONS):
            continue
        found.append(
            {
                "url": url,
                "filename": filename or Path(urlparse(url).path).name,
                "title": str(attachment.get("title") or ""),
                "bytes": attachment.get("file_size"),
            }
        )
    return found


def _years(text: str) -> list[int]:
    return [int(value) for value in re.findall(r"\b(20\d{2})\b", text)]


def select_latest_year_files(attachments: list[dict], max_files: int = 6) -> tuple[list[dict], list[dict]]:
    """Keep files from the newest year mentioned in their name or title."""
    if not attachments:
        return [], []
    scored = [(max(_years(f"{item.get('filename')} {item.get('title')}") or [0]), item) for item in attachments]
    newest = max(score for score, _ in scored)
    chosen = [item for score, item in scored if score == newest] if newest else [item for _, item in scored]
    chosen = sorted(chosen, key=lambda item: str(item.get("filename")))
    skipped = [item for item in attachments if item not in chosen]
    if len(chosen) > max_files:
        skipped.extend(chosen[max_files:])
        chosen = chosen[:max_files]
    return chosen, skipped


def _hcai_key(item: dict) -> tuple[int, int] | None:
    text = f"{item.get('filename')} {item.get('title')}".lower()
    organism = next((name for name in HCAI_ORGANISMS if name in text), None)
    if organism is None:
        return None
    match = re.search(rf"\b(20\d{{2}})[-_ ]({MONTH_RE})\b", text)
    if not match:
        return None
    return int(match.group(1)), MONTHS[match.group(2)]


def select_hcai_latest_month(attachments: list[dict]) -> tuple[list[dict], list[dict]]:
    """Keep the newest monthly table for each HCAI organism."""
    groups: dict[str, list[tuple[tuple[int, int], dict]]] = {}
    for item in attachments:
        key = _hcai_key(item)
        if key is None:
            continue
        text = f"{item.get('filename')} {item.get('title')}".lower()
        organism = next(name for name in HCAI_ORGANISMS if name in text)
        groups.setdefault(organism, []).append((key, item))
    chosen: list[dict] = []
    skipped: list[dict] = []
    for organism in HCAI_ORGANISMS:
        items = groups.get(organism) or []
        if not items:
            continue
        newest = max(key for key, _ in items)
        for key, item in items:
            if key == newest:
                chosen.append(item)
            else:
                skipped.append(item)
    if not chosen:
        return select_latest_year_files(attachments, max_files=6)
    return chosen, skipped


def _candidate_results(fetcher, query: str) -> list[dict]:
    payload = fetcher.get_json(SEARCH_URL, params={"q": query, "count": 50})
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        return []
    candidates: list[dict] = []
    for result in results:
        link = str(result.get("link") or "")
        if not (link.startswith("/government/statistics/") or link.startswith("/government/publications/")):
            continue
        if "/announcements/" in link:
            continue
        candidates.append(
            {
                "link": link,
                "title": str(result.get("title") or ""),
                "public_timestamp": str(result.get("public_timestamp") or ""),
            }
        )
    return sorted(candidates, key=lambda item: item["public_timestamp"], reverse=True)


def discover_publication(fetcher, topic: dict[str, object]) -> tuple[dict | None, list[dict], list[dict]]:
    """Find the newest matching publication that has data attachments."""
    pattern = re.compile(str(topic["title_re"]), re.I)
    checked: list[dict] = []
    # Search results are ordered by date. An older but still current topic page
    # can sit below newer, unrelated pages, so check every title match.
    for candidate in _candidate_results(fetcher, str(topic["query"])):
        if not pattern.search(candidate["title"]):
            continue
        try:
            content = fetcher.get_json(CONTENT_URL + candidate["link"])
        except FetchError:
            continue
        details = content.get("details") if isinstance(content, dict) else {}
        attachments = data_attachments(details if isinstance(details, dict) else {})
        checked.append({**candidate, "data_files": len(attachments)})
        if attachments:
            publication = {
                **candidate,
                "url": "https://www.gov.uk" + candidate["link"],
                "published_at": str(content.get("public_updated_at") or content.get("first_published_at") or ""),
                "attachments": attachments,
            }
            return publication, attachments, checked
    return None, [], checked


def collect(collector: Collector) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "ukhsa",
        "status": "failed",
        "url": SEARCH_URL,
        "topics": [],
        "files": [],
        "rows": 0,
        "notes": [],
        "error": None,
    }
    rows_total = 0
    ok_topics = 0
    failed_topics = 0
    for topic in TOPICS:
        area = str(topic["area"])
        dataset = str(topic["dataset"])
        entry: dict[str, object] = {
            "area": area,
            "dataset": dataset,
            "status": "empty",
            "publication": None,
            "files": [],
            "skipped_files": [],
            "notes": [],
            "error": None,
        }
        if collector.cap_reached("ukhsa"):
            entry["notes"].append("row cap reached before this topic")
            report["topics"].append(entry)  # type: ignore[union-attr]
            continue
        if collector.dry_run:
            try:
                publication, attachments, checked = discover_publication(collector.fetcher, topic)
                entry["status"] = "discovered" if publication else "empty"
                entry["publication"] = publication.get("url") if publication else None
                entry["data_files"] = len(attachments)
                entry["checked"] = checked
            except FetchError as error:
                entry["status"] = "failed"
                entry["error"] = str(error)
            report["topics"].append(entry)  # type: ignore[union-attr]
            continue
        try:
            publication, attachments, checked = discover_publication(collector.fetcher, topic)
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_topics += 1
            report["topics"].append(entry)  # type: ignore[union-attr]
            collector.log(f"ukhsa {area}: FAILED {error}")
            continue
        entry["checked"] = checked
        if publication is None:
            entry["notes"].append("no matching publication with a data attachment was found")
            report["topics"].append(entry)  # type: ignore[union-attr]
            collector.log(f"ukhsa {area}: empty (no data publication)")
            continue
        entry["publication"] = publication["url"]
        entry["published_at"] = publication["published_at"]
        if topic["selector"] == "hcai":
            selected, skipped = select_hcai_latest_month(attachments)
        else:
            selected, skipped = select_latest_year_files(attachments, max_files=int(topic["max_files"]))
        entry["skipped_files"] = [
            {"filename": item.get("filename"), "reason": "older edition or month; latest snapshot only"}
            for item in skipped
        ]
        if skipped:
            entry["notes"].append(f"{len(skipped)} older file(s) skipped; latest snapshot only")  # type: ignore[union-attr]
        if not selected:
            entry["notes"].append("no eligible data file in the publication")  # type: ignore[union-attr]
            report["topics"].append(entry)  # type: ignore[union-attr]
            continue
        period = (
            parse_period(publication.get("published_at"))
            or parse_period(publication.get("title"))
            or parse_period(publication.get("url"))
        )
        period_label = period.label if period else ""
        topic_rows = 0
        topic_ok = False
        topic_failed = False
        for attachment in selected:
            if collector.cap_reached("ukhsa"):
                entry["notes"].append("row cap reached during this topic")  # type: ignore[union-attr]
                break
            url = str(attachment.get("url") or "")
            if url.startswith("/"):
                url = "https://www.gov.uk" + url
            try:
                cached = collector.download("ukhsa", url)
            except FileTooLarge as error:
                entry["notes"].append(f"{attachment.get('filename')}: skipped, {error}")  # type: ignore[union-attr]
                collector.record_file(
                    source="ukhsa",
                    area=area,
                    dataset=dataset,
                    period_label=period_label,
                    url=url,
                    area_url=str(publication["url"]),
                    status="skipped_oversize",
                    note=str(error),
                )
                continue
            except (FetchError, OSError) as error:
                topic_failed = True
                entry["notes"].append(f"{attachment.get('filename')}: failed, {error}")  # type: ignore[union-attr]
                collector.record_file(
                    source="ukhsa",
                    area=area,
                    dataset=dataset,
                    period_label=period_label,
                    url=url,
                    area_url=str(publication["url"]),
                    status="failed",
                    note=str(error),
                )
                continue
            file_period = (
                parse_period(attachment.get("filename"))
                or parse_period(attachment.get("title"))
                or period
            )
            file_period_label = file_period.label if file_period else period_label
            context = RowContext(
                source="ukhsa",
                area=area,
                dataset=dataset,
                period=file_period,
                source_url=url,
                sha256=cached.sha256,
                fetched_at=cached.fetched_at,
            )
            result = process_file(cached.path, context, collector.emit)
            topic_rows += result.rows_out
            rows_total += result.rows_out
            file_status = "ok" if not result.error else ("partial" if result.rows_out else "failed")
            if result.rows_out > 0:
                topic_ok = True
            if result.error:
                topic_failed = True
            file_entry = {
                "source": "ukhsa",
                "area": area,
                "url": url,
                "file_name": url_filename(url),
                "format": Path(url_filename(url)).suffix.lower().lstrip("."),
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
            entry["files"].append(file_entry)  # type: ignore[union-attr]
            report["files"].append(file_entry)  # type: ignore[union-attr]
            collector.record_file(
                source="ukhsa",
                area=area,
                dataset=dataset,
                period_label=file_period_label,
                url=url,
                area_url=str(publication["url"]),
                cached=cached,
                result=result,
                status=file_status if file_status != "ok" else None,
                note="; ".join(result.notes),
            )
            collector.log(f"ukhsa {area}: {file_status} {result.rows_out:,} rows ({file_entry['file_name']})")
        entry["rows"] = topic_rows
        if topic_ok:
            entry["status"] = "ok"
            ok_topics += 1
        elif topic_failed:
            entry["status"] = "failed"
            failed_topics += 1
        report["topics"].append(entry)  # type: ignore[union-attr]

    report["rows"] = rows_total
    report["topics_ok"] = ok_topics
    report["topics_failed"] = failed_topics
    if ok_topics:
        report["status"] = "ok"
    elif failed_topics:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    if collector.capped_rows.get("ukhsa"):
        report["notes"].append(f"row cap reached; {collector.capped_rows['ukhsa']:,} rows were not added")  # type: ignore[union-attr]
    return report
