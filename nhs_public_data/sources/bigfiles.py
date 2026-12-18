"""Collect the big files queued by the main collection.

The main collection routes files above its size thresholds here.  Each run of
this source processes one chunk of the queue; files are downloaded streaming
and parsed row by row, never loaded whole into memory.  The scheduled workflow
runs chunks in parallel and a merge job joins them into the shared dataset.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core import Collector, PROJECT_ROOT
from ..http import FileTooLarge, FetchError, url_filename
from ..periods import parse_period

QUEUE_PATH = PROJECT_ROOT / "data" / "bigfiles_queue.json"
STATIC_QUEUE_PATH = Path(__file__).resolve().parent.parent / "fad_bigfiles.json"


def load_queue(queue_path: Path | None = None) -> list[dict[str, object]]:
    candidates = [queue_path, QUEUE_PATH, STATIC_QUEUE_PATH]
    for path in candidates:
        if path is None or not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        files = payload.get("files") if isinstance(payload, dict) else payload
        if isinstance(files, list) and files:
            return [dict(item) for item in files if isinstance(item, dict) and item.get("url")]
    return []


def _completed_urls() -> set[str]:
    """URLs already parsed successfully into the committed big-file bundle."""
    for path in (QUEUE_PATH.parent / "bigfiles_bundle.json", PROJECT_ROOT / "data" / "bigfiles_bundle.json"):
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        report = payload.get("report") if isinstance(payload, dict) else {}
        files = (report.get("files") if isinstance(report, dict) else None) or []
        return {
            str(item.get("url"))
            for item in files
            if isinstance(item, dict) and item.get("url") and item.get("status") in ("ok", "partial")
        }
    return set()


def assign_chunks(files: list[dict[str, object]], chunk_total: int) -> list[list[dict[str, object]]]:
    """Balance files across chunks by size, largest first, deterministically."""
    total = max(1, int(chunk_total))
    buckets: list[list[dict[str, object]]] = [[] for _ in range(total)]
    loads = [0] * total
    ordered = sorted(
        files,
        key=lambda item: (-int(item.get("size") or 0), str(item.get("url") or "")),
    )
    for item in ordered:
        index = min(range(total), key=lambda i: (loads[i], i))
        buckets[index].append(item)
        loads[index] += int(item.get("size") or 0)
    return buckets


def collect(
    collector: Collector,
    *,
    queue_path: Path | None = None,
    chunk_index: int = 0,
    chunk_total: int = 1,
) -> dict[str, object]:
    files = load_queue(queue_path)
    completed = _completed_urls()
    if completed:
        files = [item for item in files if str(item.get("url") or "") not in completed]
    total = max(1, int(chunk_total))
    index = int(chunk_index) % total
    selected = assign_chunks(files, total)[index] if total > 1 else files
    report: dict[str, object] = {
        "source": "fad-bigfiles",
        "status": "ok" if selected else "empty",
        "url": "big files queued from the main collection (NHSBSA and F&D pages)",
        "method": "streaming download and row-by-row parse in parallel chunks",
        "license": "Open Government Licence v3.0 (OGL)",
        "queue_total": len(files),
        "chunk_index": index,
        "chunk_total": total,
        "chunk_files": len(selected),
        "files": [],
        "rows": 0,
        "notes": [],
        "error": None,
    }
    report_files: list[dict[str, object]] = report["files"]  # type: ignore[assignment]
    total_rows = 0
    ok_files = 0
    failed_files = 0
    for spec in selected:
        url = str(spec.get("url") or "")
        download_url = str(spec.get("download_url") or url)
        file_name = str(spec.get("file_name") or url_filename(url))
        area = str(spec.get("area") or spec.get("origin") or "big-files")
        dataset = str(spec.get("dataset") or Path(file_name).stem or area)
        period = parse_period(str(spec.get("period_label") or "")) or parse_period(file_name)
        period_label = period.label if period else str(spec.get("period_label") or "latest")
        area_url = str(spec.get("area_url") or spec.get("page_url") or url)
        format_hint = str(spec.get("format_hint") or "").lower().lstrip(".")
        file_entry = collector.process_download(
            source="fad-bigfiles",
            area=area,
            dataset=dataset,
            period_label=period_label,
            url=url,
            period=period,
            area_url=area_url,
            download_url=download_url if download_url != url else None,
            file_name=file_name,
            format_hint=format_hint or None,
        )
        file_entry["source"] = "fad-bigfiles"
        file_entry["dataset"] = dataset
        file_entry["size"] = int(spec.get("size") or file_entry.get("bytes") or 0)
        report_files.append(file_entry)
        total_rows += int(file_entry.get("rows") or 0)
        status = str(file_entry.get("status") or "")
        if status in ("ok", "partial") and int(file_entry.get("rows") or 0) > 0:
            ok_files += 1
            collector.log(
                f"fad-bigfiles [{index + 1}/{total}] {file_name}: {status} {int(file_entry.get('rows') or 0):,} rows"
            )
        else:
            if status == "failed":
                failed_files += 1
            collector.log(
                f"fad-bigfiles [{index + 1}/{total}] {file_name}: {status} "
                f"{file_entry.get('error') or file_entry.get('note') or ''}"
            )
    report["rows"] = total_rows
    report["files_ok"] = ok_files
    report["files_failed"] = failed_files
    if not selected:
        report["status"] = "empty"
    elif ok_files:
        report["status"] = "ok"
    elif failed_files == len(selected):
        report["status"] = "failed"
    else:
        report["status"] = "partial"
    return report
