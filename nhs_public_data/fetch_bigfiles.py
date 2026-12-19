"""Download big tidy and raw files from GitHub Releases.

Usage:
    python -m nhs_public_data.fetch_bigfiles --out-dir data
"""

from __future__ import annotations

import argparse
from pathlib import Path

from . import storage
from .core import PROJECT_ROOT


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m nhs_public_data.fetch_bigfiles",
        description="Download indexed big files from GitHub Releases, verify SHA-256 and rebuild data/ layout.",
    )
    parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "data"), help="output folder (default: data)")
    parser.add_argument("--index", default=None, help="storage index JSON (default: OUT_DIR/bigfiles_storage.json)")
    parser.add_argument("--tidy-only", action="store_true", help="fetch tidy Parquet only")
    parser.add_argument("--raw-only", action="store_true", help="fetch raw originals only")
    parser.add_argument("--path", action="append", default=[], help="only fetch files whose path or filename contains this text; repeatable")
    parser.add_argument("--timeout", type=int, default=600, help="download timeout in seconds")
    parser.add_argument("--attempts", type=int, default=4, help="download attempts per file or part")
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir)
    index_path = Path(args.index) if args.index else out_dir / storage.STORAGE_INDEX_NAME
    if not index_path.exists():
        fallback = PROJECT_ROOT / "data" / storage.STORAGE_INDEX_NAME
        if fallback.exists():
            index_path = fallback
    if not index_path.exists():
        parser.error(f"storage index not found: {index_path}")
    storage.fetch_bigfiles(
        index_path,
        out_dir,
        tidy=not args.raw_only,
        raw=not args.tidy_only,
        paths=args.path,
        timeout=args.timeout,
        attempts=args.attempts,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
