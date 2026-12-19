"""Download a complete monthly snapshot release and rebuild the full data layout.

Usage:
    python -m nhs_public_data.fetch_month --month 2026-12 --out-dir data
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .core import PROJECT_ROOT
from .month_snapshot import fetch_month, validate_month
from .storage_core import API_URL, StorageError, default_repository, default_token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m nhs_public_data.fetch_month",
        description=(
            "Download one complete monthly snapshot release (small data, metadata and big files), "
            "verify SHA-256 checksums and rebuild the same local data layout as the repository."
        ),
    )
    parser.add_argument("--month", required=True, help="snapshot month, for example 2026-12")
    parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "data"), help="output folder (default: data)")
    parser.add_argument(
        "--repository",
        default=None,
        help="GitHub owner/name (default: GITHUB_REPOSITORY or dirtymangotini-byte/nhs-public-data)",
    )
    parser.add_argument("--api-url", default=API_URL, help="GitHub API base URL (for mirrors/tests)")
    parser.add_argument("--asset-base-url", default=None, help="override release asset URL base (for mirrors/tests)")
    parser.add_argument("--token", default=None, help="optional GitHub token (default: GITHUB_TOKEN/GH_TOKEN)")
    parser.add_argument("--timeout", type=int, default=600, help="download timeout in seconds")
    parser.add_argument("--attempts", type=int, default=4, help="download attempts per asset")
    args = parser.parse_args(argv)
    try:
        month = validate_month(args.month)
        fetch_month(
            month,
            Path(args.out_dir),
            repository=args.repository or default_repository(),
            token=args.token if args.token is not None else default_token(),
            api_url=args.api_url,
            asset_base_url=args.asset_base_url,
            timeout=args.timeout,
            attempts=args.attempts,
        )
    except StorageError as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
