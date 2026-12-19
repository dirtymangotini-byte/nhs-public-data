"""Command line entry point: one command runs the full collection."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from .core import PROJECT_ROOT, Collector, DatasetWriter, Options
from . import fad
from .http import sha256_bytes as sha256_file_bytes, utc_now
from .normalize import SCHEMA_COLUMNS
from .raw import publish_raw
from .report import build_manifest, build_state, compare_state, markdown_report
from .sources import bigfiles, cqc, fad_england, fad_open, nhs_digital, nhsbsa, nhse, nof, nof_inputs, ohid, ons, ukhsa
from .nof_derivation import derive_nof
from . import publish

SOURCE_ORDER = ("nhs-england", "cqc", "nhsbsa", "ons", "ukhsa", "ohid-fingertips", "nhs-digital", "nhs-oversight-framework", "nof-inputs", "fad-england", "fad-open")
ALL_REPORT_SOURCES = SOURCE_ORDER
BIGFILE_SOURCE = "fad-bigfiles"
VALID_SOURCES = SOURCE_ORDER + (BIGFILE_SOURCE,)


def _count_skipped_oversize(source_reports: list[dict[str, object]], files: list[dict[str, object]]) -> int:
    """Count files and resources left out by the file-size guard across all sources."""
    count = sum(1 for item in files if item.get("status") == "skipped_oversize")
    for report in source_reports:
        source = report.get("source")
        if source == "ons":
            for dataset in report.get("datasets") or []:
                if dataset.get("status") != "skipped":
                    continue
                dataset_files = dataset.get("files") or []
                if any(item.get("status") == "skipped_oversize" for item in dataset_files):
                    continue
                notes = dataset.get("notes") or []
                if any("over the file guard" in str(note) for note in notes):
                    count += 1
        elif source == "nhsbsa":
            for package in report.get("packages") or []:
                for item in package.get("skipped_resources") or []:
                    if "over the file guard" in str(item.get("reason") or ""):
                        count += 1
    return count


def _run_source(collector: Collector, source: str) -> dict[str, object]:
    if source == "nhs-england":
        return nhse.collect(collector)
    if source == "cqc":
        return cqc.collect(collector)
    if source == "nhsbsa":
        return nhsbsa.collect(collector)
    if source == "ons":
        return ons.collect(collector)
    if source == "ukhsa":
        return ukhsa.collect(collector)
    if source == "ohid-fingertips":
        return ohid.collect(collector)
    if source == "nhs-digital":
        return nhs_digital.collect(collector)
    if source == "nhs-oversight-framework":
        return nof.collect(collector)
    if source == "nof-inputs":
        return nof_inputs.collect(collector)
    if source == "fad-england":
        return fad_england.collect(collector)
    if source == "fad-open":
        return fad_open.collect(collector)
    if source == "fad-bigfiles":
        return bigfiles.collect(collector)
    raise ValueError(f"unknown source {source}")


def run(options: Options) -> dict[str, object]:
    started_at = utc_now()
    started = time.time()
    out_dir = Path(options.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    selected = options.sources or SOURCE_ORDER
    log = collector_print = lambda message: print(message, flush=True)

    state_path = out_dir / "state.json"
    previous_state: dict = {}
    if state_path.exists():
        try:
            previous_state = json.loads(state_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            previous_state = {}
    if options.sources:
        # A split job only owns its selected sources; other sources live in
        # sibling jobs and must not look like disappeared datasets here.
        allowed = set(selected)
        previous_state = dict(previous_state)
        previous_state["datasets"] = {
            key: value
            for key, value in (previous_state.get("datasets") or {}).items()
            if (str(value.get("source") or key.split("|", 1)[0]) in allowed)
        }
        previous_state["sources"] = {
            key: value
            for key, value in (previous_state.get("sources") or {}).items()
            if key in allowed
        }

    writer = None if options.dry_run else DatasetWriter(out_dir)
    collector = Collector(options, writer=writer, log=log)
    source_reports: list[dict[str, object]] = []
    collector.log(
        f"Starting collection: sources={','.join(selected)}, max_file_mb={options.max_file_mb}, "
        f"dry_run={options.dry_run}"
    )
    for source in selected:
        source_started = time.time()
        try:
            report = _run_source(collector, source)
        except Exception as error:  # noqa: BLE001 - one source must not stop the rest
            report = {
                "source": source,
                "status": "failed",
                "rows": 0,
                "error": f"{type(error).__name__}: {error}",
                "notes": ["Unexpected error; the other sources still ran."],
            }
            collector.log(f"{source}: FAILED {report['error']}")
        report["seconds"] = round(time.time() - source_started, 1)
        source_reports.append(report)

    dataset_files: list[dict[str, object]] = []
    if writer is not None:
        parts = writer.close()
        dataset_files = [
            {
                "path": "data/tidy/" + str(part["path"]),
                "source": part["source"],
                "area": part["area"],
                "rows": part["rows"],
                "bytes": part["bytes"],
                "sha256": part["sha256"],
            }
            for part in parts
        ]
        fingerprint = "\n".join(
            f"{item['path']}:{item['sha256']}" for item in sorted(dataset_files, key=lambda item: str(item["path"]))
        )
        dataset_sha256 = sha256_file_bytes(fingerprint.encode("utf-8")) if dataset_files else ""
        dataset_bytes = sum(int(item["bytes"]) for item in dataset_files)
    else:
        dataset_sha256 = ""
        dataset_bytes = 0

    raw_files: list[dict[str, object]] = []
    raw_summary: dict[str, object] = {}
    if not options.dry_run:
        raw_files, raw_summary = publish_raw(
            out_dir,
            collector.raw_entries(),
            full_max_bytes=int(options.raw_full_max_mb * 1024 * 1024),
            total_bytes=int(options.raw_total_mb * 1024 * 1024),
            sample_bytes=int(options.raw_sample_kb * 1024),
            sample_total_bytes=int(options.raw_sample_total_mb * 1024 * 1024),
        )

    nof_derivation: dict[str, object] | None = None
    if not options.dry_run and options.derive_nof and "nhs-oversight-framework" in selected:
        try:
            nof_derivation = derive_nof(out_dir, cache_dir=options.cache_dir).get("summary")  # type: ignore[union-attr]
        except Exception as error:  # noqa: BLE001 - derivation must not hide the collection
            nof_derivation = {
                "status": "failed",
                "error": f"{type(error).__name__}: {error}",
            }
            collector.log(f"nof derivation: FAILED {nof_derivation['error']}")

    datasets = list(collector.datasets.values())
    for report in source_reports:
        source = str(report.get("source"))
        report["datasets_recorded"] = sum(1 for stat in datasets if stat.source == source)
        report["row_cap"] = collector.source_caps.get(source)
        report["rows_capped"] = collector.capped_rows.get(source, 0)
    nhse_report = next((item for item in source_reports if item.get("source") == "nhs-england"), None)
    skipped_no_period = 0
    if nhse_report:
        for area in nhse_report.get("areas") or []:
            skipped_no_period += sum(
                1 for item in area.get("skipped_files") or [] if item.get("note") == "no published period"
            )
    run_date = utc_now()
    current_state = build_state(datasets, source_reports, updated_at=run_date)
    changes = compare_state(previous_state, current_state)

    # Summary and gap counts.
    gaps = Counter()
    for stat in datasets:
        for reason, count in stat.gaps.items():
            gaps[reason] += count
    files = []
    for report in source_reports:
        source = report.get("source")
        entries: list[dict[str, object]] = []
        if source == "nhs-england":
            for area in report.get("areas") or []:
                entries.extend(area.get("files") or [])
        elif source in ("cqc", "nhsbsa", "ons", "ukhsa", "ohid-fingertips", "nhs-digital", "nhs-oversight-framework", "nof-inputs", "fad-england", "fad-open", "fad-bigfiles"):
            if source == "nhsbsa":
                for package in report.get("packages") or []:
                    entries.extend(package.get("files") or [])
            elif source == "ons":
                for dataset in report.get("datasets") or []:
                    entries.extend(dataset.get("files") or [])
            else:
                entries.extend(report.get("files") or [])
        for item in entries:
            entry = dict(item)
            if not entry.get("source"):
                entry["source"] = source
            files.append(entry)
    file_statuses = Counter(str(item.get("status")) for item in files)
    files_failed = sum(1 for item in files if item.get("status") == "failed")
    files_skipped_oversize = _count_skipped_oversize(source_reports, files)
    summary = {
        "sources_total": len(source_reports),
        "sources_ok": sum(1 for item in source_reports if item.get("status") == "ok"),
        "sources_failed": sum(1 for item in source_reports if item.get("status") == "failed"),
        "sources_empty": sum(1 for item in source_reports if item.get("status") == "empty"),
        "sources_unsourceable": sum(
            1 for item in source_reports if item.get("status") == "unsourceable"
        ),
        "datasets_total": len(datasets),
        "datasets_ok": sum(1 for item in datasets if item.status == "ok" and item.rows > 0),
        "datasets_not_ok": sum(
            1 for item in datasets if not (item.status == "ok" and item.rows > 0)
        ),
        "files_total": len(files),
        "files_downloaded": collector.files_downloaded,
        "files_cached": collector.files_cached,
        "files_failed": files_failed,
        "files_blocked": sum(1 for item in files if item.get("blocked")),
        "files_empty": file_statuses.get("empty", 0),
        "files_skipped_oversize": files_skipped_oversize,
        "files_queued_bigfiles": file_statuses.get("queued_bigfiles", 0),
        "files_skipped_no_period": skipped_no_period,
        "requests_made": collector.fetcher.requests_made,
        "gaps_total": sum(gaps.values()),
        "gaps_top": [
            {"reason": reason, "count": count}
            for reason, count in gaps.most_common(15)
        ],
        "sources_capped": sum(1 for item in source_reports if int(item.get("rows_capped") or 0) > 0),
        "raw_files_total": raw_summary.get("raw_files_total", 0),
        "raw_originals": raw_summary.get("raw_originals", 0),
        "raw_samples": raw_summary.get("raw_samples", 0),
        "raw_metadata_only": raw_summary.get("raw_metadata_only", 0),
        "raw_committed_bytes": raw_summary.get("raw_committed_bytes", 0),
    }
    nof_source_report = next(
        (item for item in source_reports if item.get("source") == "nhs-oversight-framework"),
        None,
    )
    regressions = changes.get("regressions") or []
    report: dict[str, object] = {
        "run_started_at": started_at,
        "run_finished_at": utc_now(),
        "duration_seconds": round(time.time() - started, 1),
        "command": "python -m nhs_public_data collect",
        "dry_run": options.dry_run,
        "rows": collector.rows if not options.dry_run else 0,
        "schema": list(SCHEMA_COLUMNS),
        "dataset_path": "data/tidy",
        "raw_path": raw_summary.get("raw_path", "data/raw"),
        "dataset_sha256": dataset_sha256,
        "dataset_bytes": dataset_bytes,
        "dataset_files": dataset_files,
        "raw": raw_summary,
        "raw_files": raw_files,
        "summary": summary,
        "sources": source_reports,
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
        "changes": changes,
        "gaps": [
            {"source": stat.source, "area": stat.area, "dataset": stat.dataset, "period": stat.period, "gaps": stat.gaps}
            for stat in datasets
            if stat.gaps
        ],
        "nof_reference": {
            "reference_path": nof_source_report.get("reference_path") if nof_source_report else "",
            "method_manual_url": nof_source_report.get("method_manual_url") if nof_source_report else "",
            "metric_definitions_count": len(nof_source_report.get("metric_definitions") or []) if nof_source_report else 0,
        },
        "nof_derivation": nof_derivation or {},
        "files": [
            {
                "source": item.get("source"),
                "url": item.get("url"),
                "sha256": item.get("sha256"),
                "status": item.get("status"),
                "rows": item.get("rows", 0),
                "note": item.get("note") or item.get("error") or "",
            }
            for item in files
        ],
        "exit_code": 2 if regressions else 0,
    }

    fad_coverage: dict[str, object] | None = None
    if not options.dry_run:
        fad_coverage = fad.write_coverage(
            out_dir / "reference" / "facts_and_dimensions_catalogue.json",
            out_dir / "reference" / "facts_and_dimensions_coverage.json",
            report,
        )
        if fad_coverage is not None:
            report["fad_coverage"] = fad_coverage.get("summary") or {}

    if not options.dry_run:
        manifest = build_manifest(
            run_date=run_date,
            dataset_path="data/tidy",
            dataset_sha256=dataset_sha256,
            dataset_bytes=dataset_bytes,
            dataset_files=dataset_files,
            rows=collector.rows,
            datasets=datasets,
            source_reports=source_reports,
            raw_files=raw_files,
            raw_summary=raw_summary,
        )
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        state_path.write_text(json.dumps(current_state, indent=2), encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    report_md = markdown_report(report)
    if fad_coverage is not None:
        report_md += fad.coverage_markdown(fad_coverage)
    (out_dir / "report.md").write_text(report_md, encoding="utf-8")

    collector.log(
        f"Finished in {report['duration_seconds']}s: {collector.rows:,} rows, "
        f"{len(datasets)} datasets, {summary['files_downloaded']} downloaded, "
        f"{summary['files_cached']} from cache, {len(regressions)} regression(s)"
    )
    for regression in regressions:
        collector.log(
            f"REGRESSION: {regression.get('dataset') or regression.get('source')}: {regression.get('reason')}"
        )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m nhs_public_data",
        description="Collect public NHS and health data into one tidy dataset with source links.",
    )
    subparsers = parser.add_subparsers(dest="command")
    for name in ("collect", "run"):
        sub = subparsers.add_parser(name, help="run the collection (default)")
        sub.add_argument("--out-dir", default=str(PROJECT_ROOT / "data"), help="output folder")
        sub.add_argument("--cache-dir", default=str(PROJECT_ROOT / ".cache" / "downloads"), help="download cache folder")
        sub.add_argument("--max-file-mb", type=float, default=300.0, help="skip files above this size and report them (0 = no guard)")
        sub.add_argument("--refresh", action="store_true", help="ignore the cache and fetch every file again")
        sub.add_argument("--no-revalidate", action="store_true", help="trust cached URLs without a conditional GET")
        sub.add_argument("--delay", type=float, default=0.5, help="seconds between HTTP requests")
        sub.add_argument("--timeout", type=int, default=60, help="HTTP timeout in seconds")
        sub.add_argument("--attempts", type=int, default=4, help="HTTP attempts per request")
        sub.add_argument("--sources", default=None, help="comma-separated subset: nhs-england,cqc,nhsbsa,ons,ukhsa,ohid-fingertips,nhs-digital,nhs-oversight-framework,nof-inputs,fad-england,fad-open,fad-bigfiles")
        sub.add_argument("--area-filter", default=None, help="only NHS England areas whose slug contains this text")
        sub.add_argument("--source-row-cap", action="append", default=None, metavar="SOURCE=ROWS", help="override a per-source row cap; repeat for more sources")
        sub.add_argument("--nhs-digital-max-file-mb", type=float, default=1024.0, help="file-size guard for NHS Digital downloads in MB (default 1024; 0 = no guard)")
        sub.add_argument("--no-nhs-digital-http-fallback", dest="nhs_digital_http_fallback", action="store_false", default=True, help="do not fall back to plain HTTP streaming for a failed NHS Digital file download")
        sub.add_argument("--raw-full-mb", type=float, default=1.0, help="commit raw files up to this size in full")
        sub.add_argument("--raw-total-mb", type=float, default=24.0, help="total budget for full raw files")
        sub.add_argument("--raw-sample-kb", type=int, default=32, help="prefix sample size for larger raw files")
        sub.add_argument("--raw-sample-total-mb", type=float, default=12.0, help="total budget for raw samples")
        sub.add_argument("--dry-run", action="store_true", help="discover only; do not write the dataset or state")
        sub.add_argument(
            "--derive-nof",
            action="store_true",
            help="run the manual NOF derivation/comparison after collection (off by default; scheduled workflows do not use it)",
        )

    merge_runs = subparsers.add_parser("merge-runs", help="merge parallel job outputs into one snapshot")
    merge_runs.add_argument("--out-dir", default=str(PROJECT_ROOT / "data"), help="output folder")
    merge_runs.add_argument("--main", required=True, help="main job output folder")
    merge_runs.add_argument("--extra", action="append", default=[], help="extra job output folder; repeat for more")
    merge_runs.add_argument("--existing", default=None, help="existing snapshot folder holding big-file parts and bundle")

    merge_big = subparsers.add_parser("merge-bigfiles", help="merge big-file chunk outputs into the snapshot")
    merge_big.add_argument("--out-dir", default=str(PROJECT_ROOT / "data"), help="output folder")
    merge_big.add_argument("--chunk", action="append", default=[], help="chunk output folder; repeat for each chunk")

    rebuild = subparsers.add_parser("rebuild", help="rebuild combined outputs from base outputs and the big-file bundle")
    rebuild.add_argument("--out-dir", default=str(PROJECT_ROOT / "data"), help="output folder")
    rebuild.add_argument("--base-dir", default=None, help="base output folder (default: OUT_DIR/base)")

    chunk_parser = subparsers.add_parser("bigfiles", help="run one chunk of the big-file queue")
    chunk_parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "data-big"), help="output folder for this chunk")
    chunk_parser.add_argument("--cache-dir", default=str(PROJECT_ROOT / ".cache" / "downloads"), help="download cache folder")
    chunk_parser.add_argument("--queue", default=None, help="queue JSON path (default: data/bigfiles_queue.json or static queue)")
    chunk_parser.add_argument("--chunk-index", type=int, default=0, help="zero-based chunk index")
    chunk_parser.add_argument("--chunk-total", type=int, default=1, help="number of chunks")
    chunk_parser.add_argument("--max-file-mb", type=float, default=0.0, help="file guard in MB; 0 = no guard (default for big files)")
    chunk_parser.add_argument("--delay", type=float, default=0.5, help="seconds between HTTP requests")
    chunk_parser.add_argument("--timeout", type=int, default=120, help="HTTP timeout in seconds")
    chunk_parser.add_argument("--attempts", type=int, default=4, help="HTTP attempts per request")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-"):
        argv = ["collect", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "merge-runs":
        publish.merge_runs(
            Path(args.out_dir),
            Path(args.main),
            [Path(item) for item in args.extra],
            Path(args.existing) if args.existing else None,
        )
        return 0
    if args.command == "merge-bigfiles":
        publish.merge_bigfiles_chunks(Path(args.out_dir), [Path(item) for item in args.chunk])
        return 0
    if args.command == "rebuild":
        publish.rebuild_combined(Path(args.out_dir), Path(args.base_dir) if args.base_dir else None)
        return 0
    if args.command == "bigfiles":
        options = Options(
            out_dir=Path(args.out_dir),
            cache_dir=Path(args.cache_dir),
            max_file_mb=args.max_file_mb,
            delay=args.delay,
            timeout=args.timeout,
            attempts=args.attempts,
        )
        publish.run_bigfile_chunk(
            options,
            queue_path=Path(args.queue) if args.queue else None,
            chunk_index=args.chunk_index,
            chunk_total=args.chunk_total,
        )
        return 0
    sources = None
    if args.sources:
        sources = tuple(item.strip() for item in args.sources.split(",") if item.strip())
        unknown = [item for item in sources if item not in VALID_SOURCES]
        if unknown:
            parser.error(f"unknown source(s): {', '.join(unknown)}")
    source_row_caps: dict[str, int] = {}
    for item in args.source_row_cap or []:
        if "=" not in item:
            parser.error(f"--source-row-cap must be SOURCE=ROWS, got {item!r}")
        source, value = item.split("=", 1)
        try:
            source_row_caps[source.strip()] = int(value)
        except ValueError:
            parser.error(f"--source-row-cap rows must be an integer, got {value!r}")
    options = Options(
        out_dir=Path(args.out_dir),
        cache_dir=Path(args.cache_dir),
        max_file_mb=args.max_file_mb,
        refresh=args.refresh,
        revalidate=not args.no_revalidate,
        delay=args.delay,
        timeout=args.timeout,
        attempts=args.attempts,
        dry_run=args.dry_run,
        sources=sources,
        area_filter=args.area_filter,
        source_row_caps=source_row_caps or None,
        nhs_digital_max_file_mb=args.nhs_digital_max_file_mb,
        nhs_digital_http_fallback=args.nhs_digital_http_fallback,
        raw_full_max_mb=args.raw_full_mb,
        raw_total_mb=args.raw_total_mb,
        raw_sample_kb=args.raw_sample_kb,
        raw_sample_total_mb=args.raw_sample_total_mb,
    )
    report = run(options)
    return int(report.get("exit_code") or 0)


if __name__ == "__main__":
    raise SystemExit(main())
