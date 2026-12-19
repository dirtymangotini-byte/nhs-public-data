"""Command line entry point for big-file storage tasks."""

from __future__ import annotations

from .storage_actions import run_command
from .storage_args import build_parser
from .storage_index_cli import apply_storage_to_outputs, merge_storage_chunks

__all__ = ["apply_storage_to_outputs", "build_parser", "main", "merge_storage_chunks"]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return run_command(args)


if __name__ == "__main__":
    raise SystemExit(main())
