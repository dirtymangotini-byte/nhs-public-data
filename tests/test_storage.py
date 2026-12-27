import hashlib
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from nhs_public_data import month_snapshot, publish, storage, storage_cli
from nhs_public_data.storage_core import StorageError
from nhs_public_data.http import sha256_file


def _serve(directory: Path):
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def test_tidy_archive_specs_split_by_area_and_size():
    entries = [
        {"path": "data/tidy/source=fad-bigfiles/area=b/part-001.parquet", "source": "fad-bigfiles", "area": "b", "bytes": 60, "rows": 2},
        {"path": "data/tidy/source=fad-bigfiles/area=a/part-001.parquet", "source": "fad-bigfiles", "area": "a", "bytes": 40, "rows": 1},
        {"path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet", "source": "fad-bigfiles", "area": "a", "bytes": 40, "rows": 3},
    ]
    specs = storage.tidy_archive_specs(entries, max_bytes=50)
    names = [item["name"] for item in specs]
    assert names == [
        "tidy-fad-bigfiles--a-000.tar",
        "tidy-fad-bigfiles--a-001.tar",
        "tidy-fad-bigfiles--b-000.tar",
    ]
    assert [item["members_count"] for item in specs] == [1, 1, 1]
    assert specs[0]["members"][0]["path"].endswith("part-000.parquet")
    assert specs[1]["rows"] == 1


def test_store_chunk_outputs_uses_unique_archive_names(tmp_path, monkeypatch):
    out_dir = tmp_path / "big-out"
    part = out_dir / "tidy" / "source=fad-bigfiles" / "area=a" / "part-000.parquet"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"chunk-payload")
    chunk = {
        "dataset_files": [
            {
                "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
                "source": "fad-bigfiles",
                "area": "a",
                "rows": 1,
                "bytes": part.stat().st_size,
                "sha256": sha256_file(part),
            }
        ],
        "raw_files": [],
        "source_report": {"files": []},
    }
    (out_dir / "chunk.json").write_text(json.dumps(chunk), encoding="utf-8")
    uploaded = []

    class FakeClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def ensure_release(self, tag):
            return {"id": 1, "tag_name": tag}

        def upload_asset(self, _release, path, *, name, sha256=None, content_type=None):
            uploaded.append((name, Path(path).read_bytes(), sha256, content_type))
            return {"browser_download_url": f"https://example.test/{name}"}

        def close(self):
            pass

    monkeypatch.setattr("nhs_public_data.storage_chunk.GitHubReleaseClient", FakeClient)
    storage.store_chunk_outputs(
        out_dir,
        tmp_path / "cache",
        "bigfiles-test",
        repository="owner/repo",
        token="test-token",
        chunk_index=3,
        log=lambda _message: None,
    )
    assert len(uploaded) == 1
    assert uploaded[0][0] == "tidy-fad-bigfiles--a-000-chunk-3.tar"
    token = hashlib.sha1(b"bigfiles-test").hexdigest()[:8]
    expected_path = f"data/tidy/source=fad-bigfiles/area=a/part-000-chunk-3-{token}.parquet"
    rewritten = json.loads((out_dir / "chunk.json").read_text(encoding="utf-8"))
    assert rewritten["dataset_files"][0]["path"] == expected_path
    assert rewritten["dataset_files"][0]["storage"]["asset"] == uploaded[0][0]
    assert rewritten["dataset_files"][0]["storage"]["member"] == (
        f"tidy/source=fad-bigfiles/area=a/part-000-chunk-3-{token}.parquet"
    )
    partial = json.loads((out_dir / "storage_chunk.json").read_text(encoding="utf-8"))
    assert partial["assets"][0]["name"] == uploaded[0][0]
    assert partial["dataset_files"][0]["path"] == expected_path
    import io
    import tarfile

    with tarfile.open(fileobj=io.BytesIO(uploaded[0][1]), mode="r") as tar:
        assert tar.getnames() == [
            f"tidy/source=fad-bigfiles/area=a/part-000-chunk-3-{token}.parquet"
        ]


def test_write_and_read_tidy_tar_local(tmp_path):
    out_dir = tmp_path / "data"
    part = out_dir / "tidy" / "source=fad-bigfiles" / "area=a" / "part-000.parquet"
    part.parent.mkdir(parents=True)
    part.write_bytes(b"hello parquet")
    digest = sha256_file(part)
    entry = {
        "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
        "source": "fad-bigfiles",
        "area": "a",
        "rows": 10,
        "bytes": 13,
        "sha256": digest,
    }
    archive = tmp_path / "archive.tar"
    archive_sha, archive_bytes = storage.write_tidy_tar_local([entry], out_dir, archive)
    assert archive.exists() and archive_bytes > 0
    assert archive_sha == sha256_file(archive)
    import tarfile

    with tarfile.open(archive, "r") as tar:
        member = tar.getmember("tidy/source=fad-bigfiles/area=a/part-000.parquet")
        assert tar.extractfile(member).read() == b"hello parquet"


def test_merge_storage_index_and_apply_metadata(tmp_path):
    archive = tmp_path / "archive.tar"
    archive.write_bytes(b"archive")
    archive_sha = sha256_file(archive)
    partial = {
        "assets": [
            {
                "name": "tidy-fad-bigfiles--a-000.tar",
                "kind": "tidy_archive",
                "release_tag": "bigfiles-test",
                "url": "https://example.test/tidy.tar",
                "size": 7,
                "sha256": archive_sha,
                "members_count": 1,
                "bytes": 13,
                "rows": 10,
                "source": "fad-bigfiles",
                "area": "a",
            }
        ],
        "dataset_files": [
            {
                "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
                "source": "fad-bigfiles",
                "area": "a",
                "rows": 10,
                "bytes": 13,
                "sha256": "abc",
                "storage": {
                    "release_tag": "bigfiles-test",
                    "asset": "tidy-fad-bigfiles--a-000.tar",
                    "member": "tidy/source=fad-bigfiles/area=a/part-000.parquet",
                    "url": "https://example.test/tidy.tar",
                    "archive_sha256": archive_sha,
                },
            }
        ],
        "raw_originals": [
            {
                "source": "fad-bigfiles",
                "area": "a",
                "period": "2026",
                "dataset": "raw-data",
                "rows": 5,
                "url": "https://publisher.test/file.csv",
                "filename": "file.csv",
                "sha256": "rawsha",
                "bytes": 100,
                "path": "data/raw/fad-bigfiles/full/2026/file.csv",
                "storage": {
                    "release_tag": "bigfiles-test",
                    "url": "https://example.test/raw.bin",
                    "parts": [
                        {
                            "name": "raw-part-000",
                            "url": "https://example.test/raw.bin",
                            "bytes": 100,
                            "sha256": "partsha",
                        }
                    ],
                },
            }
        ],
    }
    index = storage.merge_storage_index(storage.default_storage_index("owner/repo"), partial, repository="owner/repo")
    assert index["repository"] == "owner/repo"
    assert len(index["assets"]) == 1 and len(index["dataset_files"]) == 1 and len(index["raw_originals"]) == 1
    path = tmp_path / "bigfiles_storage.json"
    storage.save_storage_index(path, index)
    loaded = storage.load_storage_index(path)
    manifest = {
        "dataset_files": [
            {
                "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
                "source": "fad-bigfiles",
                "area": "a",
                "rows": 10,
                "bytes": 13,
                "sha256": "abc",
            }
        ],
        "raw_files": [
            {
                "source": "fad-bigfiles",
                "url": "https://publisher.test/file.csv",
                "filename": "file.csv",
                "sha256": "rawsha",
                "bytes": 100,
                "kind": "sample",
                "note": "size-capped sample",
            }
        ],
        "raw_summary": {},
    }
    report = {"dataset_files": manifest["dataset_files"], "raw_files": manifest["raw_files"], "raw": manifest["raw_summary"]}
    storage.apply_storage_metadata(report, manifest, loaded)
    assert manifest["dataset_files"][0]["storage"]["url"] == "https://example.test/tidy.tar"
    assert manifest["raw_files"][0]["storage"]["parts"][0]["bytes"] == 100
    assert manifest["raw_files"][0]["full_original_path"] == "data/raw/fad-bigfiles/full/2026/file.csv"
    assert manifest["raw_files"][0]["dataset"] == "raw-data"
    assert manifest["bigfile_storage"]["asset_count"] == 1
    assert report["raw"]["stored_originals"] == 1


def test_apply_storage_metadata_dedupes_and_uses_storage_index_rows(tmp_path):
    archive_sha = hashlib.sha256(b"archive").hexdigest()
    path_a = "data/tidy/source=fad-bigfiles/area=a/part-000.parquet"
    path_b = "data/tidy/source=fad-bigfiles/area=a/part-001.parquet"
    path_c = "data/tidy/source=fad-bigfiles/area=a/part-002.parquet"
    base_path = "data/tidy/source=other/area=z/part-000.parquet"

    def stored(path: str, member: str, rows: int) -> dict:
        return {
            "path": path,
            "source": "fad-bigfiles",
            "area": "a",
            "rows": rows,
            "bytes": 10,
            "sha256": member,
            "storage": {
                "release_tag": "bigfiles-test",
                "asset": "tidy.tar",
                "member": member,
                "url": "https://example.test/tidy.tar",
                "archive_sha256": archive_sha,
            },
        }

    index = storage.default_storage_index("owner/repo")
    index["assets"] = [
        {
            "name": "tidy.tar",
            "release_tag": "bigfiles-test",
            "url": "https://example.test/tidy.tar",
            "size": 10,
            "sha256": archive_sha,
        }
    ]
    index["dataset_files"] = [
        stored(path_a, "tidy/source=fad-bigfiles/area=a/part-000.parquet", 500000),
        stored(path_b, "tidy/source=fad-bigfiles/area=a/part-001.parquet", 42),
        stored(path_c, "tidy/source=fad-bigfiles/area=a/part-002.parquet", 7),
    ]
    manifest = {
        "dataset_files": [
            {"path": base_path, "source": "other", "area": "z", "rows": 3, "bytes": 1, "sha256": "base"},
            {"path": path_a, "source": "fad-bigfiles", "area": "a", "rows": 24246, "bytes": 1, "sha256": "old"},
            {"path": path_a, "source": "fad-bigfiles", "area": "a", "rows": 500000, "bytes": 10, "sha256": "old2"},
            {"path": path_b, "source": "fad-bigfiles", "area": "a", "rows": 42, "bytes": 10, "sha256": "b"},
        ],
        "rows": 999999,
        "sources": {"fad-bigfiles": {"rows": 999999, "status": "ok"}},
    }
    report = {
        "dataset_files": manifest["dataset_files"],
        "rows": 999999,
        "sources": [{"source": "fad-bigfiles", "rows": 999999, "status": "ok"}],
    }
    storage.apply_storage_metadata(report, manifest, index)
    assert len(manifest["dataset_files"]) == 4
    by_path = {item["path"]: item for item in manifest["dataset_files"]}
    assert by_path[path_a]["rows"] == 500000
    assert by_path[path_a]["storage"]["url"] == "https://example.test/tidy.tar"
    assert path_c in by_path
    assert manifest["dataset_file_count"] == 4
    assert manifest["rows"] == 3 + 500000 + 42 + 7
    assert report["rows"] == manifest["rows"]
    assert report["dataset_files"] == manifest["dataset_files"]
    assert report["sources"][0]["rows"] == 500000 + 42 + 7
    assert manifest["sources"]["fad-bigfiles"]["rows"] == 500000 + 42 + 7
    assert manifest["dataset_bytes"] == 31


def test_merge_bigfiles_chunks_dedupes_and_renames_without_tidy(tmp_path):
    out_dir = tmp_path / "data"
    base_dir = out_dir / "base"
    base_dir.mkdir(parents=True)
    base_report = {
        "rows": 0,
        "sources": [],
        "files": [],
        "gaps": [],
        "raw_files": [],
        "raw": {},
        "changes": {},
        "summary": {},
        "dataset_files": [],
    }
    base_manifest = {"run_date": "2026-12-26", "datasets": [], "dataset_files": [], "raw_files": [], "rows": 0}
    base_state = {"updated_at": "2026-12-26T00:00:00Z", "datasets": {}, "sources": {}}
    for name, payload in (("report.json", base_report), ("manifest.json", base_manifest), ("state.json", base_state)):
        (base_dir / name).write_text(json.dumps(payload), encoding="utf-8")
    old_path = "data/tidy/source=fad-bigfiles/area=en-output-html/part-000.parquet"
    old_other = "data/tidy/source=fad-bigfiles/area=en-output-html/part-001.parquet"
    bundle = {
        "report": {"source_reports": [], "files": [], "gaps": []},
        "datasets": [],
        "state": {"datasets": {}, "sources": {}},
        "dataset_files": [
            {"path": old_path, "source": "fad-bigfiles", "area": "en-output-html", "rows": 5, "bytes": 1, "sha256": "a"},
            {"path": old_path, "source": "fad-bigfiles", "area": "en-output-html", "rows": 5, "bytes": 1, "sha256": "a2"},
            {"path": old_other, "source": "fad-bigfiles", "area": "en-output-html", "rows": 3, "bytes": 1, "sha256": "b"},
        ],
        "raw_files": [],
        "rows": 13,
    }
    (out_dir / "bigfiles_bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    chunk_dir = tmp_path / "chunk"
    chunk_dir.mkdir()
    chunk = {
        "dataset_files": [
            {"path": old_path, "source": "fad-bigfiles", "area": "en-output-html", "rows": 10, "bytes": 2, "sha256": "c"}
        ],
        "datasets": [],
        "gaps": [],
        "source_report": {"source": "fad-bigfiles", "status": "ok", "files": []},
        "state": {"datasets": {}},
        "raw_files": [],
        "rows": 10,
    }
    (chunk_dir / "chunk.json").write_text(json.dumps(chunk), encoding="utf-8")
    publish.merge_bigfiles_chunks(out_dir, [chunk_dir])
    merged = json.loads((out_dir / "bigfiles_bundle.json").read_text(encoding="utf-8"))
    paths = [item["path"] for item in merged["dataset_files"]]
    assert len(paths) == len(set(paths)) == 3
    assert old_path in paths
    assert any(path.endswith("part-000-n1.parquet") for path in paths)
    assert merged["rows"] == 18
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["rows"] == 18
    assert {item["path"] for item in manifest["dataset_files"]} == set(paths)


def test_fetch_bigfiles_downloads_verifies_and_rebuilds_layout(tmp_path):
    server_root = tmp_path / "server"
    server_root.mkdir()
    data_dir = tmp_path / "data"
    tidy_file = data_dir / "tidy" / "source=fad-bigfiles" / "area=a" / "part-000.parquet"
    tidy_file.parent.mkdir(parents=True)
    tidy_file.write_bytes(b"parquet-payload")
    tidy_entry = {
        "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
        "source": "fad-bigfiles",
        "area": "a",
        "rows": 3,
        "bytes": tidy_file.stat().st_size,
        "sha256": sha256_file(tidy_file),
    }
    archive = server_root / "tidy.tar"
    archive_sha, archive_size = storage.write_tidy_tar_local([tidy_entry], data_dir, archive)
    raw_payload = b"raw-original-bytes"
    raw_sha = hashlib.sha256(raw_payload).hexdigest()
    part_one = raw_payload[:7]
    part_two = raw_payload[7:]
    (server_root / "raw-part-000").write_bytes(part_one)
    (server_root / "raw-part-001").write_bytes(part_two)
    server = _serve(server_root)
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        index = storage.default_storage_index("owner/repo")
        index["assets"] = [
            {
                "name": "tidy.tar",
                "kind": "tidy_archive",
                "release_tag": "bigfiles-test",
                "url": f"{base}/tidy.tar",
                "size": archive_size,
                "sha256": archive_sha,
            }
        ]
        index["dataset_files"] = [
            {
                **tidy_entry,
                "storage": {
                    "release_tag": "bigfiles-test",
                    "asset": "tidy.tar",
                    "member": "tidy/source=fad-bigfiles/area=a/part-000.parquet",
                    "url": f"{base}/tidy.tar",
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
                "path": "data/raw/fad-bigfiles/full/2026/file.csv",
                "storage": {
                    "release_tag": "bigfiles-test",
                    "parts": [
                        {
                            "name": "raw-part-000",
                            "url": f"{base}/raw-part-000",
                            "bytes": len(part_one),
                            "sha256": hashlib.sha256(part_one).hexdigest(),
                        },
                        {
                            "name": "raw-part-001",
                            "url": f"{base}/raw-part-001",
                            "bytes": len(part_two),
                            "sha256": hashlib.sha256(part_two).hexdigest(),
                        },
                    ],
                },
            }
        ]
        index_path = tmp_path / "bigfiles_storage.json"
        storage.save_storage_index(index_path, index)
        out_dir = tmp_path / "restore"
        summary = storage.fetch_bigfiles(index_path, out_dir, log=lambda message: None)
        assert summary["tidy_files"] == 1
        assert summary["raw_originals"] == 1
        restored_tidy = out_dir / "tidy" / "source=fad-bigfiles" / "area=a" / "part-000.parquet"
        restored_raw = out_dir / "raw" / "fad-bigfiles" / "full" / "2026" / "file.csv"
        assert restored_tidy.read_bytes() == b"parquet-payload"
        assert restored_raw.read_bytes() == raw_payload
        assert restored_raw.with_name("file.csv.source.json").exists()
        again = storage.fetch_bigfiles(index_path, out_dir, log=lambda message: None)
        assert again["tidy_files"] == 0 and again["tidy_skipped"] == 1
        assert again["raw_originals"] == 0 and again["raw_skipped"] == 1

        # Corrupt the published raw part and check the checksum failure.
        (server_root / "raw-part-001").write_bytes(b"tampered")
        restored_raw.unlink()
        with pytest.raises(storage.StorageError):
            storage.fetch_bigfiles(index_path, out_dir, tidy=False, raw=True, log=lambda message: None)
    finally:
        server.shutdown()
        server.server_close()


def test_rebuild_outputs_applies_storage_metadata(tmp_path):
    out_dir = tmp_path / "data"
    base_dir = out_dir / "base"
    base_dir.mkdir(parents=True)
    base_report = {
        "rows": 0,
        "sources": [{"source": "fad-bigfiles", "status": "ok", "rows": 0}],
        "files": [],
        "gaps": [],
        "raw_files": [],
        "raw": {},
        "changes": {},
        "summary": {},
        "dataset_files": [],
    }
    base_manifest = {
        "run_date": "2026-12-19",
        "datasets": [],
        "dataset_files": [],
        "raw_files": [],
        "rows": 0,
    }
    base_state = {"updated_at": "2026-12-19T00:00:00Z", "datasets": {}, "sources": {}}
    for name, payload in (("report.json", base_report), ("manifest.json", base_manifest), ("state.json", base_state)):
        (base_dir / name).write_text(json.dumps(payload), encoding="utf-8")
    bundle = {
        "report": {"source_reports": [], "files": [], "gaps": []},
        "datasets": [],
        "state": {"datasets": {}, "sources": {}},
        "dataset_files": [
            {
                "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
                "source": "fad-bigfiles",
                "area": "a",
                "rows": 10,
                "bytes": 100,
                "sha256": "abc",
            }
        ],
        "raw_files": [
            {
                "source": "fad-bigfiles",
                "url": "https://publisher.test/file.csv",
                "filename": "file.csv",
                "sha256": "rawsha",
                "bytes": 100,
                "kind": "sample",
                "raw_path": "data/raw/fad-bigfiles/chunk-0/2026/file.csv.sample",
                "metadata_path": "data/raw/fad-bigfiles/chunk-0/2026/file.csv.sample.source.json",
            }
        ],
        "rows": 10,
    }
    (out_dir / "bigfiles_bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    index = {
        "version": 1,
        "provider": "github_releases",
        "repository": "owner/repo",
        "download_command": storage.DOWNLOAD_COMMAND,
        "assets": [
            {"name": "tidy.tar", "url": "https://example.test/tidy.tar", "size": 100, "sha256": "archivesha"}
        ],
        "dataset_files": [
            {
                "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
                "storage": {
                    "asset": "tidy.tar",
                    "member": "tidy/source=fad-bigfiles/area=a/part-000.parquet",
                    "url": "https://example.test/tidy.tar",
                },
            }
        ],
        "raw_originals": [
            {
                "source": "fad-bigfiles",
                "filename": "file.csv",
                "sha256": "rawsha",
                "bytes": 100,
                "path": "data/raw/fad-bigfiles/full/2026/file.csv",
                "dataset": "raw-data",
                "rows": 10,
                "storage": {"url": "https://example.test/raw", "parts": []},
            }
        ],
    }
    storage.save_storage_index(out_dir / "bigfiles_storage.json", index)
    publish.rebuild_combined(out_dir)
    storage_cli.apply_storage_to_outputs(out_dir)
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    assert manifest["dataset_files"][0]["storage"]["url"] == "https://example.test/tidy.tar"
    assert manifest["raw_files"][0]["storage"]["url"] == "https://example.test/raw"
    assert manifest["bigfile_storage"]["tidy_files"] == 1
    assert report["raw"]["stored_originals"] == 1
    assert manifest["rows"] == 10


def test_month_validation_rejects_duplicate_archive_members_and_bad_counts():
    index = storage.default_storage_index("owner/repo")
    index["assets"] = [
        {
            "name": "tidy-a.tar",
            "kind": "tidy_archive",
            "url": "https://example.test/tidy-a.tar",
            "size": 10,
            "sha256": "a",
            "members_count": 2,
            "bytes": 4,
            "rows": 2,
        },
        {
            "name": "tidy-b.tar",
            "kind": "tidy_archive",
            "url": "https://example.test/tidy-b.tar",
            "size": 10,
            "sha256": "b",
            "members_count": 1,
            "bytes": 2,
            "rows": 1,
        },
    ]
    entry_a = {
        "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
        "source": "fad-bigfiles",
        "area": "a",
        "rows": 1,
        "bytes": 2,
        "sha256": "1",
        "storage": {
            "asset": "tidy-a.tar",
            "member": "tidy/source=fad-bigfiles/area=a/part-000.parquet",
        },
    }
    entry_b = {
        "path": "data/tidy/source=fad-bigfiles/area=a/part-001.parquet",
        "source": "fad-bigfiles",
        "area": "a",
        "rows": 1,
        "bytes": 2,
        "sha256": "2",
        "storage": {
            "asset": "tidy-a.tar",
            "member": "tidy/source=fad-bigfiles/area=a/part-000.parquet",
        },
    }
    index["dataset_files"] = [entry_a, entry_b]
    index["assets"] = [index["assets"][0]]
    with pytest.raises(StorageError, match="duplicate archive member"):
        month_snapshot._validate_storage_index_for_month(index)

    entry_b["storage"] = {
        "asset": "tidy-b.tar",
        "member": "tidy/source=fad-bigfiles/area=a/part-001.parquet",
    }
    index["dataset_files"] = [entry_a, entry_b]
    index["assets"] = [
        {
            "name": "tidy-a.tar",
            "kind": "tidy_archive",
            "url": "https://example.test/tidy-a.tar",
            "size": 10,
            "sha256": "a",
            "members_count": 2,
            "bytes": 4,
            "rows": 2,
        },
        {
            "name": "tidy-b.tar",
            "kind": "tidy_archive",
            "url": "https://example.test/tidy-b.tar",
            "size": 10,
            "sha256": "b",
            "members_count": 1,
            "bytes": 2,
            "rows": 1,
        },
    ]
    with pytest.raises(StorageError, match="does not match its 1 index entries"):
        month_snapshot._validate_storage_index_for_month(index)

    index["assets"][0]["members_count"] = 1
    index["assets"][0]["bytes"] = 2
    index["assets"][0]["rows"] = 1
    index["dataset_files"] = [entry_a, entry_b]
    index["assets"] = [index["assets"][0], index["assets"][1]]
    month_snapshot._validate_storage_index_for_month(index)


def test_rebuild_combined_keeps_superseded_datasets_separate(tmp_path):
    out_dir = tmp_path / "data"
    base_dir = out_dir / "base"
    base_dir.mkdir(parents=True)
    base_manifest = {
        "run_date": "2026-12-26",
        "datasets": [
            {
                "source": "fad-bigfiles",
                "area": "a",
                "dataset": "current",
                "period": "2026-12-26",
                "rows": 10,
                "status": "ok",
            }
        ],
        "dataset_files": [],
        "raw_files": [],
        "rows": 10,
    }
    base_report = {
        "rows": 10,
        "sources": [],
        "files": [],
        "gaps": [],
        "raw_files": [],
        "raw": {},
        "changes": {},
        "summary": {},
        "dataset_files": [],
    }
    base_state = {"updated_at": "2026-12-26T00:00:00Z", "datasets": {}, "sources": {}}
    for name, payload in (("report.json", base_report), ("manifest.json", base_manifest), ("state.json", base_state)):
        (base_dir / name).write_text(json.dumps(payload), encoding="utf-8")
    bundle = {
        "report": {
            "source_reports": [
                {"source": "fad-bigfiles", "status": "ok", "rows": 5}
            ],
            "files": [],
            "gaps": [],
        },
        "datasets": [
            {
                "source": "fad-bigfiles",
                "area": "a",
                "dataset": "older",
                "period": "2026-12-20",
                "rows": 5,
                "status": "ok",
            },
            {
                "source": "fad-bigfiles",
                "area": "a",
                "dataset": "zero",
                "period": "2026-12-18",
                "rows": 0,
                "status": "ok",
            },
        ],
        "superseded_datasets": [
            {
                "source": "fad-bigfiles",
                "area": "b",
                "dataset": "old",
                "period": "2026-12-18",
                "rows": 7,
                "status": "ok",
                "current": False,
                "superseded": True,
            }
        ],
        "state": {"datasets": {}, "sources": {}},
        "dataset_files": [
            {
                "path": "data/tidy/source=fad-bigfiles/area=a/part-000.parquet",
                "source": "fad-bigfiles",
                "area": "a",
                "rows": 5,
                "bytes": 1,
                "sha256": "x",
            }
        ],
        "raw_files": [],
        "rows": 5,
    }
    (out_dir / "bigfiles_bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    publish.rebuild_combined(out_dir)
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert [item["dataset"] for item in manifest["datasets"]] == ["current", "older", "zero"]
    assert manifest["datasets"][2]["status"] == "empty"
    assert manifest["sources"]["fad-bigfiles"]["datasets"] == 3
    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    assert report["summary"]["datasets_total"] == 3
    assert report["summary"]["datasets_ok"] == 2
    assert report["summary"]["datasets_not_ok"] == 1
    assert [item["dataset"] for item in manifest["superseded_datasets"]] == ["old"]
    assert manifest["superseded_dataset_count"] == 1
    assert manifest["superseded_dataset_rows"] == 7
    assert manifest["sources"]["fad-bigfiles"]["superseded_datasets"] == 1
    assert sum(int(item["rows"]) for item in manifest["datasets"]) == 15
    assert manifest["rows"] == 15
