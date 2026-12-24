import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

from nhs_public_data import source_check
from nhs_public_data.core import Options
from nhs_public_data.http import sha256_file
from nhs_public_data.month_snapshot import MONTH_INDEX_NAME, snapshot_data_fingerprint
from nhs_public_data.storage_core import default_storage_index


def _noop(_message: str) -> None:
    return None


class _FakeClient:
    repository = "owner/repo"

    def __init__(self):
        self.releases = {}
        self.assets = {}
        self.next_release_id = 1
        self.next_asset_id = 1
        self.uploads = []
        self.updates = []
        self.deleted = []
        self.closed = False

    def find_release(self, tag):
        return self.releases.get(tag)

    def list_assets(self, release_id):
        return [
            {key: value for key, value in asset.items() if key != "release_id"}
            for asset in self.assets.values()
            if asset["release_id"] == release_id
        ]

    def ensure_release(self, tag, title=None, body=None):
        existing = self.releases.get(tag)
        if existing is not None:
            return existing
        release = {
            "id": self.next_release_id,
            "tag_name": tag,
            "name": title or tag,
            "body": body or "",
            "html_url": f"https://example.test/releases/{tag}",
            "upload_url": f"https://example.test/upload/{self.next_release_id}/assets{{?name,label}}",
        }
        self.next_release_id += 1
        self.releases[tag] = release
        return release

    def update_release(self, release_id, *, title=None, body=None):
        release = next(item for item in self.releases.values() if item["id"] == release_id)
        if title is not None:
            release["name"] = title
        if body is not None:
            release["body"] = body
        self.updates.append((release_id, title, body))
        return release

    def upload_asset(self, release, path, *, name=None, sha256=None, content_type="application/octet-stream"):
        path = Path(path)
        name = name or path.name
        data = path.read_bytes()
        existing = next(
            (
                asset
                for asset in self.assets.values()
                if asset["release_id"] == release["id"] and asset["name"] == name
            ),
            None,
        )
        if existing is not None:
            self.assets.pop(existing["id"])
        asset = {
            "id": self.next_asset_id,
            "release_id": release["id"],
            "name": name,
            "size": len(data),
            "digest": f"sha256:{sha256_file(path)}",
            "browser_download_url": f"https://example.test/assets/{release['tag_name']}/{name}",
            "url": f"https://example.test/api/assets/{self.next_asset_id}",
            "_data": data,
        }
        self.next_asset_id += 1
        self.assets[asset["id"]] = asset
        self.uploads.append((release["tag_name"], name, len(data)))
        return {key: value for key, value in asset.items() if key != "_data"}

    def delete_asset(self, asset_id):
        self.assets.pop(asset_id, None)
        self.deleted.append(asset_id)

    def read_json_asset(self, asset):
        return json.loads(asset["_data"].decode("utf-8"))

    def close(self):
        self.closed = True


def _make_data(tmp_path: Path) -> Path:
    out_dir = tmp_path / "data"
    (out_dir / "raw" / "cqc").mkdir(parents=True)
    (out_dir / "tidy" / "source=cqc").mkdir(parents=True)
    raw = out_dir / "raw" / "cqc" / "file.csv"
    raw.write_text("a,b\n1,2\n", encoding="utf-8")
    tidy = out_dir / "tidy" / "source=cqc" / "part-000.parquet"
    tidy.write_bytes(b"tidy-payload")
    dataset_files = [
        {
            "path": "data/tidy/source=cqc/part-000.parquet",
            "source": "cqc",
            "area": "cqc",
            "rows": 1,
            "bytes": tidy.stat().st_size,
            "sha256": sha256_file(tidy),
        }
    ]
    manifest = {
        "name": "nhs-public-data",
        "run_date": "2026-12-24",
        "dataset_sha256": hashlib.sha256(b"v1").hexdigest(),
        "dataset_files": dataset_files,
        "raw_files": [
            {
                "source": "cqc",
                "raw_path": "data/raw/cqc/file.csv",
                "url": "https://example.test/file.csv",
                "sha256": sha256_file(raw),
                "bytes": raw.stat().st_size,
                "kind": "original",
                "fetched_at": "2026-12-24T05:30:00Z",
            }
        ],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps({"run_date": "2026-12-24"}), encoding="utf-8")
    (out_dir / "report.md").write_text("# Report\n", encoding="utf-8")
    (out_dir / "state.json").write_text(json.dumps({"datasets": {}}), encoding="utf-8")
    index = default_storage_index("owner/repo")
    index["assets"] = []
    index["dataset_files"] = []
    index["raw_originals"] = []
    (out_dir / "bigfiles_storage.json").write_text(json.dumps(index), encoding="utf-8")
    return out_dir


def _listings(extra_cqc: bool = False) -> dict:
    cqc_files = [
        {
            "url": "https://www.cqc.org.uk/system/files/2026-12/16_December_2026_CQC_directory.csv",
            "area": "directory",
            "dataset": "cqc-directory",
            "period": "2026-12-16",
            "size": 1000,
            "etag": '"dir-v1"',
            "last_modified": "Wed, 16 Dec 2026 00:00:00 GMT",
        },
        {
            "url": "https://www.cqc.org.uk/system/files/2026-12/01_December_2026_Latest_ratings.ods",
            "area": "ratings",
            "dataset": "cqc-ratings",
            "period": "2026-12-01",
            "size": 2000,
            "etag": '"rat-v1"',
            "last_modified": "Tue, 01 Dec 2026 00:00:00 GMT",
        },
    ]
    if extra_cqc:
        cqc_files.append(
            {
                "url": "https://www.cqc.org.uk/system/files/2026-12/24_December_2026_CQC_directory.csv",
                "area": "directory",
                "dataset": "cqc-directory",
                "period": "2026-12-24",
                "size": 1100,
                "etag": '"dir-v2"',
                "last_modified": "Thu, 24 Dec 2026 00:00:00 GMT",
            }
        )
    return {
        "cqc": {"files": cqc_files, "incomplete": False, "errors": [], "notes": []},
        "nhsbsa": {
            "files": [
                {
                    "url": "https://opendata.nhsbsa.net/dataset/x/resource.csv",
                    "area": "package",
                    "dataset": "resource",
                    "period": "2026-11",
                    "size": 3000,
                    "last_modified": "2026-12-10T00:00:00",
                }
            ],
            "incomplete": False,
            "errors": [],
            "notes": [],
        },
    }


def _bump_snapshot(out_dir: Path, marker: str = "v2") -> None:
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw = out_dir / "raw" / "cqc" / f"file-{marker}.csv"
    raw.write_text(f"a,b\n{marker},2\n", encoding="utf-8")
    manifest["raw_files"].append(
        {
            "source": "cqc",
            "raw_path": f"data/raw/cqc/{raw.name}",
            "url": f"https://example.test/{raw.name}",
            "sha256": sha256_file(raw),
            "bytes": raw.stat().st_size,
            "kind": "original",
            "fetched_at": "2026-12-25T05:30:00Z",
        }
    )
    manifest["dataset_sha256"] = hashlib.sha256(marker.encode("utf-8")).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def test_check_publishes_once_then_skips_and_publishes_on_real_change(tmp_path, monkeypatch):
    clock = {"now": "2026-12-24T23:17:00Z"}
    monkeypatch.setattr(source_check, "utc_now", lambda: clock["now"])
    monkeypatch.setattr("nhs_public_data.month_snapshot.utc_now", lambda: clock["now"])
    out_dir = _make_data(tmp_path)
    client = _FakeClient()

    first = source_check.run_source_check(
        out_dir,
        "2026-12",
        repository="owner/repo",
        token="test-token",
        listings=_listings(),
        client=client,
        log=_noop,
    )
    assert first["action"] == "publish"
    assert first["published"] is True
    assert first["manifest_updated"] is True
    assert "month-2026-12" in client.releases
    assert client.uploads
    manifest = json.loads((out_dir / source_check.MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["snapshot_fingerprint"] == snapshot_data_fingerprint(out_dir)
    assert set(manifest["sources"]) == {"cqc", "nhsbsa"}
    release = client.releases["month-2026-12"]
    assert "2026-12-24" in release["name"]
    assert "Last refreshed: 2026-12-24T23:17:00Z" in release["body"]
    index = client.read_json_asset(
        next(asset for asset in client.list_assets(release["id"]) if asset["name"] == MONTH_INDEX_NAME)
    )
    assert index["snapshot_fingerprint"] == snapshot_data_fingerprint(out_dir)

    uploads_after_first = len(client.uploads)
    updates_after_first = len(client.updates)
    manifest_after_first = (out_dir / source_check.MANIFEST_NAME).read_text(encoding="utf-8")

    # Second run with no source changes: skip rebuild, publish nothing, commit nothing.
    clock["now"] = "2026-12-25T23:17:00Z"
    second = source_check.run_source_check(
        out_dir,
        "2026-12",
        repository="owner/repo",
        token="test-token",
        listings=_listings(),
        client=client,
        log=_noop,
    )
    assert second["action"] == "no_change"
    assert second["changed"] is False
    assert second["published"] is False
    assert second["manifest_updated"] is False
    assert "No new data" in second["summary"]
    assert len(client.uploads) == uploads_after_first
    assert len(client.updates) == updates_after_first
    assert (out_dir / source_check.MANIFEST_NAME).read_text(encoding="utf-8") == manifest_after_first
    assert "no" in source_check.markdown_summary(second).lower()

    # New source file but unchanged committed snapshot: do not publish stale data.
    clock["now"] = "2026-12-26T23:17:00Z"
    stale = source_check.run_source_check(
        out_dir,
        "2026-12",
        repository="owner/repo",
        token="test-token",
        listings=_listings(extra_cqc=True),
        client=client,
        log=_noop,
    )
    assert stale["action"] == "wait_for_collect"
    assert stale["needs_collect"] is True
    assert stale["published"] is False
    assert stale["manifest_updated"] is False
    assert len(client.uploads) == uploads_after_first
    assert (out_dir / source_check.MANIFEST_NAME).read_text(encoding="utf-8") == manifest_after_first

    # The daily collect downloads the new file and updates the snapshot.
    _bump_snapshot(out_dir)
    clock["now"] = "2026-12-27T23:17:00Z"
    third = source_check.run_source_check(
        out_dir,
        "2026-12",
        repository="owner/repo",
        token="test-token",
        listings=_listings(extra_cqc=True),
        client=client,
        log=_noop,
    )
    assert third["action"] == "publish"
    assert third["published"] is True
    assert len(client.uploads) > uploads_after_first
    assert "2026-12-27" in release["name"]
    assert "Last refreshed: 2026-12-27T23:17:00Z" in release["body"]
    new_index = client.read_json_asset(
        next(asset for asset in client.list_assets(release["id"]) if asset["name"] == MONTH_INDEX_NAME)
    )
    assert new_index["updated_at"] == "2026-12-27T23:17:00Z"
    assert new_index["snapshot_fingerprint"] == snapshot_data_fingerprint(out_dir)

    # A repeat after the refresh is quiet again.
    fourth = source_check.run_source_check(
        out_dir,
        "2026-12",
        repository="owner/repo",
        token="test-token",
        listings=_listings(extra_cqc=True),
        client=client,
        log=_noop,
    )
    assert fourth["action"] == "no_change"
    assert fourth["published"] is False


def test_baseline_records_manifest_without_rebuilding_existing_release(tmp_path, monkeypatch):
    clock = {"now": "2026-12-24T23:17:00Z"}
    monkeypatch.setattr(source_check, "utc_now", lambda: clock["now"])
    monkeypatch.setattr("nhs_public_data.month_snapshot.utc_now", lambda: clock["now"])
    out_dir = _make_data(tmp_path)
    client = _FakeClient()
    # Pre-create the month release without a snapshot_fingerprint, like the
    # release built before this change.
    release = client.ensure_release("month-2026-12", title="existing", body="existing")
    client.upload_asset(
        release,
        Path(__file__),
        name=MONTH_INDEX_NAME,
        content_type="application/json",
    )
    uploads = len(client.uploads)

    result = source_check.run_source_check(
        out_dir,
        "2026-12",
        repository="owner/repo",
        token="test-token",
        listings=_listings(),
        client=client,
        log=_noop,
    )
    assert result["action"] == "baseline"
    assert result["published"] is False
    assert result["manifest_updated"] is True
    assert len(client.uploads) == uploads
    assert (out_dir / source_check.MANIFEST_NAME).is_file()
    assert "No new data" in result["summary"]


def test_snapshot_fingerprint_ignores_run_dates_and_tracks_new_data(tmp_path):
    out_dir = _make_data(tmp_path)
    first = snapshot_data_fingerprint(out_dir)
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["run_date"] = "2026-12-25"
    manifest["raw_files"][0]["fetched_at"] = "2026-12-25T05:30:00Z"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert snapshot_data_fingerprint(out_dir) == first
    _bump_snapshot(out_dir, "v2")
    assert snapshot_data_fingerprint(out_dir) != first


def test_cqc_probe_reads_listing_only_and_head_metadata(tmp_path, monkeypatch):
    requests_seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            requests_seen.append(("GET", path))
            if path == "/using-cqc-data":
                body = (
                    b"<html><body>"
                    b'<a href="/data/16_December_2026_CQC_directory.csv">Directory</a>'
                    b'<a href="/data/01_December_2026_Latest_ratings.ods">Ratings</a>'
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(404)

        def do_HEAD(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            requests_seen.append(("HEAD", path))
            if path.endswith("CQC_directory.csv"):
                self.send_response(200)
                self.send_header("Content-Length", "1234")
                self.send_header("ETag", '"dir-etag"')
                self.send_header("Last-Modified", "Wed, 16 Dec 2026 00:00:00 GMT")
                self.end_headers()
                return
            if path.endswith("Latest_ratings.ods"):
                self.send_response(200)
                self.send_header("Content-Length", "4321")
                self.send_header("ETag", '"rat-etag"')
                self.send_header("Last-Modified", "Tue, 01 Dec 2026 00:00:00 GMT")
                self.end_headers()
                return
            self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setattr(
            "nhs_public_data.sources.cqc.CQC_DATA_PAGE", f"{base}/using-cqc-data"
        )
        listings = source_check.collect_listings(
            ("cqc",),
            tmp_path / "data",
            options=Options(out_dir=tmp_path / "data", dry_run=True, delay=0, timeout=5, attempts=1),
            log=_noop,
        )
    finally:
        server.shutdown()
        server.server_close()

    cqc_entry = listings["cqc"]
    assert cqc_entry["incomplete"] is False
    assert len(cqc_entry["files"]) == 2
    by_name = {item["url"].rsplit("/", 1)[-1]: item for item in cqc_entry["files"]}
    assert by_name["16_December_2026_CQC_directory.csv"]["size"] == 1234
    assert by_name["16_December_2026_CQC_directory.csv"]["etag"] == '"dir-etag"'
    assert by_name["16_December_2026_CQC_directory.csv"]["last_modified"] == "Wed, 16 Dec 2026 00:00:00 GMT"
    assert by_name["01_December_2026_Latest_ratings.ods"]["size"] == 4321
    # The check read the listing page and HEAD metadata only; no data file GET.
    data_gets = [
        path
        for method, path in requests_seen
        if method == "GET" and path.startswith("/data/")
    ]
    assert data_gets == []
    heads = [path for method, path in requests_seen if method == "HEAD"]
    assert len(heads) == 2
