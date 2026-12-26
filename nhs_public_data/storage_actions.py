"""Command handlers for the big-file storage CLI."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import storage
from .storage_index_cli import apply_storage_to_outputs, merge_storage_chunks


def _token(args: argparse.Namespace) -> str:
    return args.token if getattr(args, "token", None) is not None else storage.default_token()


def run_command(args: argparse.Namespace) -> int:
    repository = getattr(args, "repository", None) or storage.default_repository()
    if args.command == "apply":
        apply_storage_to_outputs(args.out_dir, args.index)
        return 0
    if args.command == "merge":
        merge_storage_chunks(args.out_dir, args.chunk_dir)
        return 0
    if args.command == "migrate-tidy":
        storage.migrate_tidy_to_release(
            repository, _token(args), args.commit, args.manifest, args.bundle, args.release_tag, args.output
        )
        return 0
    if args.command == "migrate-raw":
        storage.migrate_raw_artifact(
            repository,
            _token(args),
            args.run_id,
            args.artifact,
            args.manifest,
            args.bundle,
            args.release_tag,
            args.output,
        )
        return 0
    if args.command == "finalize":
        out_dir = Path(args.out_dir)
        raw_paths = [Path(item) for item in args.raw]
        if args.raw_dir:
            raw_paths.extend(sorted(Path(args.raw_dir).glob("*.json")))
        tidy_paths = [Path(args.tidy)] if args.tidy else []
        storage.finalize_storage_index(
            out_dir, repository, args.release_tag, tidy_paths=tidy_paths, raw_paths=raw_paths
        )
        from . import publish

        publish.rebuild_combined(out_dir)
        apply_storage_to_outputs(out_dir)
        return 0
    if args.command == "store-large":
        out_dir = Path(args.out_dir)
        result = storage.store_large_tidy_local(
            out_dir,
            args.release_tag,
            repository=args.repository,
            token=args.token,
            threshold_mb=args.threshold_mb,
        )
        if result.get("uploaded_files"):
            from . import publish

            publish.rebuild_combined(out_dir)
            apply_storage_to_outputs(out_dir)
        return 0
    if args.command == "store-chunk":
        storage.store_chunk_outputs(
            Path(args.out_dir),
            Path(args.cache_dir),
            args.release_tag,
            Path(args.storage_index) if args.storage_index else None,
            repository=args.repository,
            token=args.token,
            chunk_index=args.chunk_index,
        )
        return 0
    if args.command == "build-month":
        from .month_snapshot import build_month_snapshot
        from .storage_core import API_URL

        build_month_snapshot(
            args.out_dir,
            args.month,
            repository=repository,
            token=_token(args),
            api_url=args.api_url or API_URL,
            if_missing=args.if_missing,
            replace=args.replace,
        )
        return 0
    raise ValueError(f"unknown command {args.command}")
