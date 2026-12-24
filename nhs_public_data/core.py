"""Shared collection state, output writer and helpers for all sources."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import requests

from .http import CachedFile, FetchError, Fetcher, FileCache, FileTooLarge, FetchPolicy, USER_AGENT, url_filename, utc_now
from .normalize import SCHEMA_COLUMNS, FileResult, RowContext, process_file

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Row caps are off by default: all rows are kept. A caller can still pass an
# explicit per-source cap with --source-row-cap for a diagnostic run, but no
# scheduled collection drops rows.
DEFAULT_SOURCE_ROW_CAPS: dict[str, int] = {}


@dataclass
class Options:
    out_dir: Path = PROJECT_ROOT / "data"
    cache_dir: Path = PROJECT_ROOT / ".cache" / "downloads"
    max_file_mb: float = 300.0
    refresh: bool = False
    revalidate: bool = True
    delay: float = 0.5
    timeout: int = 60
    attempts: int = 4
    dry_run: bool = False
    sources: tuple[str, ...] | None = None
    area_filter: str | None = None
    source_row_caps: dict[str, int] | None = None
    nhs_digital_max_file_mb: float = 1024.0
    nhs_digital_http_fallback: bool = True
    raw_full_max_mb: float = 1.0
    raw_total_mb: float = 24.0
    raw_sample_kb: int = 32
    raw_sample_total_mb: float = 12.0
    derive_nof: bool = False


@dataclass
class DatasetStat:
    source: str
    area: str
    dataset: str
    period: str
    rows: int = 0
    rows_in: int = 0
    metrics: set[str] = field(default_factory=set)
    source_urls: list[str] = field(default_factory=list)
    file_sha256: list[str] = field(default_factory=list)
    gaps: dict[str, int] = field(default_factory=dict)
    status: str = "ok"
    note: str = ""
    area_url: str = ""

    def as_manifest(self) -> dict[str, object]:
        return {
            "source": self.source,
            "area": self.area,
            "dataset": self.dataset,
            "period": self.period,
            "rows": self.rows,
            "rows_in": self.rows_in,
            "metrics": len(self.metrics),
            "source_urls": self.source_urls,
            "file_sha256": self.file_sha256,
            "status": self.status,
            "note": self.note,
        }


def _parquet_schema():
    import pyarrow as pa

    fields = []
    for column in SCHEMA_COLUMNS:
        if column == "value":
            fields.append((column, pa.float64()))
        else:
            fields.append((column, pa.string()))
    return pa.schema(fields)


class _PartWriter:
    def __init__(self, path: Path, source: str, area: str, part_index: int, *, row_group_size: int, rows_per_part: int) -> None:
        import pyarrow.parquet as pq

        self.path = path
        self.source = source
        self.area = area
        self.part_index = part_index
        self.row_group_size = row_group_size
        self.rows_per_part = rows_per_part
        self.schema = _parquet_schema()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.writer = pq.ParquetWriter(str(path), self.schema, compression="zstd", compression_level=3)
        self.columns: dict[str, list[object]] = {column: [] for column in SCHEMA_COLUMNS}
        self.buffered = 0
        self.rows = 0
        self.closed = False

    def append(self, row: dict[str, object]) -> None:
        for column in SCHEMA_COLUMNS:
            value = row.get(column, "")
            if column == "value":
                self.columns[column].append(float(value) if value not in ("", None) else None)
            else:
                self.columns[column].append(None if value in ("", None) else str(value))
        self.buffered += 1
        self.rows += 1
        if self.buffered >= self.row_group_size:
            self.flush()

    def flush(self) -> None:
        if not self.buffered:
            return
        import pyarrow as pa

        arrays = [pa.array(self.columns[column], type=self.schema.field(column).type) for column in SCHEMA_COLUMNS]
        table = pa.Table.from_arrays(arrays, schema=self.schema)
        self.writer.write_table(table)
        for column in SCHEMA_COLUMNS:
            self.columns[column].clear()
        self.buffered = 0

    def close(self) -> dict[str, object]:
        if self.closed:
            return self.info()
        self.flush()
        self.writer.close()
        self.closed = True
        return self.info()

    def info(self) -> dict[str, object]:
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest() if self.path.exists() else ""
        return {
            "path": str(self.path),
            "source": self.source,
            "area": self.area,
            "part": self.part_index,
            "rows": self.rows,
            "bytes": self.path.stat().st_size if self.path.exists() else 0,
            "sha256": digest,
        }


class DatasetWriter:
    """Stream tidy rows into Parquet parts under data/tidy.

    One dataset, partitioned by source and area. Every part holds a row group
    stream so large tables never sit in memory. The old tidy folder is only
    replaced after a clean finish.
    """

    def __init__(
        self,
        out_dir: Path,
        *,
        row_group_size: int = 50_000,
        rows_per_part: int = 500_000,
    ) -> None:
        self.out_dir = Path(out_dir)
        self.final_dir = self.out_dir / "tidy"
        self.tmp_dir = self.out_dir / "tidy.part"
        if self.tmp_dir.exists():
            shutil.rmtree(self.tmp_dir)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.row_group_size = row_group_size
        self.rows_per_part = rows_per_part
        self.parts: dict[tuple[str, str], _PartWriter] = {}
        self.finished_parts: list[dict[str, object]] = []
        self.next_index: dict[tuple[str, str], int] = {}
        self.rows = 0
        self.closed = False

    def _start_part(self, source: str, area: str) -> _PartWriter:
        key = (source, area)
        index = self.next_index.get(key, 0)
        self.next_index[key] = index + 1
        source_dir = re.sub(r"[^a-z0-9-]+", "-", source.lower()).strip("-") or "source"
        area_dir = re.sub(r"[^a-z0-9-]+", "-", area.lower()).strip("-") or "area"
        path = self.tmp_dir / f"source={source_dir}" / f"area={area_dir}" / f"part-{index:03d}.parquet"
        writer = _PartWriter(
            path,
            source,
            area,
            index,
            row_group_size=self.row_group_size,
            rows_per_part=self.rows_per_part,
        )
        self.parts[key] = writer
        return writer

    def write(self, row: dict[str, object]) -> None:
        source = str(row.get("source") or "unknown")
        area = str(row.get("area") or "unknown")
        key = (source, area)
        writer = self.parts.get(key)
        if writer is None:
            writer = self._start_part(source, area)
        writer.append(row)
        self.rows += 1
        if writer.rows >= self.rows_per_part:
            info = writer.close()
            self.finished_parts.append(info)
            self.parts.pop(key, None)

    def close(self) -> list[dict[str, object]]:
        if self.closed:
            return self.finished_parts
        for key in list(self.parts):
            info = self.parts[key].close()
            self.finished_parts.append(info)
        self.parts.clear()
        if self.final_dir.exists():
            shutil.rmtree(self.final_dir)
        self.tmp_dir.replace(self.final_dir)
        # Rewrite paths relative to the output folder, using forward slashes.
        parts: list[dict[str, object]] = []
        for info in sorted(self.finished_parts, key=lambda item: (str(item["source"]), str(item["area"]), int(item["part"]))):
            relative = Path(str(info["path"])).relative_to(self.tmp_dir).as_posix()
            parts.append(
                {
                    "path": relative,
                    "source": info["source"],
                    "area": info["area"],
                    "rows": info["rows"],
                    "bytes": info["bytes"],
                    "sha256": info["sha256"],
                }
            )
        self.finished_parts = parts
        self.closed = True
        return parts


def dataset_name_from_url(url: str, area: str) -> str:
    name = Path(urlparse(url).path).stem
    name = re.sub(r"(?i)(^|[-_ ])(csv|xlsx|xls|ods|zip|final|finalised|revised|provisional|update|updated|data)(?=$|[-_ ])", " ", name)
    name = re.sub(r"(?i)\b\d+(\.\d+)?\s?(kb|mb|gb)\b", " ", name)
    name = re.sub(r"[-_ ]+", " ", name).strip()
    return name or area


class Collector:
    """Runs sources, streams rows and records every result and gap."""

    def __init__(
        self,
        options: Options,
        *,
        writer: DatasetWriter | None = None,
        log: Callable[[str], None] | None = None,
        sleep=time.sleep,
    ) -> None:
        self.options = options
        self.log = log or (lambda message: print(message, flush=True))
        self.fetcher = Fetcher(
            FetchPolicy(
                delay=options.delay,
                timeout=options.timeout,
                attempts=options.attempts,
            ),
            sleep=sleep,
            log=self.log,
        )
        self.cache = FileCache(options.cache_dir, revalidate=options.revalidate)
        self.writer = writer
        self.datasets: dict[tuple[str, str, str, str], DatasetStat] = {}
        self.source_reports: dict[str, dict[str, object]] = {}
        self.rows = 0
        self.files_downloaded = 0
        self.files_cached = 0
        self.dry_run = options.dry_run
        self.source_caps = dict(DEFAULT_SOURCE_ROW_CAPS)
        if options.source_row_caps:
            self.source_caps.update(options.source_row_caps)
        self.rows_by_source: Counter[str] = Counter()
        self.capped_rows: Counter[str] = Counter()
        self.raw_files: dict[str, dict[str, object]] = {}
        self.head_cache: dict[str, dict[str, object]] = {}

    def head_info(self, url: str, *, timeout: float | None = None) -> dict[str, object]:
        """Return HEAD metadata (size, ETag, Last-Modified) without the body."""
        if url in self.head_cache:
            return self.head_cache[url]
        info: dict[str, object] = {"bytes": None, "etag": None, "last_modified": None}
        try:
            self.fetcher._pause()
            self.fetcher.requests_made += 1
            wait = min(float(timeout or self.options.timeout), 30.0)
            response = self.fetcher.session.head(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=wait,
                allow_redirects=True,
            )
            if response.status_code < 400:
                length = response.headers.get("Content-Length")
                try:
                    info["bytes"] = int(length) if length is not None else None
                except (TypeError, ValueError):
                    info["bytes"] = None
                info["etag"] = response.headers.get("ETag")
                info["last_modified"] = response.headers.get("Last-Modified")
            response.close()
        except (requests.RequestException, ValueError, OSError):
            pass
        self.head_cache[url] = info
        return info

    def emit(self, row: dict[str, object]) -> bool:
        source = str(row.get("source") or "")
        cap = self.source_caps.get(source)
        if cap is not None and self.rows_by_source[source] >= cap:
            self.capped_rows[source] += 1
            return False
        if self.writer is not None:
            self.writer.write(row)
        self.rows += 1
        self.rows_by_source[source] += 1
        return True

    def cap_reached(self, source: str) -> bool:
        cap = self.source_caps.get(source)
        return cap is not None and self.rows_by_source[source] >= cap

    def _register_raw(
        self,
        *,
        source: str,
        url: str,
        path: Path,
        sha256: str,
        bytes: int,
        fetched_at: str,
        area: str = "",
        period: str = "",
        filename: str = "",
    ) -> None:
        entry = self.raw_files.get(url)
        if entry is None:
            entry = {
                "source": source,
                "url": url,
                "cache_path": str(path),
                "sha256": sha256,
                "bytes": bytes,
                "fetched_at": fetched_at,
                "area": area,
                "period": period,
                "filename": filename,
            }
            self.raw_files[url] = entry
        else:
            entry.update(
                {
                    "cache_path": str(path),
                    "sha256": sha256,
                    "bytes": bytes,
                    "fetched_at": fetched_at,
                }
            )
        if area and not entry.get("area"):
            entry["area"] = area
        if period and not entry.get("period"):
            entry["period"] = period
        if filename and not entry.get("filename"):
            entry["filename"] = filename

    def store_raw_bytes(
        self,
        *,
        source: str,
        url: str,
        payload: bytes,
        filename: str,
        area: str = "",
        period: str = "",
    ) -> dict[str, object]:
        """Keep an API response as a raw file with a checksum sidecar."""
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-._") or "response.json"
        folder = self.cache.root / re.sub(r"[^a-z0-9-]+", "-", source.lower()) / hashlib.sha1(
            url.encode("utf-8")
        ).hexdigest()[:12]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / safe_name
        path.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        fetched_at = utc_now()
        meta = {
            "url": url,
            "sha256": digest,
            "bytes": len(payload),
            "fetched_at": fetched_at,
            "source": source,
        }
        path.with_name(path.name + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self._register_raw(
            source=source,
            url=url,
            path=path,
            sha256=digest,
            bytes=len(payload),
            fetched_at=fetched_at,
            area=area,
            period=period,
            filename=safe_name,
        )
        return {"path": path, "sha256": digest, "bytes": len(payload), "fetched_at": fetched_at}

    def raw_entries(self) -> list[dict[str, object]]:
        """Attach area/period from the dataset records, then return raw entries."""
        by_url: dict[str, DatasetStat] = {}
        for stat in self.datasets.values():
            for url in stat.source_urls:
                by_url.setdefault(url, stat)
        entries: list[dict[str, object]] = []
        for url, entry in self.raw_files.items():
            stat = by_url.get(url)
            if stat is not None:
                if not entry.get("area"):
                    entry["area"] = stat.area
                if not entry.get("period"):
                    entry["period"] = stat.period
            entries.append(dict(entry))
        return sorted(entries, key=lambda item: (str(item.get("source")), str(item.get("period")), str(item.get("url"))))

    def download(
        self,
        source: str,
        url: str,
        *,
        fetcher=None,
        max_file_mb: float | None = None,
    ) -> CachedFile:
        limit_mb = self.options.max_file_mb if max_file_mb is None else max_file_mb
        max_bytes = int(limit_mb * 1024 * 1024) if limit_mb > 0 else None
        cached = self.cache.fetch(
            fetcher or self.fetcher,
            source=source,
            url=url,
            refresh=self.options.refresh,
            max_bytes=max_bytes,
        )
        if cached.from_cache:
            self.files_cached += 1
        else:
            self.files_downloaded += 1
        self._register_raw(
            source=source,
            url=url,
            path=cached.path,
            sha256=cached.sha256,
            bytes=cached.bytes,
            fetched_at=cached.fetched_at,
            filename=url_filename(url),
        )
        return cached

    def record_file(
        self,
        *,
        source: str,
        area: str,
        dataset: str,
        period_label: str,
        url: str,
        area_url: str = "",
        cached: CachedFile | None = None,
        result: FileResult | None = None,
        status: str | None = None,
        note: str = "",
        sha256: str = "",
    ) -> DatasetStat:
        key = (source, area, dataset, period_label)
        stat = self.datasets.get(key)
        if stat is None:
            stat = DatasetStat(
                source=source,
                area=area,
                dataset=dataset,
                period=period_label,
                area_url=area_url,
                status="ok",
            )
            self.datasets[key] = stat
        if url and url not in stat.source_urls:
            stat.source_urls.append(url)
        checksum = (cached.sha256 if cached else "") or sha256
        if checksum and checksum not in stat.file_sha256:
            stat.file_sha256.append(checksum)
        if result is not None:
            stat.rows += result.rows_out
            stat.rows_in += result.rows_in
            stat.metrics.update(result.metrics)
            for reason, count in result.gaps.items():
                stat.gaps[reason] = stat.gaps.get(reason, 0) + count
            if result.error:
                stat.status = "partial" if stat.rows else "failed"
                stat.note = result.error
            elif result.rows_out == 0 and status is None:
                if stat.status == "ok":
                    stat.status = "empty"
                stat.note = "; ".join(result.notes[:3]) or "no numeric metric rows"
        if status and status != "ok":
            if status == "failed":
                stat.status = "failed"
            elif status in ("empty", "skipped_oversize", "skipped_no_period", "skipped_unsupported", "skipped_duplicate") and stat.status == "ok":
                stat.status = status
        if note:
            stat.note = f"{stat.note}; {note}" if stat.note and note not in stat.note else note
        return stat

    def process_download(
        self,
        *,
        source: str,
        area: str,
        dataset: str,
        period_label: str,
        url: str,
        period,
        area_url: str = "",
        column_aliases: dict[str, str] | None = None,
        download_url: str | None = None,
        file_name: str | None = None,
        format_hint: str | None = None,
    ) -> dict[str, object]:
        """Download (or reuse) and parse one file. Returns a file report dict."""
        reported_name = file_name or url_filename(url)
        entry: dict[str, object] = {
            "url": url,
            "file_name": reported_name,
            "format": (format_hint or Path(reported_name).suffix.lower().lstrip(".")),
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
        if self.dry_run:
            entry["status"] = "discovered"
            return entry

        try:
            fetch_url = download_url or url
            limit_mb = self.options.max_file_mb
            max_bytes = int(limit_mb * 1024 * 1024) if limit_mb > 0 else None
            cached = self.cache.fetch(
                self.fetcher,
                source=source,
                url=fetch_url,
                refresh=self.options.refresh,
                max_bytes=max_bytes,
            )
            if cached.from_cache:
                self.files_cached += 1
            else:
                self.files_downloaded += 1
            self._register_raw(
                source=source,
                url=url,
                path=cached.path,
                sha256=cached.sha256,
                bytes=cached.bytes,
                fetched_at=cached.fetched_at,
                filename=reported_name or url_filename(url),
            )
        except FileTooLarge as error:
            entry["status"] = "skipped_oversize"
            entry["error"] = str(error)
            entry["note"] = f"over the {self.options.max_file_mb:g} MB file guard; listed as a gap"
            self.record_file(
                source=source,
                area=area,
                dataset=dataset,
                period_label=period_label,
                url=url,
                area_url=area_url,
                status="skipped_oversize",
                note=entry["note"],
            )
            return entry
        except (FetchError, OSError) as error:
            entry["status"] = "failed"
            entry["error"] = str(error)
            self.record_file(
                source=source,
                area=area,
                dataset=dataset,
                period_label=period_label,
                url=url,
                area_url=area_url,
                status="failed",
                note=str(error),
            )
            return entry
        entry.update(
            {
                "sha256": cached.sha256,
                "bytes": cached.bytes,
                "from_cache": cached.from_cache,
                "fetched_at": cached.fetched_at,
                "changed": cached.changed,
            }
        )
        context = RowContext(
            source=source,
            area=area,
            dataset=dataset,
            period=period,
            source_url=url,
            sha256=cached.sha256,
            fetched_at=cached.fetched_at,
            column_aliases=column_aliases or {},
        )
        parse_path = cached.path
        cleanup_path: Path | None = None
        parse_suffix = (format_hint or Path(reported_name).suffix.lstrip(".")).lower()
        if parse_suffix and parse_path.suffix.lower() != "." + parse_suffix.lstrip("."):
            cleanup_path = parse_path.with_name(parse_path.name + "." + parse_suffix.lstrip("."))
            try:
                if cleanup_path.exists():
                    cleanup_path.unlink()
                try:
                    os.link(parse_path, cleanup_path)
                except OSError:
                    shutil.copyfile(parse_path, cleanup_path)
                parse_path = cleanup_path
            except OSError:
                cleanup_path = None
        try:
            result = process_file(parse_path, context, self.emit)
        finally:
            if cleanup_path is not None:
                cleanup_path.unlink(missing_ok=True)
        entry.update(
            {
                "status": "ok" if not result.error else ("partial" if result.rows_out else "failed"),
                "rows": result.rows_out,
                "rows_in": result.rows_in,
                "gaps": result.gaps,
                "metrics": len(result.metrics),
                "note": "; ".join(result.notes),
                "error": result.error,
            }
        )
        self.record_file(
            source=source,
            area=area,
            dataset=dataset,
            period_label=period_label,
            url=url,
            area_url=area_url,
            cached=cached,
            result=result,
            status=entry["status"] if entry["status"] != "ok" else None,
            note="; ".join(result.notes),
        )
        return entry
