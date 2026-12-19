"""Manifest, state, change detection and run reports."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .core import DatasetStat
from .normalize import SCHEMA_COLUMNS
from .periods import parse_period

STATE_VERSION = 1


def state_key(stat: DatasetStat) -> str:
    return f"{stat.source}|{stat.area}|{stat.dataset}|{stat.period}"


def build_state(
    datasets: list[DatasetStat],
    source_reports: list[dict[str, object]],
    *,
    updated_at: str,
) -> dict[str, object]:
    state_datasets: dict[str, object] = {}
    for stat in sorted(datasets, key=lambda item: state_key(item)):
        state_datasets[state_key(stat)] = {
            "source": stat.source,
            "area": stat.area,
            "dataset": stat.dataset,
            "period": stat.period,
            "status": stat.status,
            "rows": stat.rows,
            "rows_in": stat.rows_in,
            "files": {url: sha for url, sha in zip(stat.source_urls, stat.file_sha256)},
            "source_urls": stat.source_urls,
            "file_sha256": stat.file_sha256,
            "note": stat.note,
        }
    sources: dict[str, object] = {}
    for report in source_reports:
        source = str(report.get("source"))
        sources[source] = {
            "status": report.get("status"),
            "rows": report.get("rows", 0),
            "datasets": sum(1 for stat in datasets if stat.source == source),
        }
    return {
        "version": STATE_VERSION,
        "updated_at": updated_at,
        "sources": sources,
        "datasets": state_datasets,
    }


def _dataset_identity(key: str, meta: dict) -> tuple[str, str, str]:
    parts = key.split("|", 3)
    source = str(meta.get("source") or (parts[0] if len(parts) > 0 else ""))
    area = str(meta.get("area") or (parts[1] if len(parts) > 1 else ""))
    period = str(meta.get("period") or (parts[3] if len(parts) > 3 else ""))
    return source, area, period


def _period_order(value: str) -> tuple[str, int]:
    parsed = parse_period(value)
    if parsed is None:
        return ("", 0)
    end, start, weight = parsed.sort_key()
    return (f"{end.isoformat()}|{start.isoformat()}|{weight:02d}", 1)


def _period_within(current_value: str, previous_value: str) -> bool:
    """True when a more granular period sits inside the previous period."""
    current = parse_period(current_value)
    previous = parse_period(previous_value)
    if current is None or previous is None:
        return False
    return current.start >= previous.start and current.end <= previous.end


def compare_state(previous: dict, current: dict) -> dict[str, object]:
    """Describe changes since the last run and list regressions."""
    previous_datasets: dict = previous.get("datasets") or {}
    current_datasets: dict = current.get("datasets") or {}
    new_datasets = sorted(set(current_datasets) - set(previous_datasets))
    disappeared = sorted(set(previous_datasets) - set(current_datasets))
    changed_files: list[dict[str, str]] = []
    row_changes: list[dict[str, object]] = []
    status_changes: list[dict[str, object]] = []
    superseded_datasets: list[dict[str, object]] = []
    regressions: list[dict[str, object]] = []

    for key in sorted(set(previous_datasets) & set(current_datasets)):
        before = previous_datasets[key]
        now = current_datasets[key]
        before_files = before.get("files") or {}
        now_files = now.get("files") or {}
        for url in sorted(set(before_files) | set(now_files)):
            if before_files.get(url) != now_files.get(url):
                changed_files.append(
                    {
                        "dataset": key,
                        "url": url,
                        "previous_sha256": str(before_files.get(url) or ""),
                        "current_sha256": str(now_files.get(url) or ""),
                    }
                )
        before_rows = int(before.get("rows") or 0)
        now_rows = int(now.get("rows") or 0)
        if before_rows != now_rows:
            row_changes.append(
                {"dataset": key, "previous_rows": before_rows, "current_rows": now_rows}
            )
        if before.get("status") != now.get("status"):
            status_changes.append(
                {
                    "dataset": key,
                    "previous_status": before.get("status"),
                    "current_status": now.get("status"),
                }
            )
        previously_ok = before.get("status") == "ok" and before_rows > 0
        now_ok = now.get("status") == "ok" and now_rows > 0
        if previously_ok and not now_ok:
            regressions.append(
                {
                    "dataset": key,
                    "reason": f"was ok with {before_rows} rows, now {now.get('status')} with {now_rows} rows",
                    "previous_rows": before_rows,
                    "current_rows": now_rows,
                }
            )
        elif previously_ok and now_ok and before_rows >= 100 and now_rows < before_rows * 0.5:
            regressions.append(
                {
                    "dataset": key,
                    "reason": f"row count dropped from {before_rows} to {now_rows} (more than half)",
                    "previous_rows": before_rows,
                    "current_rows": now_rows,
                }
            )

    current_ok_by_area: dict[tuple[str, str], list[tuple[tuple[str, int], str, str]]] = defaultdict(list)
    for key, now in current_datasets.items():
        if now.get("status") == "ok" and int(now.get("rows") or 0) > 0:
            source, area, period = _dataset_identity(key, now)
            current_ok_by_area[(source, area)].append((_period_order(period), period, key))

    for key in disappeared:
        before = previous_datasets[key]
        before_rows = int(before.get("rows") or 0)
        if before.get("status") != "ok" or before_rows <= 0:
            continue
        source, area, period = _dataset_identity(key, before)
        before_order = _period_order(period)
        replacements = [
            current_key
            for current_order, current_period, current_key in current_ok_by_area.get((source, area), [])
            if current_order >= before_order or _period_within(current_period, period)
        ]
        if replacements:
            superseded_datasets.append(
                {"dataset": key, "replaced_by": sorted(replacements)}
            )
            continue
        regressions.append(
            {
                "dataset": key,
                "reason": f"disappeared from the output (previously {before_rows} rows)",
                "previous_rows": before_rows,
                "current_rows": 0,
            }
        )

    previous_sources: dict = previous.get("sources") or {}
    current_sources: dict = current.get("sources") or {}
    source_regressions: list[dict[str, object]] = []
    for source, before in previous_sources.items():
        now = current_sources.get(source)
        if before.get("status") == "ok" and (
            now is None or now.get("status") not in ("ok", "unsourceable")
        ):
            source_regressions.append(
                {
                    "source": source,
                    "reason": f"source was ok, now {now.get('status') if now else 'missing'}",
                }
            )
    regressions.extend(source_regressions)

    return {
        "new_datasets": new_datasets,
        "disappeared_datasets": disappeared,
        "superseded_datasets": superseded_datasets,
        "changed_files": changed_files,
        "row_changes": row_changes,
        "status_changes": status_changes,
        "regressions": regressions,
        "previous_run_present": bool(previous),
    }


def build_manifest(
    *,
    run_date: str,
    dataset_path: str,
    dataset_sha256: str,
    dataset_bytes: int,
    dataset_files: list[dict[str, object]] | None = None,
    rows: int,
    datasets: list[DatasetStat],
    source_reports: list[dict[str, object]],
    raw_files: list[dict[str, object]] | None = None,
    raw_summary: dict[str, object] | None = None,
) -> dict[str, object]:
    source_licenses = {
        str(report.get("source")): str(report.get("license"))
        for report in source_reports
        if report.get("license")
    }
    dataset_entries = []
    for stat in sorted(datasets, key=lambda item: (item.source, item.area, item.dataset, item.period)):
        entry = stat.as_manifest()
        entry["area_url"] = stat.area_url
        if stat.source in source_licenses:
            entry["license"] = source_licenses[stat.source]
        dataset_entries.append(entry)
    sources: dict[str, object] = {}
    for report in source_reports:
        source = str(report.get("source"))
        entries = [item for item in datasets if item.source == source]
        periods = sorted({item.period for item in entries if item.period})
        urls = sorted({url for item in entries for url in item.source_urls})
        sources[source] = {
            "status": report.get("status"),
            "rows": report.get("rows", 0),
            "datasets": len(entries),
            "periods": periods,
            "source_urls": urls,
            "notes": report.get("notes") or [],
        }
        if report.get("error"):
            sources[source]["error"] = report.get("error")  # type: ignore[index]
        if report.get("license"):
            sources[source]["license"] = report.get("license")
        if report.get("method"):
            sources[source]["method"] = report.get("method")
        if report.get("update_rhythm"):
            sources[source]["update_rhythm"] = report.get("update_rhythm")
    return {
        "name": "nhs-public-data",
        "version": 1,
        "run_date": run_date,
        "license": "MIT",
        "dataset_path": dataset_path,
        "raw_path": (raw_summary or {}).get("raw_path", "data/raw"),
        "raw_index_path": (raw_summary or {}).get("raw_index_path", "data/raw/index.json"),
        "dataset_format": "Parquet (zstd), one tidy long dataset partitioned by source and area",
        "raw_format": "Original downloaded files, one folder per source and period, with a .source.json sidecar",
        "raw_summary": raw_summary or {},
        "raw_files": raw_files or [],
        "dataset_sha256": dataset_sha256,
        "dataset_bytes": dataset_bytes,
        "dataset_file_count": len(dataset_files or []),
        "dataset_files": dataset_files or [],
        "raw_file_count": len(raw_files or []),
        "rows": rows,
        "schema": list(SCHEMA_COLUMNS),
        "schema_types": {column: ("double" if column == "value" else "string") for column in SCHEMA_COLUMNS},
        "source_count": len(sources),
        "sources": sources,
        "periods": sorted({item.period for item in datasets if item.period}),
        "unsourceable": [
            {
                "source": item.get("source"),
                "url": item.get("url"),
                "error": item.get("error"),
                "notes": item.get("notes") or [],
            }
            for item in source_reports
            if item.get("status") in ("unsourceable", "reachable_not_collected")
        ],
        "datasets": dataset_entries,
        "state_path": "data/state.json",
        "report_paths": {"json": "data/report.json", "markdown": "data/report.md"},
    }


def _fmt(value: object) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def markdown_report(report: dict[str, object]) -> str:
    summary = report.get("summary") or {}
    lines: list[str] = []
    lines.append("# NHS public data run report")
    lines.append("")
    lines.append(f"- Run started: {report.get('run_started_at')}")
    lines.append(f"- Run finished: {report.get('run_finished_at')}")
    lines.append(f"- Duration: {report.get('duration_seconds')} seconds")
    lines.append(f"- Mode: {'dry run (no files written)' if report.get('dry_run') else 'collection'}")
    lines.append(f"- Rows in tidy dataset: {_fmt(report.get('rows', 0))}")
    raw = report.get("raw") or {}
    if raw:
        lines.append(f"- Raw files recorded: {_fmt(raw.get('raw_files_total', 0))} "
                     f"({_fmt(raw.get('raw_originals', 0))} full, {_fmt(raw.get('raw_samples', 0))} samples, "
                     f"{_fmt(raw.get('raw_metadata_only', 0))} metadata only)")
        lines.append(f"- Raw committed bytes: {_fmt(raw.get('raw_committed_bytes', 0))}")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    lines.append("| Source | Status | Datasets | Files | Rows | Notes |")
    lines.append("| --- | --- | ---: | ---: | ---: | --- |")
    for source in report.get("sources") or []:
        files = sum(1 for item in (report.get("files") or []) if item.get("source") == source.get("source"))
        note = source.get("error") or "; ".join(str(item) for item in (source.get("notes") or [])[:2])
        dataset_count = source.get("datasets_recorded", "")
        cap = source.get("row_cap")
        if cap is not None:
            note = f"cap {_fmt(cap)}; capped rows {_fmt(source.get('rows_capped', 0))}. {note or ''}"
        lines.append(
            f"| {source.get('source')} | {source.get('status')} | {dataset_count} | "
            f"{_fmt(files)} | {_fmt(source.get('rows', 0))} | {str(note or '').replace('|', '/')} |"
        )
    lines.append("")
    for item in report.get("sources") or []:
        for key in ("notes",):
            for note in item.get(key) or []:
                lines.append(f"- `{item.get('source')}`: {note}")
    if any(item.get("notes") for item in report.get("sources") or []):
        lines.append("")
    lines.append("")
    if report.get("summary", {}).get("unsourceable"):
        lines.append("## Unsourceable / not collected")
        lines.append("")
        for item in report.get("unsourceable") or []:
            lines.append(f"- `{item.get('source')}`: {item.get('error')} ({item.get('url')})")
        lines.append("")

    nhse = next((item for item in report.get("sources") or [] if item.get("source") == "nhs-england"), None)
    if nhse:
        lines.append("## NHS England statistical work areas")
        lines.append("")
        lines.append(f"- Discovery method: {nhse.get('discovery')}")
        lines.append(
            f"- Areas: {nhse.get('areas_total')} total, {nhse.get('areas_ok')} with rows, "
            f"{nhse.get('areas_empty')} empty, {nhse.get('areas_failed')} failed, "
            f"{nhse.get('areas_skipped')} skipped"
        )
        if nhse.get("index_error"):
            lines.append(f"- JSON index error: {nhse.get('index_error')}")
        for note in nhse.get("notes") or []:
            lines.append(f"- Note: {note}")
        lines.append("")
        lines.append("| Area | Status | Period | Rows | Files | Notes |")
        lines.append("| --- | --- | --- | ---: | ---: | --- |")
        for area in nhse.get("areas") or []:
            period = (area.get("period") or {}).get("label") if area.get("period") else ""
            note = area.get("error") or "; ".join(str(item) for item in (area.get("notes") or [])[:4])
            lines.append(
                f"| `{area.get('slug')}` | {area.get('status')} | {period or ''} | "
                f"{_fmt(area.get('rows', 0))} | {len(area.get('files') or [])} | {str(note or '').replace('|', '/')} |"
            )
        lines.append("")

    digital = next(
        (item for item in report.get("sources") or [] if item.get("source") == "nhs-digital"),
        None,
    )
    if digital:
        lines.append("## NHS England Digital (Playwright Chromium)")
        lines.append("")
        lines.append(f"- Access method: {digital.get('method')}")
        lines.append(f"- Licence: {digital.get('license')}")
        lines.append(f"- Update rhythm: {digital.get('update_rhythm')}")
        lines.append(f"- Browser requests: {_fmt(digital.get('browser_requests', 0))}")
        lines.append(
            f"- Series: {digital.get('series_ok', 0)} with rows, "
            f"{digital.get('series_empty', 0)} empty, "
            f"{digital.get('series_failed', 0)} failed; "
            f"blocked files: {_fmt(digital.get('files_blocked', 0))}"
        )
        lines.append(
            f"- No row cap; file-size guard: {digital.get('file_size_guard_mb')} MB"
        )
        if digital.get("work_areas"):
            lines.append("")
            lines.append("| Work area | Series | With rows | Datasets/files | Rows |")
            lines.append("| --- | ---: | ---: | ---: | ---: |")
            for area in digital.get("work_areas") or []:
                lines.append(
                    f"| `{area.get('work_area')}` | {area.get('series')} | "
                    f"{area.get('series_ok')} | {area.get('datasets')} | "
                    f"{_fmt(area.get('rows', 0))} |"
                )
        if digital.get("series"):
            lines.append("")
            lines.append("| Series | Work area | Latest edition | Period | Status | Rows | Files | Notes |")
            lines.append("| --- | --- | --- | --- | --- | ---: | ---: | --- |")
            for series in digital.get("series") or []:
                note = series.get("error") or "; ".join(
                    str(item) for item in (series.get("notes") or [])[:2]
                )
                lines.append(
                    f"| `{series.get('slug')}` | {series.get('work_area')} | "
                    f"{series.get('edition_title') or ''} | {series.get('period') or ''} | "
                    f"{series.get('status')} | {_fmt(series.get('rows', 0))} | "
                    f"{len(series.get('files') or [])} | {str(note or '').replace('|', '/')} |"
                )
        lines.append("")
        if digital.get("blocked"):
            lines.append("### Blocked NHS Digital items")
            lines.append("")
            for item in digital.get("blocked") or []:
                lines.append(
                    f"- `{item.get('kind')}` {item.get('series') or ''} {item.get('url')}: "
                    f"{item.get('reason')}"
                )
            lines.append("")
        if digital.get("fallback_downloads"):
            lines.append("### NHS Digital plain HTTP download fallback")
            lines.append("")
            for item in digital.get("fallback_downloads") or []:
                lines.append(
                    f"- `{item.get('series')}` {item.get('url')}: browser download failed "
                    f"({item.get('reason')}); plain HTTP streaming fallback worked"
                )
            lines.append("")

    lines.append("## What was empty, skipped or failed")
    lines.append("")
    lines.append(f"- Empty or skipped datasets: {_fmt(summary.get('datasets_not_ok', 0))}")
    lines.append(f"- Failed files: {_fmt(summary.get('files_failed', 0))}")
    lines.append(f"- Blocked files: {_fmt(summary.get('files_blocked', 0))}")
    lines.append(f"- Files with no numeric values: {_fmt(summary.get('files_empty', 0))}")
    lines.append(f"- Files over the size guard: {_fmt(summary.get('files_skipped_oversize', 0))}")
    lines.append(f"- Files without a published period: {_fmt(summary.get('files_skipped_no_period', 0))}")
    lines.append(f"- Reported gaps (cells left out, not zero): {_fmt(summary.get('gaps_total', 0))}")
    top_gaps = summary.get("gaps_top") or []
    if top_gaps:
        lines.append("")
        lines.append("| Gap reason | Count |")
        lines.append("| --- | ---: |")
        for item in top_gaps:
            lines.append(f"| {item.get('reason')} | {_fmt(item.get('count', 0))} |")
    lines.append("")

    more_notes: list[str] = []
    for report_item in report.get("sources") or []:
        source = report_item.get("source")
        if source == "nhs-england":
            for area in report_item.get("areas") or []:
                for file in area.get("files") or []:
                    if file.get("status") in ("skipped_oversize", "skipped_unsupported", "failed", "partial") or (
                        file.get("status") == "ok" and int(file.get("rows") or 0) == 0
                    ):
                        more_notes.append(
                            f"- `nhs-england/{area.get('slug')}` file {file.get('file_name')}: "
                            f"{file.get('status')} {file.get('error') or file.get('note') or ''}"
                        )
        elif source == "cqc":
            for file in report_item.get("files") or []:
                if file.get("status") != "ok" or int(file.get("rows") or 0) == 0:
                    more_notes.append(
                        f"- `cqc` file {file.get('file_name')}: {file.get('status')} {file.get('error') or file.get('note') or ''}"
                    )
        elif source == "nhsbsa":
            for package in report_item.get("packages") or []:
                if package.get("status") != "ok":
                    more_notes.append(
                        f"- `nhsbsa/{package.get('package')}`: {package.get('status')} "
                        f"{package.get('error') or '; '.join(str(n) for n in (package.get('notes') or [])[:2])}"
                    )
        elif source == "ons":
            for dataset in report_item.get("datasets") or []:
                if dataset.get("status") != "ok":
                    more_notes.append(
                        f"- `ons/{dataset.get('dataset')}`: {dataset.get('status')} "
                        f"{dataset.get('error') or '; '.join(str(n) for n in (dataset.get('notes') or [])[:2])}"
                    )
        elif source in ("ukhsa", "ohid-fingertips", "nhs-digital"):
            for file in report_item.get("files") or []:
                if (
                    file.get("status") not in ("ok", "discovered")
                    or int(file.get("rows") or 0) == 0
                ):
                    more_notes.append(
                        f"- `{source}` file {file.get('file_name')}: {file.get('status')} "
                        f"{file.get('error') or file.get('note') or ''}"
                    )
        elif source == "nhs-oversight-framework":
            for file in report_item.get("files") or []:
                if file.get("status") not in ("ok", "discovered", "skipped_duplicate"):
                    more_notes.append(
                        f"- `{source}` file {file.get('file_name')}: {file.get('status')} "
                        f"{file.get('error') or file.get('note') or ''}"
                    )
    if more_notes:
        lines.append("### Area, package and dataset notes")
        lines.append("")
        lines.extend(more_notes[:200])
        if len(more_notes) > 200:
            lines.append(f"- ... and {len(more_notes) - 200} more (see report.json)")
        lines.append("")

    changes = report.get("changes") or {}
    lines.append("## Changes since the previous run")
    lines.append("")
    lines.append(f"- New datasets: {len(changes.get('new_datasets') or [])}")
    lines.append(f"- Datasets that disappeared: {len(changes.get('disappeared_datasets') or [])}")
    lines.append(f"- Superseded datasets (same source and area, same or later period): {len(changes.get('superseded_datasets') or [])}")
    lines.append(f"- Files with a new checksum: {len(changes.get('changed_files') or [])}")
    lines.append(f"- Datasets with a row-count change: {len(changes.get('row_changes') or [])}")
    lines.append(f"- Regressions: {len(changes.get('regressions') or [])}")
    for item in (changes.get("regressions") or [])[:50]:
        lines.append(f"  - `{item.get('dataset') or item.get('source')}`: {item.get('reason')}")
    lines.append("")
    nof_derivation = report.get("nof_derivation") or {}
    if nof_derivation:
        lines.append("## NHS Oversight Framework derivation")
        lines.append("")
        lines.append(f"- Status: {nof_derivation.get('status')}")
        lines.append(f"- Derived Metric_IDs: {', '.join(nof_derivation.get('derived_metrics') or []) or 'none'}")
        lines.append(f"- Derived rows: {_fmt(nof_derivation.get('derived_rows', 0))}")
        lines.append(f"- Compared rows: {_fmt(nof_derivation.get('compared', 0))}; matched: {_fmt(nof_derivation.get('matched', 0))}")
        lines.append(
            f"- Exact at published rounding: {_fmt(nof_derivation.get('exact_matches', 0))}; "
            f"within tolerance only: {_fmt(nof_derivation.get('within_tolerance_only', 0))}; "
            f"mismatches: {_fmt(nof_derivation.get('mismatches', 0))}"
        )
        rate = nof_derivation.get("match_rate")
        lines.append(f"- Match rate: {rate:.4%}" if isinstance(rate, (int, float)) else "- Match rate: n/a")
        lines.append(f"- Published Metric_IDs: {nof_derivation.get('published_metric_ids_total', 0)} total, {nof_derivation.get('published_metric_ids_derived', 0)} derived, {nof_derivation.get('published_metric_ids_unverified', 0)} unverified/not built")
        lines.append(f"- Atlas measures: {nof_derivation.get('atlas_measures_total', 0)} total, {nof_derivation.get('atlas_measures_derived', 0)} derived, {nof_derivation.get('atlas_measures_unverified', 0)} unverified/not built")
        if nof_derivation.get("error"):
            lines.append(f"- Error: {nof_derivation.get('error')}")
        lines.append("")
    nof_reference = report.get("nof_reference") or {}
    if nof_reference.get("method_manual_url") or nof_reference.get("reference_path"):
        lines.append("## NHS Oversight Framework reference")
        lines.append("")
        if nof_reference.get("reference_path"):
            lines.append(f"- Metric definitions: `{nof_reference.get('reference_path')}` ({nof_reference.get('metric_definitions_count', 0)} Metric_IDs)")
        if nof_reference.get("method_manual_url"):
            lines.append(f"- Methodology manual: {nof_reference.get('method_manual_url')}")
        lines.append("")
    lines.append("## How another repo reads this")
    lines.append("")
    lines.append("- Raw: `data/raw/` (original files, one folder per source and period, with `.source.json` sidecars).")
    lines.append("- Tidy: `data/tidy/` (Parquet zstd parts, partitioned by source and area).")
    lines.append("- Index: `data/manifest.json` (`raw_files`, `dataset_files`, rows, periods, source URLs, checksums, run date).")
    lines.append("- Raw index: `data/raw/index.json`. State: `data/state.json`. Report: `data/report.json` and `data/report.md`.")
    lines.append(f"- Tidy rows: {_fmt(report.get('rows', 0))}")
    lines.append("")
    return "\n".join(lines)
