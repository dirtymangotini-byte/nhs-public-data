"""Office for National Statistics health-related datasets (beta API + CSV).

Each health release is found through the ONS beta API, the latest version CSV
is downloaded, and only the newest published period in that file is kept, so
the snapshot stays the current picture rather than every historic row.
"""

from __future__ import annotations

import csv
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

from ..core import Collector
from ..http import FetchError, url_filename
from ..normalize import FileResult, RowContext, clean, compact, parse_number, process_file, process_table
from ..periods import Period, latest_period, parse_period

API_BASE = "https://api.beta.ons.gov.uk/v1"
HEALTH_RE = re.compile(
    r"health|death|mortality|wellbeing|well-being|mental|cancer|disab|"
    r"\bcare\b|hospital|sickness|life expectancy|drug|alcohol|smoking|"
    r"obes|vaccin|infect|disease|suicide|dementia|unpaid care|"
    r"population estimate|population estimates|ageing population",
    re.I,
)
# Census topic summaries (TS/RM/ST ids) are population census tables, not
# health releases. They are left out of the health snapshot on purpose.
EXCLUDED_ID_RE = re.compile(r"^(TS|RM|ST)\d", re.I)
MAX_PAGES = 10
VALUE_CODE_RE = re.compile(r"^v\d+_\d+$", re.I)
WEEK_VALUE_RE = re.compile(r"week[-\s]?(\d{1,2})", re.I)
YEAR_RE = re.compile(r"\b(20\d{2})\b")

# A small set of ONS releases that are not exposed as a beta-API dataset, or
# whose CSV/API shape is simpler than the API download. Each keeps its own
# source URL and licence in the manifest.
CURATED_CSV: tuple[dict[str, object], ...] = (
    {
        "dataset": "healthy-life-expectancy-male",
        "title": "Healthy life expectancy at birth, male",
        "url": "https://ons.gov.uk/explore-local-statistics/api/v1/data/healthy-life-expectancy-male.csv?time=all",
        "aliases": {
            "areacd": "Area Code",
            "areanm": "Area Name",
            "period": "Period",
            "value": "Value",
            "lci_95": "Lower CI 95",
            "uci_95": "Upper CI 95",
        },
    },
    {
        "dataset": "healthy-life-expectancy-female",
        "title": "Healthy life expectancy at birth, female",
        "url": "https://ons.gov.uk/explore-local-statistics/api/v1/data/healthy-life-expectancy-female.csv?time=all",
        "aliases": {
            "areacd": "Area Code",
            "areanm": "Area Name",
            "period": "Period",
            "value": "Value",
            "lci_95": "Lower CI 95",
            "uci_95": "Upper CI 95",
        },
    },
    {
        "dataset": "population-estimates-timeseries",
        "title": "Population estimates time series",
        "url": "https://ons.gov.uk/file?uri=/peoplepopulationandcommunity/populationandmigration/populationestimates/datasets/populationestimatestimeseriesdataset/current/pop.csv",
        "aliases": {"Title": "Period"},
    },
)

CURATED_FILES: tuple[dict[str, object], ...] = (
    {
        "dataset": "avoidable-mortality",
        "title": "Avoidable mortality in the UK: 2025",
        "url": "https://ons.gov.uk/file?uri=/peoplepopulationandcommunity/healthandsocialcare/causesofdeath/datasets/avoidablemortalityintheuk/2025/avoidablemortality2025.xlsx",
        "period": "2025",
    },
)


def is_health_dataset(dataset_id: str, title: str) -> bool:
    if EXCLUDED_ID_RE.match(dataset_id or ""):
        return False
    return bool(title and HEALTH_RE.search(title))


def discover_datasets(fetcher, *, api_base: str = API_BASE) -> list[dict]:
    seen: dict[str, dict] = {}
    for page in range(MAX_PAGES):
        payload = fetcher.get_json(
            f"{api_base}/datasets", params={"limit": 100, "offset": page * 100}
        )
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list) or not items:
            break
        for item in items:
            dataset_id = str(item.get("id") or "")
            if dataset_id and dataset_id not in seen:
                seen[dataset_id] = item
        if len(items) < 100:
            break
    return sorted(
        (
            item
            for item in seen.values()
            if is_health_dataset(str(item.get("id") or ""), str(item.get("title") or ""))
        ),
        key=lambda item: str(item.get("id") or ""),
    )


def _clean_label(raw: str) -> str:
    key = compact(raw)
    if raw.lower() == "uk-only" or "geography" in key and key not in ("geography",):
        return "Geography code"
    if key in ("yyyyqq", "yyyymm", "yyyyww"):
        return "Period"
    if key == "calendaryears":
        return "Calendar year"
    if key == "calendar-years":
        return "Calendar year"
    if key == "weeknumber":
        return "Week number"
    if VALUE_CODE_RE.match(raw):
        return "Value"
    text = raw.replace("-", " ").replace("_", " ").strip()
    if text:
        text = text[0].upper() + text[1:]
    return text


def csvw_aliases(metadata: dict) -> dict[str, str]:
    """Map ONS CSV column codes to the human titles in the CSVW metadata."""
    aliases: dict[str, str] = {}
    columns = (metadata.get("tableSchema") or {}).get("columns") or []
    for column in columns:
        if not isinstance(column, dict):
            continue
        name = column.get("name")
        titles = column.get("titles")
        if isinstance(titles, list):
            titles = titles[0] if titles else None
        raw = titles or name
        human = name or titles
        if not (isinstance(raw, str) and isinstance(human, str) and raw and human):
            continue
        key = raw.strip()
        if raw != human:
            aliases[key] = human.strip()
        else:
            aliases[key] = _clean_label(key)
    return aliases


def _canonical_header(header: list[str], aliases: dict[str, str]) -> list[str]:
    compact_aliases = {compact(key): value for key, value in aliases.items()}
    return [compact_aliases.get(compact(label), label) for label in header]


def _time_columns(header: list[str]) -> tuple[list[int], list[int]]:
    """Return (time/period columns, week-number columns) in a canonical header."""
    time_cols: list[int] = []
    week_cols: list[int] = []
    for index, label in enumerate(header):
        key = compact(label)
        if not key:
            continue
        if key in ("week", "weeknumber") or "week" == key:
            week_cols.append(index)
        elif key in ("time", "period", "year", "calendaryear", "calendaryears", "yyyymm", "yyyyqq", "yyyyww", "month", "quarter"):
            time_cols.append(index)
        elif "period" in key or key.endswith("date"):
            time_cols.append(index)
    return time_cols, week_cols


def _row_period(row: list[str], time_cols: list[int], week_cols: list[int]) -> Period | None:
    week_number: int | None = None
    year: int | None = None
    for index in week_cols:
        if index < len(row):
            match = WEEK_VALUE_RE.search(clean(row[index]))
            if match:
                week_number = int(match.group(1))
                break
    if week_number is not None:
        for index in time_cols:
            if index < len(row):
                match = YEAR_RE.search(clean(row[index]))
                if match:
                    year = int(match.group(1))
                    break
        if year is not None:
            try:
                start = date.fromisocalendar(year, week_number, 1)
                end = start + timedelta(days=6)
                return Period("week", f"{year}-W{week_number:02d}", start, end)
            except ValueError:
                pass
    for index in time_cols:
        if index >= len(row):
            continue
        value = clean(row[index])
        if not value:
            continue
        period = parse_period(value)
        if period is not None:
            return period
    return None


def _open_ons_csv(path: Path):
    handle = path.open("r", encoding="utf-8-sig", errors="replace", newline="")
    reader = csv.reader(handle)
    header: list[str] | None = None
    for _ in range(30):
        try:
            row = next(reader)
        except StopIteration:
            break
        if sum(1 for cell in row if str(cell).strip()) >= 2:
            header = [str(cell).strip() for cell in row]
            break
    return handle, reader, header


def _has_numeric_value(row: list[str], skip_indexes: set[int]) -> bool:
    """True when a row carries at least one published number.

    ONS weekly-deaths files include placeholder rows for future weeks with a
    blank value and a data marking of ``x``. Those rows must not win latest
    period selection over the newest week that actually has figures. Time and
    week columns are skipped so a year or week number does not count as a value.
    """
    return any(
        parse_number(cell) is not None
        for index, cell in enumerate(row)
        if index not in skip_indexes
    )


def find_latest_period(
    path: Path, aliases: dict[str, str] | None = None
) -> tuple[Period | None, int]:
    """Find the newest period and its column layout in an ONS CSV."""
    handle, reader, raw_header = _open_ons_csv(path)
    try:
        if not raw_header:
            return None, 0
        canonical = _canonical_header(raw_header, aliases or {})
        time_cols, week_cols = _time_columns(canonical)
        if not time_cols and not week_cols:
            return None, 0
        periods: list[Period] = []
        skip_indexes = set(time_cols) | set(week_cols)
        for row in reader:
            period = _row_period(row, time_cols, week_cols)
            if period is not None and _has_numeric_value(row, skip_indexes):
                periods.append(period)
        return latest_period(periods), len(time_cols) + len(week_cols)
    finally:
        handle.close()


def filtered_rows(
    path: Path,
    aliases: dict[str, str] | None,
    latest: Period | None,
) -> Iterator[list[str]]:
    """Yield the header and rows whose period is the newest period."""
    handle, reader, raw_header = _open_ons_csv(path)
    try:
        if not raw_header:
            return
        yield raw_header
        if latest is None:
            for row in reader:
                yield row
            return
        canonical = _canonical_header(raw_header, aliases or {})
        time_cols, week_cols = _time_columns(canonical)
        for row in reader:
            period = _row_period(row, time_cols, week_cols)
            if period is not None and period.key == latest.key:
                yield row
    finally:
        handle.close()


def process_ons_csv(
    path: Path,
    context: RowContext,
    *,
    aliases: dict[str, str] | None = None,
    emit,
) -> tuple[FileResult, Period | None]:
    latest, _ = find_latest_period(path, aliases)
    if latest is not None:
        context.period = latest
    rows = filtered_rows(path, aliases, latest)
    table = process_table(
        "csv",
        rows,
        context,
        emit,
        use_context_period=True,
    )
    result = FileResult(path=str(path))
    result.merge(table)
    if latest is not None:
        result.notes.append(f"kept newest published period only ({latest.label})")
    return result, latest


def collect(collector: Collector, *, api_base: str = API_BASE) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "ons",
        "status": "failed",
        "url": f"{api_base}/datasets",
        "datasets": [],
        "rows": 0,
        "notes": [],
        "error": None,
    }
    if collector.dry_run:
        try:
            matches = discover_datasets(collector.fetcher, api_base=api_base)
            report["status"] = "ok"
            report["datasets_found"] = len(matches)
            report["dataset_ids"] = [item.get("id") for item in matches]
        except FetchError as error:
            report["error"] = str(error)
        return report
    try:
        matches = discover_datasets(collector.fetcher, api_base=api_base)
    except FetchError as error:
        report["error"] = f"ONS dataset index could not be read: {error}"
        return report
    report["datasets_found"] = len(matches) + len(CURATED_CSV) + len(CURATED_FILES)
    max_bytes = int(collector.options.max_file_mb * 1024 * 1024) if collector.options.max_file_mb > 0 else None
    rows_total = 0
    ok_count = 0
    failed_count = 0
    for item in matches:
        dataset_id = str(item.get("id"))
        entry: dict[str, object] = {
            "dataset": dataset_id,
            "title": str(item.get("title") or ""),
            "status": "ok",
            "api_url": f"{api_base}/datasets/{dataset_id}",
            "files": [],
            "notes": [],
            "error": None,
        }
        try:
            detail = collector.fetcher.get_json(f"{api_base}/datasets/{dataset_id}")
            latest_version_href = (
                ((detail.get("links") or {}).get("latest_version") or {}).get("href")
                if isinstance(detail, dict)
                else None
            )
            if not latest_version_href:
                entry["status"] = "empty"
                entry["notes"].append("no latest version link in the ONS API")  # type: ignore[union-attr]
                report["datasets"].append(entry)  # type: ignore[union-attr]
                continue
            version = collector.fetcher.get_json(str(latest_version_href))
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_count += 1
            report["datasets"].append(entry)  # type: ignore[union-attr]
            collector.log(f"ons {dataset_id}: FAILED {error}")
            continue
        downloads = version.get("downloads") if isinstance(version, dict) else {}
        if not isinstance(downloads, dict):
            downloads = {}
        csv_info = downloads.get("csv")
        if not isinstance(csv_info, dict) or not csv_info.get("href"):
            entry["status"] = "empty"
            entry["notes"].append("no CSV download in this ONS release")  # type: ignore[union-attr]
            report["datasets"].append(entry)  # type: ignore[union-attr]
            continue
        url = str(csv_info["href"])
        size: int | None = None
        try:
            size = int(csv_info.get("size")) if csv_info.get("size") not in (None, "") else None
        except (TypeError, ValueError):
            size = None
        if max_bytes and size is not None and size > max_bytes:
            entry["status"] = "skipped"
            entry["notes"].append(f"CSV is {size} bytes, over the file guard")  # type: ignore[union-attr]
            collector.record_file(
                source="ons",
                area="ons",
                dataset=dataset_id,
                period_label="",
                url=url,
                area_url=str(entry["api_url"]),
                status="skipped_oversize",
                note=f"CSV is {size} bytes, over the file guard",
            )
            report["datasets"].append(entry)  # type: ignore[union-attr]
            continue
        aliases: dict[str, str] = {}
        csvw_info = downloads.get("csvw")
        if isinstance(csvw_info, dict) and csvw_info.get("href"):
            try:
                metadata = collector.fetcher.get_json(str(csvw_info["href"]))
                aliases = csvw_aliases(metadata if isinstance(metadata, dict) else {})
            except FetchError:
                aliases = {}
        release_period = parse_period(version.get("release_date")) or parse_period(
            version.get("last_updated")
        )
        try:
            cached = collector.download("ons", url)
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_count += 1
            report["datasets"].append(entry)  # type: ignore[union-attr]
            collector.log(f"ons {dataset_id}: FAILED {error}")
            continue
        context = RowContext(
            source="ons",
            area="ons",
            dataset=dataset_id,
            period=release_period,
            source_url=url,
            sha256=cached.sha256,
            fetched_at=cached.fetched_at,
            column_aliases=aliases,
        )
        result, latest = process_ons_csv(cached.path, context, aliases=aliases, emit=collector.emit)
        rows_total += result.rows_out
        period_label = latest.label if latest else (release_period.label if release_period else "")
        file_entry = {
            "url": url,
            "file_name": url_filename(url),
            "format": "csv",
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
        entry["files"].append(file_entry)  # type: ignore[union-attr]
        if result.rows_out > 0:
            entry["status"] = "ok"
            ok_count += 1
        elif result.error:
            entry["status"] = "failed"
            failed_count += 1
        else:
            entry["status"] = "empty"
        collector.record_file(
            source="ons",
            area="ons",
            dataset=dataset_id,
            period_label=period_label,
            url=url,
            area_url=str(entry["api_url"]),
            cached=cached,
            result=result,
            status=file_entry["status"] if file_entry["status"] != "ok" else None,
            note="; ".join(result.notes),
        )
        collector.log(f"ons {dataset_id}: {entry['status']} {result.rows_out:,} rows ({period_label})")
        report["datasets"].append(entry)  # type: ignore[union-attr]

    # Curated ONS releases that are not in the beta-API dataset index.
    for spec in CURATED_CSV:
        dataset_id = str(spec["dataset"])
        url = str(spec["url"])
        entry = {
            "dataset": dataset_id,
            "title": str(spec["title"]),
            "status": "ok",
            "api_url": url,
            "files": [],
            "notes": ["curated ONS CSV/API release"],
            "error": None,
        }
        try:
            cached = collector.download("ons", url)
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_count += 1
            report["datasets"].append(entry)  # type: ignore[union-attr]
            collector.log(f"ons {dataset_id}: FAILED {error}")
            continue
        aliases = dict(spec.get("aliases") or {})
        context = RowContext(
            source="ons",
            area="ons",
            dataset=dataset_id,
            period=None,
            source_url=url,
            sha256=cached.sha256,
            fetched_at=cached.fetched_at,
            column_aliases=aliases,
        )
        result, latest = process_ons_csv(cached.path, context, aliases=aliases, emit=collector.emit)
        rows_total += result.rows_out
        period_label = latest.label if latest else ""
        file_entry = {
            "url": url,
            "file_name": url_filename(url),
            "format": "csv",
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
        entry["files"].append(file_entry)  # type: ignore[union-attr]
        if result.rows_out > 0:
            entry["status"] = "ok"
            ok_count += 1
        elif result.error:
            entry["status"] = "failed"
            failed_count += 1
        else:
            entry["status"] = "empty"
        collector.record_file(
            source="ons",
            area="ons",
            dataset=dataset_id,
            period_label=period_label,
            url=url,
            area_url=url,
            cached=cached,
            result=result,
            status=file_entry["status"] if file_entry["status"] != "ok" else None,
            note="; ".join(result.notes),
        )
        collector.log(f"ons {dataset_id}: {entry['status']} {result.rows_out:,} rows ({period_label})")
        report["datasets"].append(entry)  # type: ignore[union-attr]

    for spec in CURATED_FILES:
        dataset_id = str(spec["dataset"])
        url = str(spec["url"])
        entry = {
            "dataset": dataset_id,
            "title": str(spec["title"]),
            "status": "ok",
            "api_url": url,
            "files": [],
            "notes": ["curated ONS file release"],
            "error": None,
        }
        try:
            cached = collector.download("ons", url)
        except FetchError as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            failed_count += 1
            report["datasets"].append(entry)  # type: ignore[union-attr]
            collector.log(f"ons {dataset_id}: FAILED {error}")
            continue
        period = parse_period(spec.get("period"))
        context = RowContext(
            source="ons",
            area="ons",
            dataset=dataset_id,
            period=period,
            source_url=url,
            sha256=cached.sha256,
            fetched_at=cached.fetched_at,
        )
        result = process_file(cached.path, context, collector.emit)
        rows_total += result.rows_out
        period_label = period.label if period else ""
        file_entry = {
            "url": url,
            "file_name": url_filename(url),
            "format": Path(url_filename(url)).suffix.lower().lstrip("."),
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
        entry["files"].append(file_entry)  # type: ignore[union-attr]
        if result.rows_out > 0:
            entry["status"] = "ok"
            ok_count += 1
        elif result.error:
            entry["status"] = "failed"
            failed_count += 1
        else:
            entry["status"] = "empty"
        collector.record_file(
            source="ons",
            area="ons",
            dataset=dataset_id,
            period_label=period_label,
            url=url,
            area_url=url,
            cached=cached,
            result=result,
            status=file_entry["status"] if file_entry["status"] != "ok" else None,
            note="; ".join(result.notes),
        )
        collector.log(f"ons {dataset_id}: {entry['status']} {result.rows_out:,} rows ({period_label})")
        report["datasets"].append(entry)  # type: ignore[union-attr]

    report["rows"] = rows_total
    report["datasets_ok"] = ok_count
    report["datasets_failed"] = failed_count
    if ok_count:
        report["status"] = "ok"
    elif failed_count:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    return report
