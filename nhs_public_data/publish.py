"""Merge collection outputs from parallel jobs and rebuild combined outputs.

The daily workflow runs the main collection and the open-source collection in
parallel jobs.  The big-file workflow runs its chunks in parallel and a merge
job joins them.  This module combines their tidy parts, reports, manifests,
states, raw samples and F&D coverage into the one committed snapshot.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from . import fad
from .core import Collector, DatasetWriter, Options, PROJECT_ROOT
from .http import utc_now
from .raw import publish_raw
from .report import build_state, markdown_report
from .sources import bigfiles

BIG_SOURCE = "fad-bigfiles"


def _load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1), encoding="utf-8")


def _normalise_raw_path(value: object, root_name: str) -> str:
    text = str(value or "")
    if not text:
        return ""
    if text.startswith("data/raw/"):
        return text
    marker = "/raw/"
    if marker in text:
        return "data/raw/" + text.split(marker, 1)[1]
    if text.startswith("raw/"):
        return "data/" + text
    if text.startswith("/"):
        return text
    return text


def _normalise_raw_entries(entries: list[dict[str, object]], root_name: str) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for entry in entries or []:
        item = dict(entry)
        item["raw_path"] = _normalise_raw_path(item.get("raw_path"), root_name)
        item["metadata_path"] = _normalise_raw_path(item.get("metadata_path"), root_name)
        out.append(item)
    return out


def _raw_summary(raw_files: list[dict[str, object]], policy: dict[str, object] | None = None) -> dict[str, object]:
    fingerprint = "\n".join(
        f"{item.get('raw_path')}:{item.get('published_sha256')}"
        for item in raw_files
        if item.get("raw_path")
    )
    summary: dict[str, object] = {
        "raw_path": "data/raw",
        "raw_index_path": "data/raw/index.json",
        "raw_files_total": len(raw_files),
        "raw_originals": sum(1 for item in raw_files if item.get("kind") == "original"),
        "raw_samples": sum(1 for item in raw_files if item.get("kind") == "sample"),
        "raw_metadata_only": sum(1 for item in raw_files if item.get("kind") == "metadata_only"),
        "raw_committed_bytes": sum(int(item.get("published_bytes") or 0) for item in raw_files),
        "raw_sha256": hashlib.sha256(fingerprint.encode("utf-8")).hexdigest() if fingerprint else "",
    }
    if policy:
        summary["policy"] = policy
    return summary


def _dataset_files_summary(dataset_files: list[dict[str, object]]) -> tuple[int, str]:
    total = sum(int(item.get("bytes") or 0) for item in dataset_files)
    fingerprint = "\n".join(
        f"{item.get('path')}:{item.get('sha256')}"
        for item in sorted(dataset_files, key=lambda item: str(item.get("path") or ""))
    )
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest() if dataset_files else ""
    return total, digest


def _recompute_summary(report: dict[str, object], datasets: list[dict[str, object]], raw_summary: dict[str, object]) -> dict[str, object]:
    sources = [item for item in (report.get("sources") or []) if isinstance(item, dict)]
    files = [item for item in (report.get("files") or []) if isinstance(item, dict)]
    gaps = [item for item in (report.get("gaps") or []) if isinstance(item, dict)]
    old = dict(report.get("summary") or {})
    statuses = Counter(str(item.get("status") or "") for item in files)
    gap_counter: Counter[str] = Counter()
    for item in gaps:
        for reason, count in (item.get("gaps") or {}).items():
            gap_counter[str(reason)] += int(count or 0)
    rows = int(report.get("rows") or 0)
    summary = {
        "sources_total": len(sources),
        "sources_ok": sum(1 for item in sources if item.get("status") == "ok"),
        "sources_failed": sum(1 for item in sources if item.get("status") == "failed"),
        "sources_empty": sum(1 for item in sources if item.get("status") == "empty"),
        "sources_unsourceable": sum(1 for item in sources if item.get("status") == "unsourceable"),
        "datasets_total": len(datasets),
        "datasets_ok": sum(1 for item in datasets if item.get("status") == "ok" and int(item.get("rows") or 0) > 0),
        "datasets_not_ok": sum(1 for item in datasets if not (item.get("status") == "ok" and int(item.get("rows") or 0) > 0)),
        "files_total": len(files),
        "files_downloaded": int(old.get("files_downloaded") or 0),
        "files_cached": int(old.get("files_cached") or 0),
        "files_failed": sum(1 for item in files if item.get("status") == "failed"),
        "files_blocked": sum(1 for item in files if item.get("blocked")),
        "files_empty": statuses.get("empty", 0),
        "files_skipped_oversize": statuses.get("skipped_oversize", 0),
        "files_skipped_no_period": int(old.get("files_skipped_no_period") or 0),
        "files_queued_bigfiles": statuses.get("queued_bigfiles", 0),
        "requests_made": int(old.get("requests_made") or 0),
        "gaps_total": sum(gap_counter.values()),
        "gaps_top": [{"reason": reason, "count": count} for reason, count in gap_counter.most_common(15)],
        "sources_capped": sum(
            1 for item in sources if int(item.get("rows_capped") or 0) > 0
        ),
        "raw_files_total": raw_summary.get("raw_files_total", 0),
        "raw_originals": raw_summary.get("raw_originals", 0),
        "raw_samples": raw_summary.get("raw_samples", 0),
        "raw_metadata_only": raw_summary.get("raw_metadata_only", 0),
        "raw_committed_bytes": raw_summary.get("raw_committed_bytes", 0),
    }
    return summary


def _manifest_sources(source_reports: list[dict[str, object]], datasets: list[dict[str, object]]) -> dict[str, object]:
    sources: dict[str, object] = {}
    for report in source_reports:
        source = str(report.get("source"))
        entries = [item for item in datasets if item.get("source") == source]
        periods = sorted({str(item.get("period") or "") for item in entries if item.get("period")})
        urls = sorted({str(url) for item in entries for url in (item.get("source_urls") or []) if url})
        record: dict[str, object] = {
            "status": report.get("status"),
            "rows": report.get("rows", 0),
            "datasets": len(entries),
            "periods": periods,
            "source_urls": urls,
            "notes": report.get("notes") or [],
        }
        if report.get("error"):
            record["error"] = report.get("error")
        if report.get("license"):
            record["license"] = report.get("license")
        if report.get("method"):
            record["method"] = report.get("method")
        if report.get("update_rhythm"):
            record["update_rhythm"] = report.get("update_rhythm")
        sources[source] = record
    return sources


def _state_sources(source_reports: list[dict[str, object]], datasets_by_key: dict[str, object]) -> dict[str, object]:
    sources: dict[str, object] = {}
    for report in source_reports:
        source = str(report.get("source"))
        sources[source] = {
            "status": report.get("status"),
            "rows": report.get("rows", 0),
            "datasets": sum(
                1 for meta in datasets_by_key.values()
                if isinstance(meta, dict) and meta.get("source") == source
            ),
        }
    return sources


def _merge_changes(
    reports: list[dict[str, object]],
    state_datasets: dict[str, object] | None = None,
    sources: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    merged: dict[str, object] = {
        "new_datasets": [],
        "disappeared_datasets": [],
        "superseded_datasets": [],
        "changed_files": [],
        "row_changes": [],
        "status_changes": [],
        "regressions": [],
        "previous_run_present": False,
    }
    for report in reports:
        changes = report.get("changes") or {}
        if changes.get("previous_run_present"):
            merged["previous_run_present"] = True
        for key in ("new_datasets", "disappeared_datasets", "superseded_datasets", "changed_files", "row_changes", "status_changes", "regressions"):
            current = merged[key]
            assert isinstance(current, list)
            for item in changes.get(key) or []:
                if item not in current:
                    current.append(item)
    # Split jobs compare their shard against the whole previous state, so a
    # dataset owned by a sibling shard looks disappeared or regressed there.
    # Keep only changes that still hold in the combined state.
    datasets = state_datasets or {}
    ok_sources = {
        str(item.get("source"))
        for item in (sources or [])
        if isinstance(item, dict) and item.get("status") in ("ok", "unsourceable")
    }
    ok_keys = {
        key
        for key, value in datasets.items()
        if isinstance(value, dict)
        and value.get("status") == "ok"
        and int(value.get("rows") or 0) > 0
    }
    disappeared = merged["disappeared_datasets"]
    assert isinstance(disappeared, list)
    merged["disappeared_datasets"] = [key for key in disappeared if key not in datasets]
    superseded = merged["superseded_datasets"]
    assert isinstance(superseded, list)
    merged["superseded_datasets"] = [
        item for item in superseded
        if not (isinstance(item, dict) and item.get("dataset") in datasets)
    ]
    regressions = merged["regressions"]
    assert isinstance(regressions, list)
    merged["regressions"] = [
        item for item in regressions
        if not (
            isinstance(item, dict)
            and (
                item.get("dataset") in ok_keys
                or ("source" in item and str(item.get("source")) in ok_sources)
            )
        )
    ]
    return merged


def _combine_base(
    outputs: list[tuple[str, dict[str, object], dict[str, object], dict[str, object]]],
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    """Combine main and extra reports/manifests/states before big files."""
    reports = [item[1] for item in outputs]
    manifests = [item[2] for item in outputs]
    states = [item[3] for item in outputs]
    main_report, main_manifest, main_state = reports[0], manifests[0], states[0]

    report = copy.deepcopy(main_report)
    sources: list[dict[str, object]] = []
    files: list[dict[str, object]] = []
    gaps: list[dict[str, object]] = []
    raw_files: list[dict[str, object]] = []
    datasets: list[dict[str, object]] = []
    dataset_files: list[dict[str, object]] = []
    state_datasets: dict[str, object] = {}
    rows = 0
    policy = ((main_report.get("raw") or {}).get("policy")) if isinstance(main_report.get("raw"), dict) else None
    for root_name, item_report, item_manifest, item_state in outputs:
        sources.extend(item_report.get("sources") or [])
        files.extend(item_report.get("files") or [])
        gaps.extend(item_report.get("gaps") or [])
        raw_files.extend(_normalise_raw_entries(item_report.get("raw_files") or [], root_name))
        datasets.extend(item_manifest.get("datasets") or [])
        dataset_files.extend(item_manifest.get("dataset_files") or [])
        state_datasets.update(item_state.get("datasets") or {})
        rows += int(item_report.get("rows") or 0)
        if not policy and isinstance(item_report.get("raw"), dict):
            policy = item_report["raw"].get("policy")
    # Merge shards of the same page source (for example the split GOV.UK job)
    # back into one source report.
    merged_sources: list[dict[str, object]] = []
    by_source: dict[str, dict[str, object]] = {}
    for item in sources:
        if not isinstance(item, dict):
            continue
        name = str(item.get("source") or "")
        if name in ("fad-england", "fad-open") and name in by_source:
            target = by_source[name]
            for key in ("pages", "files", "queued_bigfiles", "skipped_oversize", "notes"):
                target[key] = list(target.get(key) or []) + list(item.get(key) or [])
            for key in ("rows", "pages_ok", "pages_empty", "pages_failed", "pages_total", "files_total", "queued_bigfiles_total"):
                target[key] = int(target.get(key) or 0) + int(item.get(key) or 0)
            if target.get("status") != "ok" and item.get("status") == "ok":
                target["status"] = "ok"
            if item.get("error"):
                target["errors"] = list(target.get("errors") or []) + [item.get("error")]
            continue
        copy_item = copy.deepcopy(item)
        merged_sources.append(copy_item)
        if name:
            by_source[name] = copy_item
    sources = merged_sources
    raw_summary = _raw_summary(raw_files, policy)
    report["sources"] = sources
    report["files"] = files
    report["gaps"] = gaps
    report["raw_files"] = raw_files
    report["raw"] = raw_summary
    report["rows"] = rows
    report["changes"] = _merge_changes(reports, state_datasets, sources)
    report["summary"] = _recompute_summary(report, datasets, raw_summary)
    # Keep source-specific summary fields from the main run that were overridden.
    report["summary"]["files_downloaded"] = sum(
        int((item.get("summary") or {}).get("files_downloaded") or 0) for item in reports
    )
    report["summary"]["files_cached"] = sum(
        int((item.get("summary") or {}).get("files_cached") or 0) for item in reports
    )
    report["summary"]["requests_made"] = sum(
        int((item.get("summary") or {}).get("requests_made") or 0) for item in reports
    )

    manifest = copy.deepcopy(main_manifest)
    total_bytes, digest = _dataset_files_summary(dataset_files)
    manifest["datasets"] = datasets
    manifest["dataset_files"] = dataset_files
    manifest["dataset_file_count"] = len(dataset_files)
    manifest["dataset_bytes"] = total_bytes
    manifest["dataset_sha256"] = digest
    manifest["raw_files"] = raw_files
    manifest["raw_file_count"] = len(raw_files)
    manifest["raw_summary"] = raw_summary
    manifest["rows"] = rows
    manifest["sources"] = _manifest_sources(sources, datasets)
    manifest["source_count"] = len(sources)
    manifest["periods"] = sorted({str(item.get("period") or "") for item in datasets if item.get("period")})
    manifest["run_date"] = main_manifest.get("run_date") or utc_now()
    manifest["unsourceable"] = [
        {
            "source": item.get("source"),
            "url": item.get("url"),
            "error": item.get("error"),
            "notes": item.get("notes") or [],
        }
        for item in sources
        if item.get("status") in ("unsourceable", "reachable_not_collected")
    ]

    state = copy.deepcopy(main_state)
    state["updated_at"] = main_state.get("updated_at") or utc_now()
    state["datasets"] = state_datasets
    state["sources"] = _state_sources(sources, state_datasets)
    return report, manifest, state


def _combine_with_bundle(
    base_report: dict[str, object],
    base_manifest: dict[str, object],
    base_state: dict[str, object],
    bundle: dict[str, object] | None,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    report = copy.deepcopy(base_report)
    manifest = copy.deepcopy(base_manifest)
    state = copy.deepcopy(base_state)
    sources = list(report.get("sources") or [])
    files = list(report.get("files") or [])
    gaps = list(report.get("gaps") or [])
    raw_files = list(report.get("raw_files") or [])
    datasets = list(manifest.get("datasets") or [])
    superseded_datasets = list(manifest.get("superseded_datasets") or [])
    dataset_files = list(manifest.get("dataset_files") or [])
    state_datasets = dict(state.get("datasets") or {})
    rows = int(report.get("rows") or 0)
    if bundle:
        bundle_report = bundle.get("report") or {}
        sources.extend(bundle_report.get("source_reports") or [])
        files.extend(bundle_report.get("files") or [])
        gaps.extend(bundle_report.get("gaps") or [])
        raw_files.extend(bundle.get("raw_files") or [])
        datasets.extend(bundle.get("datasets") or [])
        superseded_datasets.extend(bundle.get("superseded_datasets") or [])
        dataset_files.extend(bundle.get("dataset_files") or [])
        state_datasets.update(((bundle.get("state") or {}).get("datasets")) or {})
        rows += int(bundle.get("rows") or 0)
    for item in datasets:
        if int(item.get("rows") or 0) == 0 and item.get("status") == "ok":
            item["status"] = "empty"
    policy = None
    raw_obj = report.get("raw")
    if isinstance(raw_obj, dict):
        policy = raw_obj.get("policy")
    raw_summary = _raw_summary(raw_files, policy)
    report["sources"] = sources
    report["files"] = files
    report["gaps"] = gaps
    report["raw_files"] = raw_files
    report["raw"] = raw_summary
    report["rows"] = rows
    report["summary"] = _recompute_summary(report, datasets, raw_summary)
    total_bytes, digest = _dataset_files_summary(dataset_files)
    report["dataset_bytes"] = total_bytes
    report["dataset_sha256"] = digest
    report["dataset_files"] = dataset_files

    manifest["datasets"] = datasets
    manifest["dataset_files"] = dataset_files
    manifest["dataset_file_count"] = len(dataset_files)
    manifest["dataset_bytes"] = total_bytes
    manifest["dataset_sha256"] = digest
    manifest["raw_files"] = raw_files
    manifest["raw_file_count"] = len(raw_files)
    manifest["raw_summary"] = raw_summary
    manifest["rows"] = rows
    manifest["sources"] = _manifest_sources(sources, datasets)
    manifest["source_count"] = len(sources)
    manifest["periods"] = sorted(
        {str(item.get("period") or "") for item in [*datasets, *superseded_datasets] if item.get("period")}
    )
    if superseded_datasets:
        manifest["superseded_datasets"] = superseded_datasets
        manifest["superseded_dataset_count"] = len(superseded_datasets)
        manifest["superseded_dataset_rows"] = sum(
            int(item.get("rows") or 0) for item in superseded_datasets
        )
        by_source: dict[str, list[int]] = {}
        for item in superseded_datasets:
            source = str(item.get("source") or "")
            rec = by_source.setdefault(source, [0, 0])
            rec[0] += 1
            rec[1] += int(item.get("rows") or 0)
        for source, rec in (manifest.get("sources") or {}).items():
            if isinstance(rec, dict) and source in by_source:
                rec["superseded_datasets"] = by_source[source][0]
                rec["superseded_rows"] = by_source[source][1]
    else:
        manifest.pop("superseded_datasets", None)
        manifest.pop("superseded_dataset_count", None)
        manifest.pop("superseded_dataset_rows", None)
    manifest["unsourceable"] = [
        {
            "source": item.get("source"),
            "url": item.get("url"),
            "error": item.get("error"),
            "notes": item.get("notes") or [],
        }
        for item in sources
        if item.get("status") in ("unsourceable", "reachable_not_collected")
    ]

    state["datasets"] = state_datasets
    state["sources"] = _state_sources(sources, state_datasets)
    return report, manifest, state


def _write_outputs(
    out_dir: Path,
    base_triple: tuple[dict[str, object], dict[str, object], dict[str, object]],
    bundle: dict[str, object] | None,
) -> None:
    report, manifest, state = _combine_with_bundle(*base_triple, bundle)
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    raw_index = {
        "generated_at": utc_now(),
        "summary": report.get("raw") or {},
        "files": report.get("raw_files") or [],
    }
    _write_json(out_dir / "raw" / "index.json", raw_index)

    coverage = fad.write_coverage(
        out_dir / "reference" / "facts_and_dimensions_catalogue.json",
        out_dir / "reference" / "facts_and_dimensions_coverage.json",
        report,
    )
    if coverage is not None:
        report["fad_coverage"] = coverage.get("summary") or {}
    _write_json(out_dir / "report.json", report)
    report_md = markdown_report(report)
    if coverage is not None:
        report_md += fad.coverage_markdown(coverage)
    (out_dir / "report.md").write_text(report_md, encoding="utf-8")
    _write_json(out_dir / "manifest.json", manifest)
    _write_json(out_dir / "state.json", state)


def _load_output(root: Path) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    report = _load_json(root / "report.json", {}) or {}
    manifest = _load_json(root / "manifest.json", {}) or {}
    state = _load_json(root / "state.json", {}) or {}
    return report, manifest, state


def _copy_tree_contents(source: Path, target: Path) -> None:
    if not source.exists():
        return
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        destination = target / item.name
        if item.is_dir():
            shutil.copytree(item, destination, dirs_exist_ok=True)
        else:
            shutil.copy2(item, destination)


def merge_runs(
    out_dir: Path,
    main_dir: Path,
    extra_dirs: list[Path],
    existing_dir: Path | None = None,
) -> None:
    """Combine the main job and open-source job artifacts into one snapshot."""
    out_dir = Path(out_dir)
    existing_dir = Path(existing_dir) if existing_dir else out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    roots = [Path(main_dir), *[Path(item) for item in extra_dirs]]
    outputs: list[tuple[str, dict[str, object], dict[str, object], dict[str, object]]] = []
    for root in roots:
        report, manifest, state = _load_output(root)
        outputs.append((root.name, report, manifest, state))
    bundle = _load_json(existing_dir / "bigfiles_bundle.json", {}) or None
    if not isinstance(bundle, dict) or not bundle:
        bundle = None

    # Tidy: main + extras + any existing big-file parts.
    tidy_tmp = out_dir / ".tidy.merge"
    if tidy_tmp.exists():
        shutil.rmtree(tidy_tmp)
    tidy_tmp.mkdir(parents=True, exist_ok=True)
    for root in roots:
        _copy_tree_contents(root / "tidy", tidy_tmp)
    big_parts = existing_dir / "tidy" / f"source={BIG_SOURCE}"
    if big_parts.exists():
        shutil.copytree(big_parts, tidy_tmp / f"source={BIG_SOURCE}", dirs_exist_ok=True)
    if (out_dir / "tidy").exists():
        shutil.rmtree(out_dir / "tidy")
    tidy_tmp.replace(out_dir / "tidy")

    # Raw samples: main + extras + existing big-file source folder.
    raw_tmp = out_dir / ".raw.merge"
    if raw_tmp.exists():
        shutil.rmtree(raw_tmp)
    raw_tmp.mkdir(parents=True, exist_ok=True)
    # Curated NOF inputs live under data/raw/nof-inputs and are not part of
    # the collected run artifacts; preserve them in the merged snapshot.
    existing_nof_raw = existing_dir / "raw" / "nof-inputs"
    if existing_nof_raw.exists():
        shutil.copytree(existing_nof_raw, raw_tmp / "nof-inputs", dirs_exist_ok=True)
    for root in roots:
        _copy_tree_contents(root / "raw", raw_tmp)
    existing_big_raw = existing_dir / "raw" / BIG_SOURCE
    if existing_big_raw.exists():
        shutil.copytree(existing_big_raw, raw_tmp / BIG_SOURCE, dirs_exist_ok=True)
    if (out_dir / "raw").exists():
        shutil.rmtree(out_dir / "raw")
    raw_tmp.replace(out_dir / "raw")

    base = _combine_base(outputs)
    base_dir = out_dir / "base"
    _write_json(base_dir / "report.json", base[0])
    _write_json(base_dir / "manifest.json", base[1])
    _write_json(base_dir / "state.json", base[2])

    # Build the queue for the big-file workflow: static known files plus any
    # newly routed files from this run.  Remove files already held by the
    # existing big-file bundle.
    existing_queue = _load_json(existing_dir / "bigfiles_queue.json", {}) or {}
    static_queue = _load_json(PROJECT_ROOT / "nhs_public_data" / "fad_bigfiles.json", {}) or {}
    queue_by_url: dict[str, dict[str, object]] = {}
    for source_queue in (static_queue, existing_queue):
        for item in source_queue.get("files") or []:
            if isinstance(item, dict) and item.get("url"):
                queue_by_url[str(item["url"])] = dict(item)
    for item in base[0].get("sources") or []:
        if not isinstance(item, dict):
            continue
        for queued in item.get("queued_bigfiles") or []:
            if isinstance(queued, dict) and queued.get("url"):
                prior = queue_by_url.get(str(queued["url"]), {})
                merged_item = {**prior, **queued}
                queue_by_url[str(queued["url"])] = merged_item
    completed: set[str] = set()
    if bundle:
        for item in bundle.get("report", {}).get("files", []) if isinstance(bundle.get("report"), dict) else []:
            if isinstance(item, dict) and item.get("status") in ("ok", "partial") and item.get("url"):
                completed.add(str(item["url"]))
    queue_files = [item for url, item in queue_by_url.items() if url not in completed]
    _write_json(
        out_dir / "bigfiles_queue.json",
        {
            "version": 1,
            "note": "Big files queued for the scheduled big-file workflow; one entry per file with URL, size and origin metadata.",
            "files": queue_files,
        },
    )

    _write_outputs(out_dir, base, bundle)


def rebuild_combined(out_dir: Path, base_dir: Path | None = None) -> None:
    """Rebuild combined outputs from the stored base run plus the big-file bundle."""
    out_dir = Path(out_dir)
    base_dir = Path(base_dir) if base_dir else out_dir / "base"
    base_report = _load_json(base_dir / "report.json", {}) or {}
    base_manifest = _load_json(base_dir / "manifest.json", {}) or {}
    base_state = _load_json(base_dir / "state.json", {}) or {}
    if not base_report:
        raise RuntimeError(f"base report not found under {base_dir}")
    bundle = _load_json(out_dir / "bigfiles_bundle.json", {}) or None
    if not isinstance(bundle, dict) or not bundle:
        bundle = None
    _write_outputs(out_dir, (base_report, base_manifest, base_state), bundle)


def merge_bigfiles_chunks(out_dir: Path, chunk_dirs: list[Path]) -> None:
    """Merge parallel big-file chunk outputs into a bundle and refresh outputs."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tidy_big = out_dir / "tidy" / f"source={BIG_SOURCE}"
    tidy_big.mkdir(parents=True, exist_ok=True)

    old = _load_json(out_dir / "bigfiles_bundle.json", {}) or {}
    old_report = old.get("report") if isinstance(old, dict) else {}
    if not isinstance(old_report, dict):
        old_report = {}
    source_reports: list[dict[str, object]] = []
    files: list[dict[str, object]] = list(old_report.get("files") or [])
    gaps: list[dict[str, object]] = list(old_report.get("gaps") or [])
    datasets: list[dict[str, object]] = list(old.get("datasets") or []) if isinstance(old, dict) else []
    old_dataset_files = list(old.get("dataset_files") or []) if isinstance(old, dict) else []
    dataset_files_by_path: dict[str, dict[str, object]] = {}
    for position, item in enumerate(old_dataset_files):
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "") or f"__entry_{position}"
        dataset_files_by_path[path] = dict(item)
    dataset_files: list[dict[str, object]] = list(dataset_files_by_path.values())
    raw_files: list[dict[str, object]] = list(old.get("raw_files") or []) if isinstance(old, dict) else []
    state_datasets: dict[str, object] = dict(((old.get("state") or {}).get("datasets")) or {}) if isinstance(old, dict) else {}
    rows = sum(int(item.get("rows") or 0) for item in dataset_files)
    old_chunks: list[dict[str, object]] = list(old_report.get("chunks") or [])
    used_paths: set[str] = set()
    inner_prefix = f"data/tidy/source={BIG_SOURCE}/"
    for item in dataset_files:
        path = str(item.get("path") or "")
        if path.startswith(inner_prefix):
            used_paths.add(path[len(inner_prefix):])

    def unique_relative(relative: Path) -> str:
        text = relative.as_posix()
        if text not in used_paths:
            used_paths.add(text)
            return text
        n = 1
        while True:
            candidate = relative.with_name(f"{relative.stem}-n{n}{relative.suffix}").as_posix()
            if candidate not in used_paths:
                used_paths.add(candidate)
                return candidate
            n += 1

    new_chunks: list[dict[str, object]] = []
    for chunk_index, chunk_dir in enumerate([Path(item) for item in chunk_dirs]):
        chunk_dir = Path(chunk_dir)
        payload = _load_json(chunk_dir / "chunk.json")
        if not isinstance(payload, dict):
            continue
        report = payload.get("source_report") if isinstance(payload.get("source_report"), dict) else {}
        if report:
            source_reports.append(report)
            files.extend(report.get("files") or [])
        datasets.extend(payload.get("datasets") or [])
        gaps.extend(payload.get("gaps") or [])
        state_datasets.update((payload.get("state") or {}).get("datasets") or {})
        new_chunks.append(
            {
                "chunk": chunk_index,
                "files": int(payload.get("files") or 0),
                "rows": int(payload.get("rows") or 0),
                "status": report.get("status") if isinstance(report, dict) else "",
            }
        )
        # Map every payload path to a unique relative path, even when the
        # uploaded chunk artifact no longer contains local tidy files.
        mapping: dict[str, str] = {}
        payload_files = [item for item in payload.get("dataset_files") or [] if isinstance(item, dict)]
        for item in payload_files:
            old_path = str(item.get("path") or "")
            prefix = "data/tidy/"
            relative_text = old_path[len(prefix):] if old_path.startswith(prefix) else old_path
            inner_text = relative_text
            if inner_text.startswith(f"source={BIG_SOURCE}/"):
                inner_text = inner_text[len(f"source={BIG_SOURCE}/"):]
            if inner_text and inner_text not in mapping:
                mapping[inner_text] = unique_relative(Path(inner_text))
        chunk_tidy = chunk_dir / "tidy"
        if chunk_tidy.exists():
            for part in sorted(chunk_tidy.rglob("*.parquet")):
                relative = part.relative_to(chunk_tidy)
                if relative.parts and relative.parts[0].startswith("source="):
                    relative = Path(*relative.parts[1:])
                original_text = relative.as_posix()
                relative_text = mapping.get(original_text)
                if relative_text is None:
                    relative_text = unique_relative(relative)
                    mapping[original_text] = relative_text
                target = tidy_big / Path(relative_text)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(part, target)
        # Update dataset_files paths from chunk payload.
        for item in payload_files:
            entry = dict(item)
            old_path = str(entry.get("path") or "")
            prefix = "data/tidy/"
            relative_text = old_path[len(prefix):] if old_path.startswith(prefix) else old_path
            inner_text = relative_text
            if inner_text.startswith(f"source={BIG_SOURCE}/"):
                inner_text = inner_text[len(f"source={BIG_SOURCE}/"):]
            final_inner = mapping.get(inner_text, inner_text)
            entry["path"] = f"data/tidy/source={BIG_SOURCE}/{final_inner}"
            dataset_files.append(entry)
        # Copy raw samples into a unique chunk folder and rewrite paths.
        raw_root = out_dir / "raw" / BIG_SOURCE
        base_name = f"chunk-{chunk_index}"
        folder_name = base_name
        n = 1
        while (raw_root / folder_name).exists():
            folder_name = f"{base_name}-r{n}"
            n += 1
        chunk_raw_source = chunk_dir / "raw" / BIG_SOURCE
        if chunk_raw_source.exists():
            target_raw = raw_root / folder_name
            target_raw.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(chunk_raw_source, target_raw)
        for item in payload.get("raw_files") or []:
            entry = dict(item)
            raw_path = str(entry.get("raw_path") or "")
            meta_path = str(entry.get("metadata_path") or "")
            marker = f"/raw/{BIG_SOURCE}/"
            if marker in raw_path:
                tail = raw_path.split(marker, 1)[1]
                entry["raw_path"] = f"data/raw/{BIG_SOURCE}/{folder_name}/{tail}"
                if not (out_dir / entry["raw_path"]).exists():
                    entry["raw_path"] = raw_path
            if marker in meta_path:
                tail = meta_path.split(marker, 1)[1]
                entry["metadata_path"] = f"data/raw/{BIG_SOURCE}/{folder_name}/{tail}"
            raw_files.append(entry)

    deduped_files: dict[str, dict[str, object]] = {}
    for position, item in enumerate(dataset_files):
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "") or f"__entry_{position}"
        deduped_files[path] = dict(item)
    dataset_files = list(deduped_files.values())
    rows = sum(int(item.get("rows") or 0) for item in dataset_files)
    merged_status = "empty"
    if files:
        if any(item.get("status") in ("ok", "partial") for item in files if isinstance(item, dict)):
            merged_status = "ok"
        else:
            merged_status = "failed"
    merged_report: dict[str, object] = {
        "source": BIG_SOURCE,
        "status": merged_status,
        "url": "big files queued from the main collection (NHSBSA and F&D pages)",
        "method": "streaming download and row-by-row parse in parallel chunks",
        "license": "Open Government Licence v3.0 (OGL)",
        "rows": rows,
        "files": files,
        "notes": [],
        "error": None,
        "chunks": old_chunks + new_chunks,
        "chunks_total": len(old_chunks) + len(new_chunks),
    }
    raw_summary = _raw_summary(raw_files)
    state_sources = {
        BIG_SOURCE: {
            "status": merged_status,
            "rows": rows,
            "datasets": len(datasets),
        }
    }
    bundle = {
        "report": {
            "source_reports": [merged_report],
            "files": files,
            "gaps": gaps,
        },
        "datasets": datasets,
        "state": {"sources": state_sources, "datasets": state_datasets},
        "dataset_files": dataset_files,
        "raw_files": raw_files,
        "raw_summary": raw_summary,
        "rows": rows,
    }
    _write_json(out_dir / "bigfiles_bundle.json", bundle)
    rebuild_combined(out_dir)


def run_bigfile_chunk(
    options: Options,
    *,
    queue_path: Path | None = None,
    chunk_index: int = 0,
    chunk_total: int = 1,
) -> dict[str, object]:
    """Run one big-file chunk into its own output folder and write chunk.json."""
    out_dir = Path(options.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    writer = DatasetWriter(out_dir)
    collector = Collector(options, writer=writer)
    report = bigfiles.collect(
        collector,
        queue_path=queue_path,
        chunk_index=chunk_index,
        chunk_total=chunk_total,
    )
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
    raw_files, raw_summary = publish_raw(
        out_dir,
        collector.raw_entries(),
        full_max_bytes=int(options.raw_full_max_mb * 1024 * 1024),
        total_bytes=int(options.raw_total_mb * 1024 * 1024),
        sample_bytes=int(options.raw_sample_kb * 1024),
        sample_total_bytes=int(options.raw_sample_total_mb * 1024 * 1024),
    )
    datasets: list[dict[str, object]] = []
    gaps: list[dict[str, object]] = []
    for stat in sorted(collector.datasets.values(), key=lambda item: (item.source, item.area, item.dataset, item.period)):
        entry = stat.as_manifest()
        entry["area_url"] = stat.area_url
        entry["license"] = "Open Government Licence v3.0 (OGL)"
        datasets.append(entry)
        if stat.gaps:
            gaps.append(
                {
                    "source": stat.source,
                    "area": stat.area,
                    "dataset": stat.dataset,
                    "period": stat.period,
                    "gaps": stat.gaps,
                }
            )
    state = build_state(
        list(collector.datasets.values()),
        [report],
        updated_at=utc_now(),
    )
    payload = {
        "source_report": report,
        "datasets": datasets,
        "dataset_files": dataset_files,
        "raw_files": raw_files,
        "raw_summary": raw_summary,
        "gaps": gaps,
        "state": state,
        "rows": collector.rows,
        "files": len(report.get("files") or []),
    }
    _write_json(out_dir / "chunk.json", payload)
    _write_json(out_dir / "report.json", report)
    return payload
