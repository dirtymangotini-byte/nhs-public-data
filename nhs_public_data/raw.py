"""Publish the untouched raw downloads next to the tidy dataset.

The raw layer keeps the original file bytes for provenance. Small files are
committed in full. Large files are committed as a size-capped sample so the
repository stays small; the full file always remains in the run cache and every
raw file is listed in the manifest with its source URL and SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

from .http import sha256_file, url_filename, utc_now


def _safe(value: str, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", value or "").strip("-._")
    return text[:120] or fallback


def _filename(url: str) -> str:
    return _safe(url_filename(url), "download.bin")


def _unique(folder: Path, name: str, used: set[str]) -> str:
    candidate = name
    if candidate in used:
        stem = Path(name).stem
        suffix = Path(name).suffix
        candidate = f"{stem}-{hashlib.sha1(name.encode('utf-8')).hexdigest()[:8]}{suffix}"
    used.add(candidate)
    return candidate


def _copy_prefix(source: Path, target: Path, limit: int) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with source.open("rb") as reader, target.open("wb") as writer:
        while written < limit:
            block = reader.read(min(1 << 20, limit - written))
            if not block:
                break
            writer.write(block)
            written += len(block)
    return written


def publish_raw(
    out_dir: Path,
    entries: list[dict[str, object]],
    *,
    full_max_bytes: int,
    total_bytes: int,
    sample_bytes: int,
    sample_total_bytes: int,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Write data/raw and return (published entries, summary).

    Every entry must have source, url, sha256, bytes, fetched_at and cache_path.
    Entries are chosen smallest first for full copies, so many small files are
    kept intact. Anything else gets a prefix sample. If both budgets are used,
    the entry is metadata-only in the manifest.
    """
    root_name = Path(out_dir).name or "data"
    final_dir = Path(out_dir) / "raw"
    tmp_dir = Path(out_dir) / "raw.part"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    # The NOF input files are curated separately under data/raw/nof-inputs and
    # are not rebuilt by the collector. Keep them when the raw tree is replaced.
    existing_nof_inputs = final_dir / "nof-inputs"
    if existing_nof_inputs.is_dir():
        shutil.copytree(existing_nof_inputs, tmp_dir / "nof-inputs", dirs_exist_ok=True)

    full_budget = max(0, int(total_bytes))
    sample_budget = max(0, int(sample_total_bytes))
    ordered = sorted(
        entries,
        key=lambda item: (
            int(item.get("bytes") or 0),
            str(item.get("source") or ""),
            str(item.get("period") or ""),
            _filename(str(item.get("url") or "")),
        ),
    )
    published: list[dict[str, object]] = []
    used_by_folder: dict[Path, set[str]] = {}
    for item in ordered:
        source = _safe(str(item.get("source") or "unknown"), "unknown")
        period = _safe(str(item.get("period") or "undated"), "undated")
        original_name = _safe(str(item.get("filename") or ""), "") or _filename(str(item.get("url") or ""))
        folder = tmp_dir / source / period
        used = used_by_folder.setdefault(folder, set())
        cache_path = Path(str(item.get("cache_path") or ""))
        original_bytes = int(item.get("bytes") or 0)
        original_sha = str(item.get("sha256") or "")
        kind = "metadata_only"
        raw_path = ""
        metadata_path = ""
        published_bytes = 0
        published_sha = ""
        note = ""
        if cache_path.exists() and original_bytes > 0:
            if original_bytes <= full_max_bytes and full_budget >= original_bytes:
                name = _unique(folder, original_name, used)
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(cache_path, target)
                published_bytes = target.stat().st_size
                published_sha = sha256_file(target)
                full_budget -= published_bytes
                kind = "original"
                raw_path = f"{root_name}/raw/" + target.relative_to(tmp_dir).as_posix()
                note = "full original file"
            else:
                limit = min(sample_bytes, original_bytes, sample_budget)
                if limit > 0:
                    name = _unique(folder, original_name + ".sample", used)
                    target = folder / name
                    published_bytes = _copy_prefix(cache_path, target, limit)
                    published_sha = sha256_file(target)
                    sample_budget -= published_bytes
                    kind = "sample"
                    raw_path = f"{root_name}/raw/" + target.relative_to(tmp_dir).as_posix()
                    note = (
                        f"size-capped sample of the first {published_bytes} bytes; "
                        f"full original is {original_bytes} bytes and stays in the run cache"
                    )
                else:
                    note = "raw commit budget exhausted; full file stays in the run cache"
        else:
            note = "cached raw file was not available when the raw layer was written"

        if raw_path:
            sidecar = {
                "source": item.get("source"),
                "area": item.get("area"),
                "period": item.get("period"),
                "url": item.get("url"),
                "fetched_at": item.get("fetched_at"),
                "sha256": original_sha,
                "bytes": original_bytes,
                "published_sha256": published_sha,
                "published_bytes": published_bytes,
                "kind": kind,
                "note": note,
            }
            sidecar_name = _unique(folder, Path(raw_path).name + ".source.json", used)
            sidecar_path = folder / sidecar_name
            sidecar_path.write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
            metadata_path = f"{root_name}/raw/" + sidecar_path.relative_to(tmp_dir).as_posix()

        published.append(
            {
                "source": item.get("source"),
                "area": item.get("area") or "",
                "period": item.get("period") or "",
                "url": item.get("url"),
                "filename": original_name,
                "sha256": original_sha,
                "bytes": original_bytes,
                "fetched_at": item.get("fetched_at") or "",
                "raw_path": raw_path,
                "metadata_path": metadata_path,
                "kind": kind,
                "published_bytes": published_bytes,
                "published_sha256": published_sha,
                "note": note,
            }
        )

    published.sort(key=lambda item: (str(item.get("source")), str(item.get("period")), str(item.get("raw_path") or item.get("filename"))))
    fingerprint = "\n".join(
        f"{item['raw_path']}:{item['published_sha256']}"
        for item in published
        if item.get("raw_path")
    )
    summary = {
        "raw_path": f"{root_name}/raw",
        "raw_index_path": f"{root_name}/raw/index.json",
        "raw_files_total": len(published),
        "raw_originals": sum(1 for item in published if item.get("kind") == "original"),
        "raw_samples": sum(1 for item in published if item.get("kind") == "sample"),
        "raw_metadata_only": sum(1 for item in published if item.get("kind") == "metadata_only"),
        "raw_committed_bytes": sum(int(item.get("published_bytes") or 0) for item in published),
        "raw_sha256": hashlib.sha256(fingerprint.encode("utf-8")).hexdigest() if fingerprint else "",
        "policy": {
            "full_file_max_bytes": full_max_bytes,
            "full_file_total_bytes": total_bytes,
            "sample_bytes": sample_bytes,
            "sample_total_bytes": sample_total_bytes,
            "description": (
                "Original files up to the full-file cap are committed unchanged. "
                "Larger files are committed as a prefix sample. Every raw file's "
                "source URL, fetch date and SHA-256 are in the manifest; the full "
                "copy stays in the run cache."
            ),
        },
    }
    index = {
        "generated_at": utc_now(),
        "summary": summary,
        "files": published,
    }
    (tmp_dir / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    if final_dir.exists():
        shutil.rmtree(final_dir)
    tmp_dir.replace(final_dir)
    return published, summary
