"""Commit large snapshot outputs in batches and push each batch to git.

GitHub rejects a single push with a large pack (HTTP 500 from the receive-pack
endpoint for a multi-gigabyte snapshot).  This helper stages and commits the
changed files under the snapshot folder in size-bounded batches and pushes each
commit separately, so every push stays below the remote pack limit.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def _git(args: list[str], *, cwd: Path, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=False,
        text=True,
        capture_output=capture,
    )


def _changed_paths(repo: Path, out_dir: Path) -> list[str]:
    rel = out_dir.resolve().relative_to(repo.resolve()).as_posix()
    result = _git(
        ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--", rel],
        cwd=repo,
        capture=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git status failed: {result.stderr.strip()}")
    entries = result.stdout.split("\0")
    paths: list[str] = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry:
            continue
        if len(entry) < 4:
            continue
        status = entry[:2]
        path = entry[3:]
        if status[0] in ("R", "C") or status[1] in ("R", "C"):
            index += 1
        paths.append(path)
    return sorted(set(paths))


def _make_batches(repo: Path, paths: list[str], batch_bytes: int) -> list[list[str]]:
    batches: list[list[str]] = []
    current: list[str] = []
    current_bytes = 0
    for path in paths:
        target = repo / path
        size = target.stat().st_size if target.exists() else 0
        if current and current_bytes + size > batch_bytes:
            batches.append(current)
            current = []
            current_bytes = 0
        current.append(path)
        current_bytes += size
    if current:
        batches.append(current)
    return batches


def _push_batch(repo: Path, remote: str, branch: str, retries: int, log) -> bool:
    for attempt in range(1, retries + 1):
        fetch = _git(["fetch", remote, branch], cwd=repo, capture=True)
        if fetch.returncode != 0:
            log(f"Fetch failed on attempt {attempt}: {fetch.stderr.strip()}")
            continue
        base_ref = f"{remote}/{branch}"
        ancestor = _git(["merge-base", "--is-ancestor", base_ref, "HEAD"], cwd=repo, capture=True)
        if ancestor.returncode != 0:
            rebase = _git(["rebase", "--autostash", "-X", "theirs", base_ref], cwd=repo, capture=True)
            if rebase.returncode != 0:
                _git(["rebase", "--abort"], cwd=repo, capture=True)
                log(f"Rebase failed on attempt {attempt}: {rebase.stderr.strip()}")
                continue
        push = _git(["push", remote, f"HEAD:{branch}"], cwd=repo, capture=True)
        if push.returncode == 0:
            return True
        tail = "\n".join((push.stderr or push.stdout or "").strip().splitlines()[-6:])
        log(f"Push rejected on attempt {attempt}: {tail}")
    return False


def commit_and_push(
    out_dir: Path,
    message: str,
    *,
    batch_mb: int = 800,
    remote: str = "origin",
    branch: str = "main",
    retries: int = 3,
    log=print,
) -> int:
    repo_result = _git(["rev-parse", "--show-toplevel"], cwd=Path.cwd(), capture=True)
    if repo_result.returncode != 0:
        raise RuntimeError(f"Not inside a git repository: {repo_result.stderr.strip()}")
    repo = Path(repo_result.stdout.strip())
    resolved_out = out_dir if out_dir.is_absolute() else repo / out_dir
    paths = _changed_paths(repo, resolved_out)
    if not paths:
        log("No output changes to commit.")
        return 0
    batch_bytes = max(1, int(batch_mb)) * 1024 * 1024
    batches = _make_batches(repo, paths, batch_bytes)
    log(f"Committing {len(paths)} changed path(s) in {len(batches)} batch(es), limit {batch_mb} MB each")
    for number, batch in enumerate(batches, start=1):
        add = _git(["add", "-A", "--", *batch], cwd=repo, capture=True)
        if add.returncode != 0:
            raise RuntimeError(f"git add failed: {add.stderr.strip()}")
        staged = _git(["diff", "--cached", "--quiet"], cwd=repo, capture=True)
        if staged.returncode == 0:
            continue
        batch_message = f"{message} [part {number}/{len(batches)}]" if len(batches) > 1 else message
        commit = _git(["commit", "-m", batch_message], cwd=repo, capture=True)
        if commit.returncode != 0:
            raise RuntimeError(f"git commit failed: {commit.stderr.strip()}")
        if not _push_batch(repo, remote, branch, retries, log):
            log(f"Could not push batch {number}/{len(batches)} after retries")
            return 1
        log(f"Pushed batch {number}/{len(batches)} ({len(batch)} path(s))")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default="data", help="snapshot output folder to commit")
    parser.add_argument("--message", required=True, help="commit message prefix")
    parser.add_argument("--batch-mb", type=int, default=800, help="maximum file bytes per commit batch")
    parser.add_argument("--remote", default="origin", help="git remote name")
    parser.add_argument("--branch", default="main", help="branch on the remote")
    parser.add_argument("--retries", type=int, default=3, help="push attempts per batch")
    args = parser.parse_args(argv)
    return commit_and_push(
        Path(args.out_dir),
        args.message,
        batch_mb=args.batch_mb,
        remote=args.remote,
        branch=args.branch,
        retries=args.retries,
    )


if __name__ == "__main__":
    raise SystemExit(main())
