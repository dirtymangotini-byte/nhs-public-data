"""Argument parser for the big-file storage CLI."""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m nhs_public_data.storage_cli",
        description="Store and index big NHS public data files in GitHub Releases.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    apply_parser = subparsers.add_parser("apply", help="attach storage index to manifest and report")
    apply_parser.add_argument("--out-dir", default="data")
    apply_parser.add_argument("--index", default=None)

    merge_parser = subparsers.add_parser("merge", help="merge chunk storage indexes into the snapshot index")
    merge_parser.add_argument("--out-dir", default="data")
    merge_parser.add_argument("--chunk-dir", action="append", default=[])

    migrate_tidy = subparsers.add_parser("migrate-tidy", help="upload existing big tidy files to Release archives")
    _add_common(migrate_tidy)
    migrate_tidy.add_argument("--commit", required=True)
    migrate_tidy.add_argument("--manifest", required=True)
    migrate_tidy.add_argument("--bundle", required=True)
    migrate_tidy.add_argument("--release-tag", required=True)
    migrate_tidy.add_argument("--output", required=True)

    migrate_raw = subparsers.add_parser("migrate-raw", help="copy raw originals from an artifact to Releases")
    _add_common(migrate_raw)
    migrate_raw.add_argument("--run-id", required=True)
    migrate_raw.add_argument("--artifact", required=True)
    migrate_raw.add_argument("--manifest", required=True)
    migrate_raw.add_argument("--bundle", required=True)
    migrate_raw.add_argument("--release-tag", required=True)
    migrate_raw.add_argument("--output", required=True)

    finalize = subparsers.add_parser("finalize", help="merge indexes, rebuild outputs and apply storage metadata")
    _add_common(finalize)
    finalize.add_argument("--out-dir", default="data")
    finalize.add_argument("--release-tag", default="")
    finalize.add_argument("--tidy", default=None)
    finalize.add_argument("--raw-dir", default=None)
    finalize.add_argument("--raw", action="append", default=[])

    store_large = subparsers.add_parser("store-large", help="upload local large tidy parts and remove them from git")
    _add_common(store_large)
    store_large.add_argument("--out-dir", default="data")
    store_large.add_argument("--release-tag", required=True)
    store_large.add_argument("--threshold-mb", type=float, default=50.0)

    store_chunk = subparsers.add_parser("store-chunk", help="upload one big-file chunk to Releases")
    _add_common(store_chunk)
    store_chunk.add_argument("--out-dir", default="big-out")
    store_chunk.add_argument("--cache-dir", default=".cache/bigdownloads")
    store_chunk.add_argument("--release-tag", required=True)
    store_chunk.add_argument("--storage-index", default=None)
    store_chunk.add_argument("--chunk-index", type=int, default=None)

    build_month = subparsers.add_parser(
        "build-month",
        help="build the complete month-YYYY-MM snapshot release after publish",
    )
    _add_common(build_month)
    build_month.add_argument("--out-dir", default="data")
    build_month.add_argument("--month", default=None, help="month YYYY-MM (default: current UTC month)")
    build_month.add_argument("--api-url", default=None, help="GitHub API base URL (for mirrors/tests)")
    build_month.add_argument("--if-missing", action="store_true", help="skip when the month release already exists")
    build_month.add_argument("--replace", action="store_true", help="replace an existing month release and stale assets")
    return parser


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repository", default=None)
    parser.add_argument("--token", default=None)
