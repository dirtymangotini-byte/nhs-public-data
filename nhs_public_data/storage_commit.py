"""Commit storage metadata and remove big tidy files using the GitHub API.

The finalize job uses a partial clone with a sparse checkout.  Normal git
commands can fetch missing blobs or refuse to stage paths outside the sparse
cone, so this module writes the new tree directly with the Git Data API.
"""

from __future__ import annotations

import argparse
import base64
import os
import time
from pathlib import Path
from typing import Any

import requests

DEFAULT_UPDATED_FILES = (
    "manifest.json",
    "report.json",
    "report.md",
    "state.json",
    "raw/index.json",
    "bigfiles_storage.json",
)


class StorageCommitError(RuntimeError):
    """Raised when the GitHub API rejects a commit operation."""


def _request(
    session: requests.Session,
    method: str,
    url: str,
    token: str,
    **kwargs: Any,
) -> Any:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    response = session.request(method, url, headers=headers, timeout=120, **kwargs)
    if not response.ok:
        raise StorageCommitError(
            f"{method} {url} -> {response.status_code}: {response.text[:1000]}"
        )
    return response.json()


def _updated_paths(out_dir: Path, extra_paths: list[str] | None = None) -> list[Path]:
    paths = [out_dir / name for name in DEFAULT_UPDATED_FILES]
    extra = [Path(item) for item in (extra_paths or [])]
    reference_dir = out_dir / "reference"
    if reference_dir.exists():
        paths.extend(sorted(item for item in reference_dir.rglob("*") if item.is_file()))
    paths.extend(extra)
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = path.as_posix()
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result


def commit_storage_outputs(
    repository: str,
    token: str,
    out_dir: Path | str = "data",
    remove_prefix: str = "data/tidy/source=fad-bigfiles/",
    message: str = "Move big tidy files to GitHub Releases storage",
    branch: str = "main",
    extra_paths: list[str] | None = None,
    attempts: int = 3,
) -> str:
    """Upload changed metadata blobs, build a new tree and update the branch."""

    out_dir_path = Path(out_dir)
    prefix = remove_prefix.rstrip("/") + "/"
    paths = _updated_paths(out_dir_path, extra_paths)
    missing = [path.as_posix() for path in paths if not path.exists()]
    if missing:
        raise StorageCommitError(f"Missing storage output files: {missing}")

    base = f"https://api.github.com/repos/{repository}"
    session = requests.Session()

    blobs: dict[str, str] = {}
    for path in paths:
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
        blob = _request(
            session,
            "POST",
            f"{base}/git/blobs",
            token,
            json={"content": payload, "encoding": "base64"},
        )
        blobs[path.as_posix()] = blob["sha"]
    print(f"uploaded {len(blobs)} updated blobs", flush=True)

    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            ref = _request(
                session, "GET", f"{base}/git/ref/heads/{branch}", token
            )
            head_sha = ref["object"]["sha"]
            commit = _request(
                session, "GET", f"{base}/git/commits/{head_sha}", token
            )
            base_tree = commit["tree"]["sha"]
            tree = _request(
                session,
                "GET",
                f"{base}/git/trees/{base_tree}?recursive=1",
                token,
            )
            if tree.get("truncated"):
                raise StorageCommitError(
                    "GitHub returned a truncated recursive tree; cannot build storage commit"
                )
            removed = [
                item["path"]
                for item in tree.get("tree", [])
                if item.get("type") == "blob" and str(item.get("path", "")).startswith(prefix)
            ]
            print(
                f"attempt {attempt}: head={head_sha} removed={len(removed)}",
                flush=True,
            )
            items: list[dict[str, Any]] = [
                {"path": path, "mode": "100644", "type": "blob", "sha": None}
                for path in removed
            ]
            for path, sha in blobs.items():
                mode = "100755" if os.access(path, os.X_OK) else "100644"
                items.append(
                    {"path": path, "mode": mode, "type": "blob", "sha": sha}
                )
            new_tree = _request(
                session,
                "POST",
                f"{base}/git/trees",
                token,
                json={"base_tree": base_tree, "tree": items},
            )
            new_commit = _request(
                session,
                "POST",
                f"{base}/git/commits",
                token,
                json={
                    "message": message,
                    "tree": new_tree["sha"],
                    "parents": [head_sha],
                },
            )
            _request(
                session,
                "PATCH",
                f"{base}/git/refs/heads/{branch}",
                token,
                json={"sha": new_commit["sha"], "force": False},
            )
            print(f"committed {new_commit['sha']}", flush=True)
            return str(new_commit["sha"])
        except StorageCommitError as error:
            last_error = error
            print(f"commit attempt {attempt} failed: {error}", flush=True)
            if attempt < attempts:
                time.sleep(10)
    raise StorageCommitError(f"Could not commit storage metadata: {last_error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    parser.add_argument("--out-dir", default="data")
    parser.add_argument(
        "--remove-prefix", default="data/tidy/source=fad-bigfiles"
    )
    parser.add_argument(
        "--message", default="Move big tidy files to GitHub Releases storage"
    )
    parser.add_argument("--branch", default="main")
    parser.add_argument("--path", action="append", dest="extra_paths")
    args = parser.parse_args(argv)
    if not args.token:
        parser.error("Provide --token or set GITHUB_TOKEN.")
    sha = commit_storage_outputs(
        repository=args.repository,
        token=args.token,
        out_dir=args.out_dir,
        remove_prefix=args.remove_prefix,
        message=args.message,
        branch=args.branch,
        extra_paths=args.extra_paths,
    )
    print(f"Storage commit: {sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
