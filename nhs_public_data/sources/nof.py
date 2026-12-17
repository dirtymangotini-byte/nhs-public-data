"""NHS Oversight Framework (NOF) quarterly trust data and league tables.

NHS England publishes the NOF CSV metadata pages as WordPress long-read pages.
The HTML pages sit behind an AWS WAF browser challenge, so discovery uses the
public WordPress REST API (the same JSON fallback the NHS England statistics
source uses).  The CSV files themselves are plain downloads under
``/wp-content/uploads/YYYY/MM/``.

Every linked quarter is collected so trust trends are possible.  Some older
files omit the ``Quarter`` column; those rows take the quarter stated on the
page that links the file.  A newer cumulative file can repeat an earlier
quarter (for example the Q2 2026/27 file includes Q1 2026/27 rows); the newer
published vintage wins and the repeated quarter in an older file is skipped
and reported.
"""

from __future__ import annotations

import csv
import html
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from ..core import Collector
from ..http import FetchError, FileTooLarge, url_filename
from ..normalize import FileResult, clean, format_number, parse_number
from ..periods import Period, parse_period

SOURCE = "nhs-oversight-framework"
AREA = "nhs-oversight-framework"
WP_BASE = "https://www.england.nhs.uk/wp-json/wp/v2"
CURRENT_SLUG = "nhs-oversight-framework-csv-metadata-file"
ARCHIVE_SLUG = "nhs-trust-performance-league-tables-process-and-results-archive"
SEARCH_QUERY = "NHS oversight framework csv metadata file"
METHOD_MANUAL_URL = (
    "https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/"
)
LICENSE = "Open Government Licence v3.0 (OGL)"

TRUST_COLUMNS = (
    "Quarter",
    "Region",
    "Trust_type",
    "Trust_subtype",
    "Trust_code",
    "Trust_name",
    "Domain",
    "Sub-domain",
    "Metric_ID",
    "Metric_description",
    "Reporting_date",
    "Units",
    "Value",
    "Median_value",
    "Lower_quartile",
    "Upper_quartile",
    "Rank",
)
LEAGUE_COLUMNS = (
    "Quarter",
    "Region",
    "Trust_type",
    "Trust_subtype",
    "Trust_code",
    "Trust_name",
    "Average_score",
    "Likely_range_of_average_score",
    "Segment",
    "Trust_in_financial_deficit",
    "Rank",
    "Likely_range_of_rank",
)

UNIT_MAP = {
    "%": "percent",
    "percent": "percent",
    "percentage": "percent",
    "mins": "minutes",
    "min": "minutes",
    "minutes": "minutes",
    "seconds": "seconds",
    "count": "count",
    "days": "days",
    "rate": "rate",
    "index": "index",
    "score": "score",
    "segment": "segment",
    "flag": "flag",
}


def quarter_display(period: Period) -> str:
    """2026-27 Q2 -> Q2 2026/27."""
    match = re.match(r"^(\d{4})-(\d{2}) Q([1-4])$", period.label)
    if match:
        return f"Q{match.group(3)} {match.group(1)}/{match.group(2)}"
    return period.label


def quarter_from_text(text: str) -> Period | None:
    """Read a financial-year quarter from a page title or slug."""
    if not text:
        return None
    match = re.search(r"\bQ([1-4])\s*(20\d{2})\s*[/-]\s*(\d{2}|20\d{2})\b", text, re.I)
    if match:
        y1 = int(match.group(2))
        y2 = int(match.group(3))
        if y2 < 100:
            y2 += 2000
        if y2 == y1 + 1:
            parsed = parse_period(f"Q{match.group(1)} {y1}-{y2}")
            if parsed is not None and parsed.kind == "quarter":
                return parsed
    parsed = parse_period(text)
    if parsed is not None and parsed.kind == "quarter":
        return parsed
    return None


def file_kind(filename: str) -> tuple[str, str, str]:
    """Return (category, table_kind, dataset) for a NOF CSV filename."""
    lower = filename.lower()
    table_kind = "league-table" if "league" in lower else "trust-data"
    if "acute" in lower:
        category = "acute"
    elif "ambulance" in lower:
        category = "ambulance"
    elif "mental-health" in lower or "non-acute" in lower:
        category = "mental-health-and-community"
    else:
        category = "unknown"
    dataset = f"{category}-trust-{table_kind}"
    return category, table_kind, dataset


def _iter_strings(value: object) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)


def _long_read_slugs_from_payload(payload: object) -> set[str]:
    slugs: set[str] = set()
    for text in _iter_strings(payload):
        for slug in re.findall(
            r"https?://www\.england\.nhs\.uk/long-read/([a-z0-9-]+)/?", text, re.I
        ):
            lower = slug.lower()
            if (
                lower.startswith("nhs-oversight-framework-csv-metadata-file")
                or "trust-league-table" in lower
            ):
                slugs.add(lower)
    return slugs


def _csv_links_from_html(content: str) -> list[str]:
    links: list[str] = []
    for raw in re.findall(r'href=["\']([^"\']+\.csv[^"\']*)["\']', content or "", re.I):
        url = html.unescape(raw).strip().strip("&nbsp;").strip()
        if url.startswith("//"):
            url = "https:" + url
        elif url.startswith("/"):
            url = "https://www.england.nhs.uk" + url
        url = url.split("#", 1)[0].strip()
        if "england.nhs.uk" not in url or ".csv" not in url.lower():
            continue
        if url not in links:
            links.append(url)
    return links


def discover_pages(fetcher) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Find NOF metadata / league-table long-read pages and their CSV links."""
    failures: list[dict[str, object]] = []
    slugs: set[str] = {CURRENT_SLUG}

    # The archive document holds links to every historical quarter page.
    archive_url = f"{WP_BASE}/documents"
    try:
        archive = fetcher.get_json(archive_url, params={"slug": ARCHIVE_SLUG})
        slugs.update(_long_read_slugs_from_payload(archive))
    except (FetchError, OSError, ValueError) as error:
        failures.append({"stage": "archive", "url": archive_url, "error": str(error)})

    # The search endpoint catches pages not linked from the archive.
    search_url = f"{WP_BASE}/search"
    try:
        search = fetcher.get_json(
            search_url, params={"search": SEARCH_QUERY, "per_page": 100}
        )
        slugs.update(_long_read_slugs_from_payload(search))
    except (FetchError, OSError, ValueError) as error:
        failures.append({"stage": "search", "url": search_url, "error": str(error)})

    pages: list[dict[str, object]] = []
    seen_csv: set[str] = set()
    for slug in sorted(slugs):
        url = f"{WP_BASE}/long-read"
        payload: object = []
        page_error: str | None = None
        try:
            payload = fetcher.get_json(url, params={"slug": slug})
        except (FetchError, OSError, ValueError) as error:
            page_error = str(error)
        if not isinstance(payload, list) or not payload:
            # Some NOF metadata pages are ordinary WordPress pages, not
            # long-read posts. Try the pages endpoint before reporting a miss.
            pages_url = f"{WP_BASE}/pages"
            try:
                payload = fetcher.get_json(pages_url, params={"slug": slug})
            except (FetchError, OSError, ValueError) as error:
                page_error = page_error or str(error)
            if not isinstance(payload, list) or not payload:
                failures.append(
                    {
                        "stage": "page",
                        "slug": slug,
                        "url": url,
                        "error": page_error or "no long-read or page returned",
                    }
                )
                continue
        item = payload[0]
        title = html.unescape(
            str((item.get("title") or {}).get("rendered") or "")
        ).strip()
        content = str((item.get("content") or {}).get("rendered") or "")
        page_url = str(item.get("link") or f"https://www.england.nhs.uk/long-read/{slug}/")
        quarter = quarter_from_text(title) or quarter_from_text(slug)
        links = _csv_links_from_html(content)
        if not links:
            continue
        files: list[dict[str, object]] = []
        for csv_url in links:
            if csv_url in seen_csv:
                continue
            seen_csv.add(csv_url)
            filename = url_filename(csv_url)
            category, table_kind, dataset = file_kind(filename)
            file_quarter = quarter or quarter_from_text(filename)
            if file_quarter is None:
                failures.append(
                    {
                        "stage": "file",
                        "url": csv_url,
                        "error": "no quarter on the page or in the file name",
                    }
                )
                continue
            files.append(
                {
                    "url": csv_url,
                    "file_name": filename,
                    "category": category,
                    "table_kind": table_kind,
                    "dataset": dataset,
                    "quarter": file_quarter,
                    "quarter_label": quarter_display(file_quarter),
                    "page_slug": slug,
                    "page_title": title,
                    "page_url": page_url,
                }
            )
        if files:
            pages.append(
                {
                    "slug": slug,
                    "title": title,
                    "url": page_url,
                    "quarter": quarter.label if quarter else "",
                    "quarter_label": quarter_display(quarter) if quarter else "",
                    "files": files,
                }
            )
    # Newest quarter first so a newer cumulative file wins over older vintages.
    pages.sort(
        key=lambda page: (
            max((item["quarter"].sort_key() for item in page["files"]), default=()),
            str(page["slug"]),
        ),
        reverse=True,
    )
    return pages, failures


def _normalise_unit(raw: str) -> str:
    text = clean(raw)
    return UNIT_MAP.get(text.lower(), text)


def _row_quarter(row: dict[str, str], fallback: Period | None) -> Period | None:
    raw = clean(row.get("Quarter"))
    if raw:
        parsed = parse_period(raw)
        if parsed is not None:
            return parsed
    return fallback


def _base_row(
    *,
    dataset: str,
    period: Period,
    org_code: str,
    org_name: str,
    metric: str,
    dimensions: dict[str, str],
    value: float,
    unit: str,
    source_url: str,
    sha256: str,
    fetched_at: str,
) -> dict[str, object]:
    return {
        "source": SOURCE,
        "area": AREA,
        "dataset": dataset,
        "period": period.label,
        "period_start": period.start.isoformat() if period.start else "",
        "period_end": period.end.isoformat() if period.end else "",
        "period_type": period.kind,
        "org_code": org_code,
        "org_name": org_name,
        "geography_level": "trust",
        "metric": metric,
        "dimensions": json.dumps(
            dimensions, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ),
        "value": format_number(value),
        "value_text": "",
        "unit": unit,
        "source_url": source_url,
        "source_file_sha256": sha256,
        "fetched_at": fetched_at,
    }


def parse_csv_rows(
    path: Path,
    *,
    dataset: str,
    table_kind: str,
    fallback_quarter: Period | None,
    source_url: str,
    sha256: str,
    fetched_at: str,
) -> tuple[list[dict[str, object]], list[dict[str, str]], dict[str, int]]:
    """Parse one NOF CSV into tidy rows plus definition metadata."""
    rows: list[dict[str, object]] = []
    definitions: list[dict[str, str]] = []
    gaps: dict[str, int] = defaultdict(int)
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return rows, definitions, {"empty file": 1}
        for raw_row in reader:
            row = {str(key): clean(value) for key, value in raw_row.items() if key}
            if not any(row.values()):
                continue
            period = _row_quarter(row, fallback_quarter)
            if period is None:
                gaps["no period for row"] += 1
                continue
            code = row.get("Trust_code", "")
            name = row.get("Trust_name", "")
            if table_kind == "league-table":
                dimensions = {
                    "Region": row.get("Region", ""),
                    "Trust_type": row.get("Trust_type", ""),
                    "Trust_subtype": row.get("Trust_subtype", ""),
                    "Likely_range_of_average_score": row.get("Likely_range_of_average_score", ""),
                    "Trust_in_financial_deficit": row.get("Trust_in_financial_deficit", ""),
                    "Likely_range_of_rank": row.get("Likely_range_of_rank", ""),
                }
                dimensions = {key: value for key, value in dimensions.items() if value}
                fields = (
                    ("Average_score", "Average_score", "score"),
                    ("Segment", "Segment", "segment"),
                    ("Rank", "Rank", "rank"),
                )
                for column, metric_name, unit in fields:
                    number = parse_number(row.get(column))
                    if number is None:
                        gaps[f"{column} blank or placeholder"] += 1
                        continue
                    rows.append(
                        _base_row(
                            dataset=dataset,
                            period=period,
                            org_code=code,
                            org_name=name,
                            metric=metric_name,
                            dimensions=dimensions,
                            value=number,
                            unit=unit,
                            source_url=source_url,
                            sha256=sha256,
                            fetched_at=fetched_at,
                        )
                    )
                continue

            metric_id = row.get("Metric_ID", "")
            if not metric_id:
                gaps["missing Metric_ID"] += 1
                continue
            units_raw = row.get("Units", "")
            unit = _normalise_unit(units_raw)
            dimensions = {
                "Metric_ID": metric_id,
                "Metric_description": row.get("Metric_description", ""),
                "Domain": row.get("Domain", ""),
                "Sub-domain": row.get("Sub-domain", ""),
                "Reporting_date": row.get("Reporting_date", ""),
                "Units": units_raw,
                "Trust_type": row.get("Trust_type", ""),
                "Trust_subtype": row.get("Trust_subtype", ""),
                "Region": row.get("Region", ""),
            }
            dimensions = {key: value for key, value in dimensions.items() if value}
            definitions.append(
                {
                    "Metric_ID": metric_id,
                    "Domain": row.get("Domain", ""),
                    "Sub-domain": row.get("Sub-domain", ""),
                    "Description": row.get("Metric_description", ""),
                    "Units": units_raw,
                    "Reporting_date": row.get("Reporting_date", ""),
                    "Trust_type": row.get("Trust_type", ""),
                    "Quarter": period.label,
                    "Source_url": source_url,
                }
            )
            fields = (
                ("Value", metric_id, unit),
                ("Median_value", f"{metric_id} Median_value", unit),
                ("Lower_quartile", f"{metric_id} Lower_quartile", unit),
                ("Upper_quartile", f"{metric_id} Upper_quartile", unit),
                ("Rank", f"{metric_id} Rank", "rank"),
            )
            for column, metric_name, row_unit in fields:
                number = parse_number(row.get(column))
                if number is None:
                    gaps[f"{column} blank or placeholder"] += 1
                    continue
                rows.append(
                    _base_row(
                        dataset=dataset,
                        period=period,
                        org_code=code,
                        org_name=name,
                        metric=metric_name,
                        dimensions=dimensions,
                        value=number,
                        unit=row_unit,
                        source_url=source_url,
                        sha256=sha256,
                        fetched_at=fetched_at,
                    )
                )
    return rows, definitions, dict(gaps)


def _merge_definition(
    definitions: dict[str, dict[str, object]], item: dict[str, str]
) -> None:
    metric_id = item["Metric_ID"]
    entry = definitions.get(metric_id)
    if entry is None:
        entry = {
            "Metric_ID": metric_id,
            "Domain": item.get("Domain", ""),
            "Sub-domain": item.get("Sub-domain", ""),
            "Description": item.get("Description", ""),
            "Units": item.get("Units", ""),
            "Reporting_dates": [],
            "Trust_types": [],
            "Quarters": [],
            "Source_urls": [],
        }
        definitions[metric_id] = entry
    for field, key in (
        ("Reporting_date", "Reporting_dates"),
        ("Trust_type", "Trust_types"),
        ("Quarter", "Quarters"),
        ("Source_url", "Source_urls"),
    ):
        value = item.get(field, "")
        if value and value not in entry[key]:  # type: ignore[index]
            entry[key].append(value)  # type: ignore[index]


def collect(collector: Collector) -> dict[str, object]:
    report: dict[str, object] = {
        "source": SOURCE,
        "status": "failed",
        "url": f"{WP_BASE}/long-read",
        "method": "WordPress REST JSON (www.england.nhs.uk/wp-json/wp/v2)",
        "update_rhythm": "quarterly",
        "license": LICENSE,
        "method_manual_url": METHOD_MANUAL_URL,
        "rows": 0,
        "files": [],
        "quarters": [],
        "metadata_pages": [],
        "failed_pages": [],
        "failed_files": [],
        "metric_definitions": [],
        "reference_path": "",
        "notes": [],
        "error": None,
    }
    try:
        pages, failures = discover_pages(collector.fetcher)
    except Exception as error:  # noqa: BLE001 - report discovery failure cleanly
        report["error"] = f"{type(error).__name__}: {error}"
        report["failed_pages"] = [{"stage": "discovery", "error": report["error"]}]
        return report
    report["failed_pages"] = failures
    report["metadata_pages"] = [
        {
            "slug": page["slug"],
            "title": page["title"],
            "url": page["url"],
            "quarter": page["quarter"],
            "quarter_label": page["quarter_label"],
            "files": len(page["files"]),
        }
        for page in pages
    ]
    all_files: list[dict[str, object]] = []
    for page in pages:
        for item in page["files"]:
            all_files.append(item)
    all_files.sort(
        key=lambda item: (
            item["quarter"].sort_key(),
            str(item["file_name"]),
        ),
        reverse=True,
    )
    if not all_files:
        report["status"] = "empty"
        report["notes"].append("no NOF CSV links were found on the metadata pages")
        return report

    if collector.dry_run:
        report["files"] = [
            {
                "source": SOURCE,
                "url": item["url"],
                "file_name": item["file_name"],
                "quarter": item["quarter_label"],
                "dataset": item["dataset"],
                "status": "discovered",
                "rows": 0,
                "rows_in": 0,
                "note": "",
                "error": None,
            }
            for item in all_files
        ]
        report["status"] = "ok"
        report["quarters"] = _quarter_summary(pages, report["files"])
        return report

    covered: set[tuple[str, str, str]] = set()
    definitions: dict[str, dict[str, object]] = {}
    rows_total = 0
    ok_files = 0
    failed_files = 0
    for item in all_files:
        url = str(item["url"])
        filename = str(item["file_name"])
        category = str(item["category"])
        table_kind = str(item["table_kind"])
        dataset = str(item["dataset"])
        fallback_quarter: Period = item["quarter"]
        file_entry: dict[str, object] = {
            "source": SOURCE,
            "url": url,
            "file_name": filename,
            "quarter": item["quarter_label"],
            "dataset": dataset,
            "status": "ok",
            "sha256": "",
            "bytes": 0,
            "from_cache": False,
            "rows": 0,
            "rows_in": 0,
            "gaps": {},
            "metrics": 0,
            "note": "",
            "error": None,
        }
        try:
            cached = collector.download(SOURCE, url)
        except FileTooLarge as error:
            file_entry["status"] = "skipped_oversize"
            file_entry["error"] = str(error)
            file_entry["note"] = f"over the {collector.options.max_file_mb:g} MB file guard"
            report["files"].append(file_entry)  # type: ignore[union-attr]
            report["failed_files"].append(file_entry)  # type: ignore[union-attr]
            failed_files += 1
            continue
        except (FetchError, OSError) as error:
            file_entry["status"] = "failed"
            file_entry["error"] = str(error)
            report["files"].append(file_entry)  # type: ignore[union-attr]
            report["failed_files"].append(file_entry)  # type: ignore[union-attr]
            failed_files += 1
            collector.log(f"nof {filename}: FAILED {error}")
            continue
        file_entry.update(
            {
                "sha256": cached.sha256,
                "bytes": cached.bytes,
                "from_cache": cached.from_cache,
                "fetched_at": cached.fetched_at,
            }
        )
        try:
            rows, file_definitions, gaps = parse_csv_rows(
                cached.path,
                dataset=dataset,
                table_kind=table_kind,
                fallback_quarter=fallback_quarter,
                source_url=url,
                sha256=cached.sha256,
                fetched_at=cached.fetched_at,
            )
        except Exception as error:  # noqa: BLE001 - one bad CSV must not stop the rest
            file_entry["status"] = "failed"
            file_entry["error"] = f"{type(error).__name__}: {error}"
            report["files"].append(file_entry)  # type: ignore[union-attr]
            report["failed_files"].append(file_entry)  # type: ignore[union-attr]
            failed_files += 1
            collector.log(f"nof {filename}: FAILED {error}")
            continue
        for definition in file_definitions:
            _merge_definition(definitions, definition)

        quarters_in_file: dict[str, Period] = {}
        for row in rows:
            period = parse_period(str(row["period"]))
            if period is not None:
                quarters_in_file[period.label] = period
        new_quarters = {
            label
            for label in quarters_in_file
            if (category, table_kind, label) not in covered
        }
        if not new_quarters:
            file_entry["status"] = "skipped_duplicate"
            file_entry["rows_in"] = len(rows)
            file_entry["note"] = (
                "quarter already covered by a newer published CSV vintage; "
                "file downloaded and kept in raw, rows not duplicated"
            )
            report["files"].append(file_entry)  # type: ignore[union-attr]
            continue

        per_quarter: dict[str, FileResult] = {}
        for label in sorted(new_quarters):
            result = FileResult(path=str(cached.path), tables=1)
            result.rows_in = sum(
                1 for row in rows if str(row["period"]) == label
            )
            per_quarter[label] = result
        emitted = 0
        for row in rows:
            label = str(row["period"])
            if label not in new_quarters:
                continue
            result = per_quarter[label]
            if collector.emit(row) is False:
                result.gaps["row cap reached"] = result.gaps.get("row cap reached", 0) + 1
                continue
            result.rows_out += 1
            metric_name = str(row["metric"])
            if metric_name not in result.metrics and len(result.metrics) < 5000:
                result.metrics.add(metric_name)
            emitted += 1
        for index, (label, result) in enumerate(per_quarter.items()):
            period = quarters_in_file[label]
            if index == 0:
                for reason, count in gaps.items():
                    result.gaps[reason] = result.gaps.get(reason, 0) + count
            collector.record_file(
                source=SOURCE,
                area=AREA,
                dataset=dataset,
                period_label=label,
                url=url,
                area_url=str(item["page_url"]),
                cached=cached,
                result=result,
                status="ok" if result.rows_out else "empty",
                note="",
            )
            covered.add((category, table_kind, label))
        rows_total += emitted
        ok_files += 1
        file_entry.update(
            {
                "rows": emitted,
                "rows_in": sum(result.rows_in for result in per_quarter.values()),
                "gaps": gaps,
                "metrics": len({str(row["metric"]) for row in rows if str(row["period"]) in new_quarters}),
                "note": (
                    f"emitted {', '.join(sorted(new_quarters))}"
                    if len(new_quarters) > 1
                    else ""
                ),
            }
        )
        report["files"].append(file_entry)  # type: ignore[union-attr]
        collector.log(
            f"nof {filename}: ok {emitted:,} rows ({', '.join(sorted(new_quarters))})"
        )

    report["rows"] = rows_total
    report["status"] = "ok" if ok_files else ("failed" if failed_files else "empty")
    report["metric_definitions"] = [
        definitions[key] for key in sorted(definitions)
    ]
    report["quarters"] = _quarter_summary(pages, report["files"])
    if failed_files:
        report["notes"].append(f"{failed_files} NOF file(s) failed to download or parse")
    skipped = sum(
        1 for item in report["files"] if item.get("status") == "skipped_duplicate"  # type: ignore[union-attr]
    )
    if skipped:
        report["notes"].append(
            f"{skipped} older file(s) repeated a quarter already covered by a newer CSV vintage"
        )
    if not collector.dry_run:
        reference_dir = Path(collector.options.out_dir) / "reference"
        reference_dir.mkdir(parents=True, exist_ok=True)
        reference_path = reference_dir / "nof_metrics.json"
        reference_payload = {
            "source": SOURCE,
            "method_manual_url": METHOD_MANUAL_URL,
            "license": LICENSE,
            "metadata_pages": report["metadata_pages"],
            "quarters": report["quarters"],
            "metric_count": len(report["metric_definitions"]),
            "metrics": report["metric_definitions"],
        }
        reference_path.write_text(
            json.dumps(reference_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        report["reference_path"] = "reference/nof_metrics.json"
    return report


def _quarter_summary(
    pages: list[dict[str, object]], files: list[dict[str, object]]
) -> list[dict[str, object]]:
    by_quarter: dict[str, dict[str, object]] = {}
    for page in pages:
        quarter_label = str(page.get("quarter_label") or "")
        if not quarter_label:
            continue
        entry = by_quarter.setdefault(
            quarter_label,
            {
                "quarter": quarter_label,
                "period": page.get("quarter") or "",
                "pages": [],
                "files": [],
            },
        )
        entry["pages"].append(  # type: ignore[union-attr]
            {"slug": page.get("slug"), "title": page.get("title"), "url": page.get("url")}
        )
    for item in files:
        quarter_label = str(item.get("quarter") or "")
        if not quarter_label:
            continue
        entry = by_quarter.setdefault(
            quarter_label,
            {"quarter": quarter_label, "period": "", "pages": [], "files": []},
        )
        entry["files"].append(  # type: ignore[union-attr]
            {
                "file_name": item.get("file_name"),
                "url": item.get("url"),
                "dataset": item.get("dataset"),
                "status": item.get("status"),
                "rows": item.get("rows", 0),
            }
        )
    return sorted(
        by_quarter.values(),
        key=lambda entry: str(entry.get("period") or entry.get("quarter")),
        reverse=True,
    )
