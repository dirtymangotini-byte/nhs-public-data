import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from nhs_public_data import storage
from nhs_public_data.http import sha256_file
from nhs_public_data.fetch_month import main as fetch_month_main
from nhs_public_data.month_snapshot import (
    MONTH_INDEX_NAME,
    build_month_snapshot,
    fetch_month,
)


class _FakeGitHub:
    def __init__(self, root: Path):
        self.root = root
        self.base = ""
        self.next_release_id = 1
        self.next_asset_id = 1
        self.releases: dict[str, dict] = {}
        self.assets: dict[int, dict] = {}

    def release_payload(self, release: dict) -> dict:
        payload = dict(release)
        payload["assets"] = [
            asset
            for asset in self.assets.values()
            if asset["release_id"] == release["id"]
        ]
        return payload

    def create_release(self, payload: dict) -> dict:
        tag = payload["tag_name"]
        release = {
            "id": self.next_release_id,
            "tag_name": tag,
            "name": payload.get("name") or tag,
            "body": payload.get("body") or "",
            "html_url": f"{self.base}/releases/{tag}",
            "upload_url": f"{self.base}/upload/{self.next_release_id}/assets{{?name,label}}",
        }
        self.next_release_id += 1
        self.releases[tag] = release
        return release

    def store_asset(self, release: dict, name: str, data: bytes) -> dict:
        tag = release["tag_name"]
        target = self.root / "assets" / tag / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        asset = {
            "id": self.next_asset_id,
            "release_id": release["id"],
            "name": name,
            "size": len(data),
            "digest": f"sha256:{digest}",
            "browser_download_url": f"{self.base}/assets/{tag}/{name}",
            "url": f"{self.base}/repos/owner/repo/releases/assets/{self.next_asset_id}",
        }
        self.next_asset_id += 1
        self.assets[asset["id"]] = asset
        return asset

    def delete_asset(self, asset_id: int) -> None:
        asset = self.assets.pop(asset_id, None)
        if not asset:
            return
        for release in self.releases.values():
            if release["id"] == asset["release_id"]:
                target = self.root / "assets" / release["tag_name"] / asset["name"]
                target.unlink(missing_ok=True)
                break


def _make_fake(tmp_path: Path):
    server_root = tmp_path / "server"
    (server_root / "source").mkdir(parents=True)
    (server_root / "assets").mkdir(parents=True)
    fake = _FakeGitHub(server_root)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _json(self, status: int, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path: Path):
            if not path.is_file():
                self.send_error(404)
                return
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path.startswith("/source/"):
                self._file(server_root / path.lstrip("/"))
                return
            if path.startswith("/assets/"):
                self._file(server_root / path.lstrip("/"))
                return
            prefix = "/repos/owner/repo/releases/tags/"
            if path.startswith(prefix):
                tag = path[len(prefix):]
                release = fake.releases.get(tag)
                if release is None:
                    self._json(404, {"message": "Not Found"})
                else:
                    self._json(200, fake.release_payload(release))
                return
            prefix = "/repos/owner/repo/releases/"
            if path.startswith(prefix) and path.endswith("/assets"):
                release_id = int(path[len(prefix):-len("/assets")])
                release = next((item for item in fake.releases.values() if item["id"] == release_id), None)
                if release is None:
                    self._json(404, {"message": "Not Found"})
                    return
                items = [
                    asset for asset in fake.assets.values() if asset["release_id"] == release_id
                ]
                # Return fresh asset dictionaries without the internal release id.
                payload = [{k: v for k, v in item.items() if k != "release_id"} for item in items]
                self._json(200, payload)
                return
            self.send_error(404)

        def do_POST(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if path == "/repos/owner/repo/releases":
                release = fake.create_release(json.loads(body.decode("utf-8")))
                self._json(201, fake.release_payload(release))
                return
            if path.startswith("/upload/") and path.endswith("/assets"):
                release_id = int(path.split("/")[2])
                release = next((item for item in fake.releases.values() if item["id"] == release_id), None)
                if release is None:
                    self._json(404, {"message": "Not Found"})
                    return
                name = parse_qs(parsed.query).get("name", [""])[0]
                asset = fake.store_asset(release, name, body)
                self._json(201, {k: v for k, v in asset.items() if k != "release_id"})
                return
            self.send_error(404)

        def do_PATCH(self):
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
            prefix = "/repos/owner/repo/releases/assets/"
            if path.startswith(prefix):
                fake.delete_asset(int(path[len(prefix):]))
                self.send_response(204)
                self.end_headers()
                return
            self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, fake, server_root


def _make_month_inputs(tmp_path: Path):
    server, fake, server_root = _make_fake(tmp_path)
    base = fake.base
    out_dir = tmp_path / "data"
    out_dir.mkdir()
    small_files = {
        "tidy/source=cqc/area=care-directory/part-000.parquet": b"small-tidy-payload",
        "raw/cqc/2026/raw.csv": b"small-raw-payload",
        "raw/index.json": json.dumps({"files": []}).encode("utf-8"),
        "reference/facts.json": b'{"ok": true}',
        "nof/derived-note.txt": b"no derivation",
        "base/report.json": b'{"base": true}',
        "bigfiles_bundle.json": b'{"bundle": true}',
        "bigfiles_queue.json": b'{"files": []}',
    }
    for rel, payload in small_files.items():
        target = out_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)

    small_tidy = out_dir / "tidy/source=cqc/area=care-directory/part-000.parquet"
    small_tidy_entry = {
        "path": f"data/{small_tidy.relative_to(out_dir).as_posix()}",
        "source": "cqc",
        "area": "care-directory",
        "rows": 1,
        "bytes": small_tidy.stat().st_size,
        "sha256": sha256_file(small_tidy),
    }

    big_tidy_rel = "tidy/source=fad-bigfiles/area=a/part-000.parquet"
    big_tidy = out_dir / big_tidy_rel
    big_tidy.parent.mkdir(parents=True, exist_ok=True)
    big_tidy.write_bytes(b"big-tidy-payload")
    big_tidy_entry = {
        "path": f"data/{big_tidy_rel}",
        "source": "fad-bigfiles",
        "area": "a",
        "rows": 5,
        "bytes": big_tidy.stat().st_size,
        "sha256": sha256_file(big_tidy),
    }
    tidy_archive = server_root / "source" / "tidy-fad-bigfiles--a-000.tar"
    archive_sha, archive_size = storage.write_tidy_tar_local([big_tidy_entry], out_dir, tidy_archive)

    raw_payload = b"raw-original-payload-for-month"
    raw_sha = hashlib.sha256(raw_payload).hexdigest()
    part_one = raw_payload[:9]
    part_two = raw_payload[9:]
    (server_root / "source" / "raw-test-part-000").write_bytes(part_one)
    (server_root / "source" / "raw-test-part-001").write_bytes(part_two)
    source_release = fake.create_release({"tag_name": "bigfiles-test"})
    for name in (tidy_archive.name, "raw-test-part-000", "raw-test-part-001"):
        fake.store_asset(source_release, name, (server_root / "source" / name).read_bytes())
    raw_path = "data/raw/fad-bigfiles/full/2026/file.csv"

    index = storage.default_storage_index("owner/repo")
    index["assets"] = [
        {
            "name": tidy_archive.name,
            "kind": "tidy_archive",
            "release_tag": "bigfiles-test",
            "repository": "owner/repo",
            "url": f"{base}/source/{tidy_archive.name}",
            "size": archive_size,
            "sha256": archive_sha,
            "members_count": 1,
            "bytes": big_tidy_entry["bytes"],
            "rows": 5,
            "source": "fad-bigfiles",
            "area": "a",
        },
        {
            "name": "raw-test-part-000",
            "kind": "raw_original_part",
            "release_tag": "bigfiles-test",
            "repository": "owner/repo",
            "url": f"{base}/source/raw-test-part-000",
            "size": len(part_one),
            "sha256": hashlib.sha256(part_one).hexdigest(),
        },
        {
            "name": "raw-test-part-001",
            "kind": "raw_original_part",
            "release_tag": "bigfiles-test",
            "repository": "owner/repo",
            "url": f"{base}/source/raw-test-part-001",
            "size": len(part_two),
            "sha256": hashlib.sha256(part_two).hexdigest(),
        },
    ]
    index["dataset_files"] = [
        {
            **big_tidy_entry,
            "storage": {
                "provider": "github_releases",
                "repository": "owner/repo",
                "release_tag": "bigfiles-test",
                "asset": tidy_archive.name,
                "member": big_tidy_rel,
                "url": f"{base}/source/{tidy_archive.name}",
                "archive_sha256": archive_sha,
                "archive_bytes": archive_size,
            },
        }
    ]
    index["raw_originals"] = [
        {
            "source": "fad-bigfiles",
            "area": "a",
            "period": "2026",
            "dataset": "raw-data",
            "rows": 5,
            "url": "https://publisher.test/file.csv",
            "filename": "file.csv",
            "sha256": raw_sha,
            "bytes": len(raw_payload),
            "fetched_at": "2026-12-19T00:00:00Z",
            "path": raw_path,
            "storage": {
                "provider": "github_releases",
                "repository": "owner/repo",
                "release_tag": "bigfiles-test",
                "url": f"{base}/source/raw-test-part-000",
                "parts": [
                    {
                        "name": "raw-test-part-000",
                        "url": f"{base}/source/raw-test-part-000",
                        "bytes": len(part_one),
                        "sha256": hashlib.sha256(part_one).hexdigest(),
                    },
                    {
                        "name": "raw-test-part-001",
                        "url": f"{base}/source/raw-test-part-001",
                        "bytes": len(part_two),
                        "sha256": hashlib.sha256(part_two).hexdigest(),
                    },
                ],
            },
        }
    ]
    storage.save_storage_index(out_dir / "bigfiles_storage.json", index)

    manifest = {
        "name": "nhs-public-data",
        "run_date": "2026-12-19",
        "dataset_files": [small_tidy_entry, big_tidy_entry],
        "raw_files": [
            {
                "source": "fad-bigfiles",
                "filename": "file.csv",
                "sha256": raw_sha,
                "bytes": len(raw_payload),
                "kind": "original",
            }
        ],
        "raw_summary": {},
    }
    report = {"run_date": "2026-12-19", "dataset_files": [small_tidy_entry], "raw_files": [], "raw": {}}
    (out_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (out_dir / "report.md").write_text("# Report\n", encoding="utf-8")
    (out_dir / "state.json").write_text('{"datasets": {}}', encoding="utf-8")

    return {
        "server": server,
        "fake": fake,
        "base": base,
        "server_root": server_root,
        "out_dir": out_dir,
        "small_files": small_files,
        "small_tidy_rel": f"data/{small_tidy.relative_to(out_dir).as_posix()}",
        "big_tidy_rel": big_tidy_rel,
        "raw_path": raw_path,
        "raw_restore_rel": "raw/fad-bigfiles/full/2026/file.csv",
        "raw_payload": raw_payload,
        "raw_sha": raw_sha,
        "index": index,
        "tidy_archive_name": tidy_archive.name,
        "report": report,
        "manifest": manifest,
    }


def _noop(_message: str) -> None:
    return None


def test_build_and_fetch_month_snapshot_fixture(tmp_path):
    fixture = _make_month_inputs(tmp_path)
    server = fixture["server"]
    base = fixture["base"]
    try:
        summary = build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            log=_noop,
        )
        assert summary["month"] == "2026-12"
        assert summary["release_tag"] == "month-2026-12"
        assert summary["release_tags"] == ["month-2026-12"]
        assert summary["big_assets"] == 3
        assert summary["big_copied"] == 3
        assert summary["snapshot_archives"] == 1

        release_dir = fixture["server_root"] / "assets" / "month-2026-12"
        monthly_index = json.loads((release_dir / MONTH_INDEX_NAME).read_text(encoding="utf-8"))
        assert monthly_index["month"] == "2026-12"
        assert {item["name"] for item in monthly_index["metadata"]} == {
            "manifest.json",
            "bigfiles_storage.json",
            "report.json",
            "report.md",
            "state.json",
        }
        assert len(monthly_index["big_assets"]) == 3
        assert monthly_index["snapshot_archives"][0]["members"]
        snapshot_paths = {item["path"] for item in monthly_index["snapshot_archives"][0]["members"]}
        assert "tidy/source=cqc/area=care-directory/part-000.parquet" in snapshot_paths
        assert "raw/cqc/2026/raw.csv" in snapshot_paths
        assert "reference/facts.json" in snapshot_paths
        assert "base/report.json" in snapshot_paths
        assert "bigfiles_bundle.json" in snapshot_paths
        # Big tidy files and top-level metadata are not duplicated in the small archive.
        assert fixture["big_tidy_rel"] not in snapshot_paths
        assert "manifest.json" not in snapshot_paths
        assert "bigfiles_storage.json" not in snapshot_paths
        # Every asset fits the release limits.
        for tag in monthly_index["release_tags"]:
            tag_dir = fixture["server_root"] / "assets" / tag
            assets = [item for item in tag_dir.iterdir() if item.is_file()]
            assert len(assets) <= 1000
            assert all(item.stat().st_size < 2 * 1024**3 for item in assets)

        restored = tmp_path / "restored"
        fetch_summary = fetch_month(
            "2026-12",
            restored,
            repository="owner/repo",
            api_url=base,
            asset_base_url=f"{base}/assets",
            log=_noop,
        )
        assert fetch_summary["release_tag"] == "month-2026-12"
        assert fetch_summary["metadata_files"] == 5
        assert fetch_summary["snapshot_archives"] == 1
        assert fetch_summary["tidy_files"] == 1
        assert fetch_summary["raw_originals"] == 1
        for rel, payload in fixture["small_files"].items():
            assert (restored / rel).read_bytes() == payload
        assert (
            restored / fixture["big_tidy_rel"]
        ).read_bytes() == b"big-tidy-payload"
        assert (restored / fixture["raw_restore_rel"]).read_bytes() == fixture["raw_payload"]
        sidecar = restored / (fixture["raw_restore_rel"] + ".source.json")
        assert sidecar.is_file()
        assert json.loads(sidecar.read_text(encoding="utf-8"))["sha256"] == fixture["raw_sha"]

        restored_index = json.loads((restored / "bigfiles_storage.json").read_text(encoding="utf-8"))
        assert {item["release_tag"] for item in restored_index["assets"]} == {"month-2026-12"}
        assert all("month-2026-12" in item["url"] for item in restored_index["assets"])
        restored_manifest = json.loads((restored / "manifest.json").read_text(encoding="utf-8"))
        assert restored_manifest["bigfile_storage"]["releases"] == ["month-2026-12"]
        assert restored_manifest["bigfile_storage"]["download_command"].startswith(
            "python -m nhs_public_data.fetch_month --month 2026-12"
        )
        restored_report = json.loads((restored / "report.json").read_text(encoding="utf-8"))
        assert restored_report["bigfile_storage"]["releases"] == ["month-2026-12"]

        # A second fetch verifies existing files and skips downloads.
        again = fetch_month(
            "2026-12",
            restored,
            repository="owner/repo",
            api_url=base,
            asset_base_url=f"{base}/assets",
            log=_noop,
        )
        assert again["metadata_files"] == 0
        assert again["snapshot_archives"] == 0
        assert again["tidy_files"] == 0
        assert again["raw_originals"] == 0

        # A tampered snapshot archive must fail its SHA-256 check on a fresh restore.
        archive_name = monthly_index["snapshot_archives"][0]["name"]
        (release_dir / archive_name).write_bytes(b"tampered")
        with pytest.raises(storage.StorageError):
            fetch_month(
                "2026-12",
                tmp_path / "tampered-restore",
                repository="owner/repo",
                api_url=base,
                asset_base_url=f"{base}/assets",
                attempts=1,
                log=_noop,
            )
    finally:
        server.shutdown()
        server.server_close()


def test_fetch_month_command_rebuilds_full_layout_fixture(tmp_path):
    fixture = _make_month_inputs(tmp_path)
    server = fixture["server"]
    base = fixture["base"]
    try:
        build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            log=_noop,
        )
        out_dir = tmp_path / "cli-restore"
        code = fetch_month_main(
            [
                "--month",
                "2026-12",
                "--out-dir",
                str(out_dir),
                "--repository",
                "owner/repo",
                "--api-url",
                base,
                "--asset-base-url",
                f"{base}/assets",
            ]
        )
        assert code == 0
        for rel, payload in fixture["small_files"].items():
            assert (out_dir / rel).read_bytes() == payload
        assert (out_dir / fixture["big_tidy_rel"]).read_bytes() == b"big-tidy-payload"
        assert (out_dir / fixture["raw_restore_rel"]).read_bytes() == fixture["raw_payload"]
        assert (out_dir / "manifest.json").is_file()
        assert (out_dir / "bigfiles_storage.json").is_file()
        assert (out_dir / "report.json").is_file()
    finally:
        server.shutdown()
        server.server_close()


def test_month_snapshot_splits_archive_and_release_parts(tmp_path):
    fixture = _make_month_inputs(tmp_path)
    # Make a few small files large enough to force several tar archives.
    for rel in ("raw/cqc/2026/raw.csv", "reference/facts.json", "nof/derived-note.txt", "base/report.json"):
        payload = (rel.encode("utf-8") * 700)[:12000]
        (fixture["out_dir"] / rel).write_bytes(payload)
        fixture["small_files"][rel] = payload
    server = fixture["server"]
    base = fixture["base"]
    try:
        summary = build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            log=_noop,
            archive_max_bytes=30000,
            max_assets_per_release=5,
        )
        assert len(summary["release_tags"]) > 1
        assert summary["release_tags"][0] == "month-2026-12"
        assert summary["release_tags"][1] == "month-2026-12-part-2"
        primary_dir = fixture["server_root"] / "assets" / "month-2026-12"
        monthly_index = json.loads((primary_dir / MONTH_INDEX_NAME).read_text(encoding="utf-8"))
        assert monthly_index["release_tags"] == summary["release_tags"]
        assert len(monthly_index["snapshot_archives"]) > 1
        assert all(
            item["bytes"] <= 30000 for item in monthly_index["snapshot_archives"]
        )
        # Every release stays within its asset count limit (including monthly_index).
        for tag in monthly_index["release_tags"]:
            tag_dir = fixture["server_root"] / "assets" / tag
            assert len([item for item in tag_dir.iterdir() if item.is_file()]) <= 5

        restored = tmp_path / "restored-split"
        fetch_summary = fetch_month(
            "2026-12",
            restored,
            repository="owner/repo",
            api_url=base,
            asset_base_url=f"{base}/assets",
            log=_noop,
        )
        assert fetch_summary["snapshot_archives"] == len(monthly_index["snapshot_archives"])
        for rel, payload in fixture["small_files"].items():
            assert (restored / rel).read_bytes() == payload
        assert (restored / fixture["big_tidy_rel"]).read_bytes() == b"big-tidy-payload"
        assert (restored / fixture["raw_restore_rel"]).read_bytes() == fixture["raw_payload"]
    finally:
        server.shutdown()
        server.server_close()


def test_month_snapshot_accounts_for_long_path_tar_headers(tmp_path):
    from nhs_public_data.month_snapshot import (
        _partition_snapshot_files,
        _write_snapshot_archives,
    )

    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    items = []
    for index in range(6):
        source = source_dir / f"file-{index}.bin"
        source.write_bytes(b"x" * 1000)
        items.append(
            {
                "path": "data/" + "long-directory-name/" * 8 + f"part-{index}/file-{index}.bin",
                "source": source,
                "bytes": 1000,
            }
        )
    limit = 20000
    chunks = _partition_snapshot_files(items, limit)
    assert len(chunks) > 1
    stage = tmp_path / "stage"
    stage.mkdir()
    archives, count = _write_snapshot_archives(
        tmp_path / "data",
        "2026-12",
        items,
        stage,
        archive_max_bytes=limit,
        log=_noop,
    )
    assert count == len(items)
    assert len(archives) == len(chunks)
    assert all(archive["bytes"] <= limit for archive in archives)


def test_month_snapshot_rejects_too_large_small_file(tmp_path):
    fixture = _make_month_inputs(tmp_path)
    server = fixture["server"]
    try:
        with pytest.raises(storage.StorageError, match="too large"):
            build_month_snapshot(
                fixture["out_dir"],
                "2026-12",
                repository="owner/repo",
                token="test-token",
                api_url=fixture["base"],
                log=_noop,
                archive_max_bytes=11500,
            )
    finally:
        server.shutdown()
        server.server_close()


def test_month_snapshot_preflight_rejects_mismatched_source_asset(tmp_path):
    fixture = _make_month_inputs(tmp_path)
    server = fixture["server"]
    try:
        source_release = fixture["fake"].releases["bigfiles-test"]
        asset = next(
            item
            for item in fixture["fake"].assets.values()
            if item["release_id"] == source_release["id"]
            and item["name"] == fixture["tidy_archive_name"]
        )
        asset["size"] += 1
        with pytest.raises(storage.StorageError, match="source release assets do not match"):
            build_month_snapshot(
                fixture["out_dir"],
                "2026-12",
                repository="owner/repo",
                token="test-token",
                api_url=fixture["base"],
                log=_noop,
            )
        assert "month-2026-12" not in fixture["fake"].releases
    finally:
        server.shutdown()
        server.server_close()


def test_month_snapshot_if_missing_and_replace(tmp_path, monkeypatch):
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
        assert first_index["updated_at"] == "2026-12-19T17:00:00Z"
        second = build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            if_missing=True,
            log=_noop,
        )
        assert second["skipped"] is True
        with pytest.raises(storage.StorageError, match="already exists"):
            build_month_snapshot(
                fixture["out_dir"],
                "2026-12",
                repository="owner/repo",
                token="test-token",
                api_url=base,
                log=_noop,
            )
        replaced = build_month_snapshot(
            fixture["out_dir"],
            "2026-12",
            repository="owner/repo",
            token="test-token",
            api_url=base,
            replace=True,
            log=_noop,
        )
        assert replaced["skipped"] is False
        assert replaced["assets"] == first["assets"]
        assert "2026-12-20" in release["name"]
        assert "Last refreshed: 2026-12-20T19:17:00Z" in release["body"]
        replaced_index = json.loads((primary_dir / MONTH_INDEX_NAME).read_text(encoding="utf-8"))
        assert replaced_index["updated_at"] == "2026-12-20T19:17:00Z"
        restored = tmp_path / "restored-replace"
        fetch_month(
            "2026-12",
            restored,
            repository="owner/repo",
            api_url=base,
            asset_base_url=f"{base}/assets",
            log=_noop,
        )
        assert (restored / fixture["big_tidy_rel"]).read_bytes() == b"big-tidy-payload"
    finally:
        server.shutdown()
        server.server_close()
