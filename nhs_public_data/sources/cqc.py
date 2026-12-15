"""Care Quality Commission open data: care directory and ratings."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from ..core import Collector
from ..http import FetchError, FileTooLarge
from ..normalize import (
    FileResult,
    clean,
    format_number,
    iter_ods_events,
    published_text,
)
from ..periods import Period, parse_period

CQC_DATA_PAGE = "https://www.cqc.org.uk/about-us/transparency/using-cqc-data"


def _date_in_filename(name: str) -> Period | None:
    match = re.search(
        r"(\d{1,2})[ _-]+(january|february|march|april|may|june|july|august|september|october|november|december)[ _-]+(20\d{2})",
        name,
        re.I,
    )
    if match:
        return parse_period(f"{match.group(1)} {match.group(2)} {match.group(3)}")
    return parse_period(Path(name).stem)


def discover_links(html: str, page_url: str = CQC_DATA_PAGE) -> dict[str, str | None]:
    """Find the newest directory CSV and ratings ODS linked from the CQC page."""
    from .nhse import anchors

    found: dict[str, list[str]] = {"directory": [], "ratings": []}
    for href, _text in anchors(html, page_url):
        url = href.split("?")[0].split("#")[0]
        name = Path(urlparse(url).path).name.lower()
        if not name:
            continue
        if name.endswith(".csv") and "directory" in name:
            found["directory"].append(url)
        elif name.endswith(".ods") and "rating" in name:
            found["ratings"].append(url)

    def newest(links: list[str]) -> str | None:
        if not links:
            return None

        def key(url: str):
            period = _date_in_filename(Path(urlparse(url).path).name)
            return (period.sort_key() if period else (0, 0, 0), url)

        return sorted(set(sorted(links)), key=key)[-1]

    return {"directory": newest(found["directory"]), "ratings": newest(found["ratings"])}


def _dimension_json(dimensions: dict[str, str]) -> str:
    return json.dumps(dimensions, ensure_ascii=False, sort_keys=True, separators=(",", ":")) if dimensions else ""


def _row(
    *,
    area: str,
    dataset: str,
    period: Period,
    org_code: str,
    org_name: str,
    geography_level: str,
    metric: str,
    value_text: str,
    unit: str,
    dimensions: dict[str, str],
    source_url: str,
    sha256: str,
    fetched_at: str,
    value: str = "",
) -> dict[str, object]:
    return {
        "source": "cqc",
        "area": area,
        "dataset": dataset,
        "period": period.label,
        "period_start": period.start.isoformat() if period.start else "",
        "period_end": period.end.isoformat() if period.end else "",
        "period_type": period.kind,
        "org_code": org_code,
        "org_name": org_name,
        "geography_level": geography_level,
        "metric": metric,
        "dimensions": _dimension_json(dimensions),
        "value": value,
        "value_text": value_text,
        "unit": unit,
        "source_url": source_url,
        "source_file_sha256": sha256,
        "fetched_at": fetched_at,
    }


def parse_directory_csv(
    path: Path,
    *,
    source_url: str,
    sha256: str,
    fetched_at: str,
    fallback_period: Period | None,
    emit,
) -> FileResult:
    """Parse the CQC care directory CSV (one row per location)."""
    result = FileResult(path=str(path))
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        header: list[str] | None = None
        header_index: dict[str, int] = {}
        for row in reader:
            if header is None:
                cleaned = [clean(cell) for cell in row]
                if "Name" in cleaned and any("CQC Location ID" in cell for cell in cleaned):
                    header = cleaned
                    header_index = {name: index for index, name in enumerate(header)}
                    # The production date sits above the header.
                    continue
                continue
            if not any(clean(cell) for cell in row):
                continue
            result.rows_in += 1

            def cell(*names: str) -> str:
                for name in names:
                    index = header_index.get(name)
                    if index is not None and index < len(row):
                        value = clean(row[index])
                        if value:
                            return value
                return ""

            location_id = cell("CQC Location ID (for office use only)", "CQC Location ID")
            name = cell("Name")
            if not name and not location_id:
                result.gaps["no location name or id"] = result.gaps.get("no location name or id", 0) + 1
                continue
            period = fallback_period
            if period is None:
                result.gaps["no period"] = result.gaps.get("no period", 0) + 1
                continue
            dimensions = {
                key: value
                for key, value in {
                    "address": cell("Address"),
                    "postcode": cell("Postcode"),
                    "local_authority": cell("Local authority"),
                    "region": cell("Region"),
                    "provider_id": cell("CQC Provider ID (for office use only)"),
                    "provider_name": cell("Provider name"),
                    "service_types": cell("Service types"),
                    "date_of_latest_check": cell("Date of latest check"),
                    "location_url": cell("Location URL"),
                }.items()
                if value
            }
            emit(
                _row(
                    area="care-directory",
                    dataset="cqc-care-directory",
                    period=period,
                    org_code=location_id,
                    org_name=name,
                    geography_level="location",
                    metric="cqc_directory_entry",
                    value_text="listed",
                    unit="",
                    dimensions=dimensions,
                    source_url=source_url,
                    sha256=sha256,
                    fetched_at=fetched_at,
                )
            )
            result.rows_out += 1
            result.metrics.add("cqc_directory_entry")
    if header is None:
        result.error = "CQC directory header row not found"
    return result


def parse_ratings_ods(
    path: Path,
    *,
    source_url: str,
    sha256: str,
    fetched_at: str,
    fallback_period: Period | None,
    emit,
) -> FileResult:
    """Parse the CQC ratings ODS (Locations and Providers sheets) long."""
    result = FileResult(path=str(path))
    headers: dict[str, list[str]] = {}
    indexes: dict[str, dict[str, int]] = {}
    for kind, sheet, values in iter_ods_events(path):
        if kind == "start":
            headers.pop(sheet, None)
            indexes.pop(sheet, None)
            continue
        if kind != "row" or values is None:
            continue
        if sheet not in ("Locations", "Providers"):
            continue
        if sheet not in headers:
            headers[sheet] = [clean(value) for value in values]
            indexes[sheet] = {name: index for index, name in enumerate(headers[sheet])}
            continue
        row = values
        index = indexes[sheet]
        header = headers[sheet]
        result.rows_in += 1

        def cell(*names: str) -> str:
            for name in names:
                position = index.get(name)
                if position is not None and position < len(row):
                    value = clean(row[position])
                    if value:
                        return value
            return ""

        rating = published_text(cell("Latest Rating"))
        if not rating:
            result.gaps["blank or placeholder rating"] = result.gaps.get("blank or placeholder rating", 0) + 1
            continue
        domain = published_text(cell("Domain"))
        if sheet == "Locations":
            org_code = cell("Location ODS Code") or cell("Location ID")
            org_name = cell("Location Name")
            geography = "location"
            ids = {
                "location_id": cell("Location ID"),
                "ods_code": cell("Location ODS Code"),
                "provider_id": cell("Provider ID"),
                "provider_name": cell("Provider Name"),
            }
            extras = {
                "location_type": cell("Location Type"),
                "primary_inspection_category": cell("Location Primary Inspection Category"),
                "local_authority": cell("Location Local Authority"),
                "region": cell("Location Region"),
                "nhs_region": cell("Location NHS Region"),
            }
        else:
            org_code = cell("Provider ODS Code") or cell("Provider ID")
            org_name = cell("Provider Name")
            geography = "provider"
            ids = {
                "provider_id": cell("Provider ID"),
                "ods_code": cell("Provider ODS Code"),
                "location_id": cell("Location ID"),
            }
            extras = {
                "provider_type": cell("Provider Type") or cell("Organisation Type"),
                "primary_inspection_category": cell("Provider Primary Inspection Category"),
                "local_authority": cell("Local Authority") or cell("Provider Local Authority"),
                "region": cell("Region") or cell("Provider Region"),
            }
        if not org_code and not org_name:
            result.gaps["no organisation name or code"] = result.gaps.get("no organisation name or code", 0) + 1
            continue
        period = parse_period(cell("Publication Date")) or fallback_period
        if period is None:
            result.gaps["no period"] = result.gaps.get("no period", 0) + 1
            continue
        dimensions = {
            key: value
            for key, value in {
                "sheet": sheet,
                "service_population_group": cell("Service / Population Group"),
                "domain": domain,
                "publication_date": cell("Publication Date"),
                "report_type": cell("Report Type"),
                "inherited_rating": cell("Inherited Rating (Y/N)"),
                "url": cell("URL"),
                **ids,
                **extras,
            }.items()
            if value
        }
        metric = f"CQC rating: {domain}" if domain else "CQC rating"
        emit(
            _row(
                area="ratings",
                dataset="cqc-ratings",
                period=period,
                org_code=org_code,
                org_name=org_name,
                geography_level=geography,
                metric=metric,
                value_text=rating,
                unit="",
                dimensions=dimensions,
                source_url=source_url,
                sha256=sha256,
                fetched_at=fetched_at,
            )
        )
        result.rows_out += 1
        result.metrics.add(metric)
        result.notes.clear()
    return result


def collect(collector: Collector, *, page_url: str = CQC_DATA_PAGE) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "cqc",
        "status": "failed",
        "page_url": page_url,
        "rows": 0,
        "files": [],
        "notes": [],
        "error": None,
    }
    if collector.dry_run:
        try:
            html = collector.fetcher.get_text(page_url)
            links = discover_links(html, page_url)
            report["status"] = "ok"
            report["links"] = links
            report["notes"].append("dry run: links discovered, nothing downloaded")
        except FetchError as error:
            report["error"] = str(error)
        return report
    try:
        html = collector.fetcher.get_text(page_url)
    except FetchError as error:
        report["error"] = f"CQC data page could not be read: {error}"
        return report
    links = discover_links(html, page_url)
    report["links"] = links
    rows_total = 0
    statuses: list[str] = []

    for kind, dataset, parser in (
        ("directory", "cqc-care-directory", parse_directory_csv),
        ("ratings", "cqc-ratings", parse_ratings_ods),
    ):
        url = links.get(kind)
        if not url:
            report["notes"].append(f"{kind}: no link found on the CQC data page")
            statuses.append("empty")
            continue
        period = _date_in_filename(Path(urlparse(url).path).name)
        period_label = period.label if period else ""
        try:
            cached = collector.download("cqc", url)
        except FileTooLarge as error:
            report["notes"].append(f"{kind}: skipped, {error}")
            collector.record_file(
                source="cqc",
                area=kind,
                dataset=dataset,
                period_label=period_label,
                url=url,
                status="skipped_oversize",
                note=str(error),
            )
            statuses.append("skipped")
            continue
        except (FetchError, OSError) as error:
            report["notes"].append(f"{kind}: failed, {error}")
            collector.record_file(
                source="cqc",
                area=kind,
                dataset=dataset,
                period_label=period_label,
                url=url,
                status="failed",
                note=str(error),
            )
            statuses.append("failed")
            continue

        result = parser(
            cached.path,
            source_url=url,
            sha256=cached.sha256,
            fetched_at=cached.fetched_at,
            fallback_period=period,
            emit=collector.emit,
        )
        file_entry = {
            "url": url,
            "file_name": Path(urlparse(url).path).name,
            "format": Path(urlparse(url).path).suffix.lower().lstrip("."),
            "status": "ok" if not result.error else ("partial" if result.rows_out else "failed"),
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
        report["files"].append(file_entry)  # type: ignore[union-attr]
        rows_total += result.rows_out
        statuses.append(file_entry["status"])
        collector.record_file(
            source="cqc",
            area=kind,
            dataset=dataset,
            period_label=period_label,
            url=url,
            cached=cached,
            result=result,
            status=file_entry["status"] if file_entry["status"] != "ok" else None,
            note="; ".join(result.notes),
        )
        collector.log(f"cqc {kind}: {file_entry['status']} {result.rows_out:,} rows")

    report["rows"] = rows_total
    if rows_total > 0:
        report["status"] = "ok"
    elif "failed" in statuses:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    return report
