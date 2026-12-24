"""Apply the monthly refresh code and doc updates to a checkout.

One-off helper used by the temporary apply workflow; deleted after it runs.
"""

from pathlib import Path
import sys

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()

REPLACEMENTS = [
    (
        "nhs_public_data/storage_client.py",
        """    def list_assets(self, release_id: int) -> list[dict[str, Any]]:""",
        """    def update_release(
        self,
        release_id: int,
        *,
        title: str | None = None,
        body: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if title is not None:
            payload["name"] = title
        if body is not None:
            payload["body"] = body
        if not payload:
            raise StorageError("no release fields to update")
        response = self._request(
            "PATCH",
            f"{self.api_url}/repos/{self.repository}/releases/{release_id}",
            json=payload,
        )
        if response.status_code == 200:
            return response.json()
        detail = response.text[:300]
        status = response.status_code
        response.close()
        raise StorageError(f"could not update release {release_id}: HTTP {status}: {detail}")

    def list_assets(self, release_id: int) -> list[dict[str, Any]]:""",
    ),
    (
        "nhs_public_data/month_snapshot.py",
        """def _release_title(month: str, part: int) -> str:
    suffix = "" if part <= 1 else f" (part {part})"
    return f"NHS public data monthly snapshot {month}{suffix}"


def _release_body(month: str, part: int) -> str:
    if part <= 1:
        return (
            f"Complete snapshot for {month}. Download everything and rebuild the local layout with: "
            f"{month_download_command(month)}. See {MONTH_INDEX_NAME} for asset sizes, release parts and SHA-256 checksums."
        )
    return (
        f"Overflow assets (part {part}) for the {month} monthly snapshot. "
        f"The primary release {month_release_tag(month)} holds {MONTH_INDEX_NAME}; download the month with "
        f"{month_download_command(month)}."
    )""",
        """def _release_title(month: str, part: int, updated_at: str | None = None) -> str:
    suffix = "" if part <= 1 else f" (part {part})"
    stamp = f" - updated {updated_at[:10]}" if updated_at else ""
    return f"NHS public data monthly snapshot {month}{suffix}{stamp}"


def _release_body(month: str, part: int, updated_at: str | None = None) -> str:
    stamp = f" Last refreshed: {updated_at}." if updated_at else ""
    if part <= 1:
        return (
            f"Complete snapshot for {month}.{stamp} Download everything and rebuild the local layout with: "
            f"{month_download_command(month)}. See {MONTH_INDEX_NAME} for asset sizes, release parts and SHA-256 checksums."
        )
    return (
        f"Overflow assets (part {part}) for the {month} monthly snapshot.{stamp} "
        f"The primary release {month_release_tag(month)} holds {MONTH_INDEX_NAME}; download the month with "
        f"{month_download_command(month)}."
    )""",
    ),
    (
        "nhs_public_data/month_snapshot.py",
        """        old_tags = _discover_month_tags(active_client, month, existing) if replace else set()

        manifest_path = out_dir / "manifest.json"""",
        """        old_tags = _discover_month_tags(active_client, month, existing) if replace else set()
        built_at = utc_now()

        manifest_path = out_dir / "manifest.json"""",
    ),
    (
        "nhs_public_data/month_snapshot.py",
        """            # Ensure all needed month releases exist.
            releases: dict[str, dict[str, Any]] = {}
            for index, tag in enumerate(release_tags):
                part = index + 1
                release = active_client.ensure_release(
                    tag,
                    title=_release_title(month, part),
                    body=_release_body(month, part),
                )
                releases[tag] = release""",
        """            # Ensure all needed month releases exist and carry the refresh date.
            releases: dict[str, dict[str, Any]] = {}
            for index, tag in enumerate(release_tags):
                part = index + 1
                title = _release_title(month, part, built_at)
                body = _release_body(month, part, built_at)
                release = active_client.ensure_release(tag, title=title, body=body)
                if str(release.get("name") or "") != title or str(release.get("body") or "") != body:
                    release = active_client.update_release(
                        int(release["id"]), title=title, body=body
                    )
                    log(f"Updated release {tag} date to {built_at[:10]}")
                releases[tag] = release""",
    ),
    (
        "nhs_public_data/month_snapshot.py",
        """                "repository": repository,
                "created_at": utc_now(),
                "download_command": month_download_command(month),""",
        """                "repository": repository,
                "created_at": built_at,
                "updated_at": built_at,
                "download_command": month_download_command(month),""",
    ),
    (
        "tests/test_month.py",
        """        def do_DELETE(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            prefix = "/repos/owner/repo/releases/assets/"""",
        """        def do_PATCH(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            prefix = "/repos/owner/repo/releases/"
            if path.startswith(prefix):
                release_id = int(path[len(prefix):])
                release = next((item for item in fake.releases.values() if item["id"] == release_id), None)
                if release is None:
                    self._json(404, {"message": "Not Found"})
                    return
                payload = json.loads(body.decode("utf-8"))
                if "name" in payload:
                    release["name"] = payload["name"]
                if "body" in payload:
                    release["body"] = payload["body"]
                self._json(200, fake.release_payload(release))
                return
            self.send_error(404)

        def do_DELETE(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            prefix = "/repos/owner/repo/releases/assets/"""",
    ),
    (
        "tests/test_month.py",
        """def test_month_snapshot_if_missing_and_replace(tmp_path):
    fixture = _make_month_inputs(tmp_path)
    server = fixture["server"]
    base = fixture["base"]
    try:
        first = build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            log=_noop,
        )
        assert not first["skipped"]""",
        """def test_month_snapshot_if_missing_and_replace(tmp_path, monkeypatch):
    fixture = _make_month_inputs(tmp_path)
    server = fixture["server"]
    base = fixture["base"]
    stamps = iter(["2026-12-19T17:00:00Z", "2026-12-20T19:17:00Z"])
    monkeypatch.setattr("nhs_public_data.month_snapshot.utc_now", lambda: next(stamps))
    try:
        first = build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            log=_noop,
        )
        assert not first["skipped"]
        release = fixture["fake"].releases["month-2026-12"]
        assert "2026-12-19" in release["name"]
        assert "Last refreshed: 2026-12-19T17:00:00Z" in release["body"]
        primary_dir = fixture["server_root"] / "assets" / "month-2026-12"
        first_index = json.loads((primary_dir / MONTH_INDEX_NAME).read_text(encoding="utf-8"))
        assert first_index["created_at"] == "2026-12-19T17:00:00Z"
        assert first_index["updated_at"] == "2026-12-19T17:00:00Z"""",
    ),
    (
        "tests/test_month.py",
        """        assert replaced["skipped"] is False
        assert replaced["assets"] == first["assets"]
        restored = tmp_path / "restored-replace"""",
        """        assert replaced["skipped"] is False
        assert replaced["assets"] == first["assets"]
        assert "2026-12-20" in release["name"]
        assert "Last refreshed: 2026-12-20T19:17:00Z" in release["body"]
        replaced_index = json.loads((primary_dir / MONTH_INDEX_NAME).read_text(encoding="utf-8"))
        assert replaced_index["updated_at"] == "2026-12-20T19:17:00Z"
        restored = tmp_path / "restored-replace"""",
    ),
    (
        "docs/monthly_snapshots.md",
        """After a successful scheduled collect and publish in each UTC month, `.github/workflows/collect.yml` runs a `month` job that builds `month-YYYY-MM` if it does not exist yet. The first successful run in a month creates the release; later daily collects in that same month skip it. This does not change the daily collection schedule or any source.""",
        """After a successful scheduled collect and publish in each UTC month, `.github/workflows/collect.yml` runs a `month` job that builds `month-YYYY-MM` if it does not exist yet. The first successful run in a month creates the release; later daily collects in that same month skip it.

`.github/workflows/build-month.yml` also has a monthly schedule: the 20th at 23:17 UTC, after that day's main collect (05:17 UTC) and big-file collect (13:43 UTC). Scheduled runs refresh the current UTC month release with `--replace`. They rebuild `month-YYYY-MM` from the latest committed `data/` snapshot, replace changed assets in place, remove stale assets, update the release title and body with the refresh date, and update `monthly_index.json` (`created_at` and `updated_at`). Manual `workflow_dispatch` runs keep the `month` and `replace` inputs. The two schedules stay separate on purpose: if a collect is slow or fails, the monthly refresh still runs from the last committed snapshot and does not wait for collect. Older months are never touched or deleted. GitHub sets a release's original publish timestamp when the release is first created and does not change it on an in-place refresh; the current refresh date is in the release title and body and in `monthly_index.json`.""",
    ),
    (
        "docs/monthly_snapshots.md",
        """Collection stays daily at **05:17 UTC** (plus the big-file workflow at **13:43 UTC**); sources and schedules are unchanged. The monthly release is a complete package of the latest collected state at the first successful publish in that UTC month, not a separate collection. How each source's rhythm maps to it:""",
        """Collection stays daily at **05:17 UTC** (plus the big-file workflow at **13:43 UTC**); sources and schedules are unchanged. The monthly release is a complete package of the latest collected state, first built on the first successful publish in that UTC month and refreshed automatically on the 20th; it is not a separate collection. How each source's rhythm maps to it:""",
    ),
    (
        "docs/monthly_snapshots.md",
        """Because the month release is frozen after its first successful build, a source that updates later in the same month appears in the next day's git snapshot and in the following month's release; use `build-month --replace` to refresh the current month manually if needed.""",
        """The month release refreshes automatically once a month on the 20th. A source that updates later in the month appears in the next day's git snapshot and in the next monthly refresh or the next month's release; use `build-month --replace` to refresh the current month manually at any time.""",
    ),
    (
        "README.md",
        """- **Automatic build:** after a successful scheduled collect and publish in each UTC month, the `month` job in `.github/workflows/collect.yml` runs `storage_cli build-month --if-missing` for the current UTC month. The first successful run creates the release; later daily runs in that month skip it. Schedules and sources are unchanged (daily collect 05:17 UTC, big-file collect 13:43 UTC). Manual build/rebuild (needs `contents: write`): `python -m nhs_public_data.storage_cli build-month --out-dir data --month 2026-12 [--replace]`. The build copies about 54 GB one asset at a time and allows up to 360 minutes.""",
        """- **Automatic build and refresh:** after a successful scheduled collect and publish in each UTC month, the `month` job in `.github/workflows/collect.yml` runs `storage_cli build-month --if-missing` for the current UTC month to create the release. `.github/workflows/build-month.yml` also runs on its own monthly schedule, on the 20th at **23:17 UTC** (after that day's main collect at 05:17 UTC and big-file collect at 13:43 UTC), with `--replace`. It rebuilds the current `month-YYYY-MM` release from the latest committed `data/` snapshot, replaces changed assets in place, removes stale assets, updates the release title, body and `monthly_index.json` date, and keeps older months. The two schedules stay separate so a slow or failed collect cannot skip the refresh. Manual build/rebuild (needs `contents: write`): `python -m nhs_public_data.storage_cli build-month --out-dir data --month 2026-12 [--replace]`. The build copies about 54 GB one asset at a time and allows up to 360 minutes.""",
    ),
    (
        "README.md",
        """Because the release is frozen at its first build, later same-month source updates appear in the next day's git snapshot and next month's release; use `build-month --replace` to refresh the current month manually.""",
        """The release refreshes automatically on the 20th of each month; later same-month source updates appear in the next day's git snapshot and in the next refresh. Use `build-month --replace` to refresh the current month manually at any time.""",
    ),
    (
        "README.md",
        """`.github/workflows/ci.yml` runs the test suite on pushes and pull requests to `main`. It also caches and installs Chromium with Playwright.""",
        """`.github/workflows/build-month.yml` runs monthly on the 20th at **23:17 UTC** and on manual dispatch (with `month` and `replace` inputs) to build a missing month release or refresh the current month release in place with `--replace`.

`.github/workflows/ci.yml` runs the test suite on pushes and pull requests to `main`. It also caches and installs Chromium with Playwright.""",
    ),
]

for rel, old, new in REPLACEMENTS:
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{rel}: expected 1 match, found {count}: {old[:80]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"Updated {rel}")
