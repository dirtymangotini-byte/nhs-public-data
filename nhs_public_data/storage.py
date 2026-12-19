"""Big-file storage in GitHub Releases: public facade.

Submodules hold the implementation:

* ``storage_core``: index, metadata and shared constants
* ``storage_archive``: tidy tar packing
* ``storage_client``: Releases API client
* ``storage_upload``: raw original and local large part upload
* ``storage_chunk``: one big-file workflow chunk upload
* ``storage_remote``: artifact Range reader and download helpers
* ``storage_migrate_tidy`` / ``storage_migrate_raw``: migration from git/artifacts
* ``storage_fetch``: ``fetch-bigfiles`` downloader
"""

from __future__ import annotations

from .storage_archive import (
    tidy_archive_specs,
    write_tidy_tar_http,
    write_tidy_tar_local,
)
from .storage_chunk import store_chunk_outputs
from .storage_client import GitHubReleaseClient
from .storage_core import (
    API_URL,
    BIG_SOURCE,
    BIG_TIDY_PART_MIN_BYTES,
    DEFAULT_REPOSITORY,
    DOWNLOAD_COMMAND,
    RAW_PART_MAX_BYTES,
    RELEASE_BODY,
    RELEASE_TITLE,
    STORAGE_INDEX_NAME,
    STORAGE_PROVIDER,
    TIDY_ARCHIVE_MAX_BYTES,
    StorageError,
    _headers,
    _write_partial,
    apply_storage_metadata,
    asset_url,
    default_repository,
    default_storage_index,
    default_token,
    finalize_storage_index,
    load_storage_index,
    local_path_for,
    member_name,
    merge_storage_index,
    raw_full_path,
    raw_full_path_map,
    save_storage_index,
    should_externalize,
    storage_summary,
)
from .month_snapshot import (
    build_month_snapshot,
    fetch_month,
    month_download_command,
    month_release_tag,
    rewrite_storage_index_for_month,
    validate_month,
)
from .storage_fetch import fetch_bigfiles
from .storage_migrate_raw import migrate_raw_artifact
from .storage_migrate_tidy import migrate_tidy_to_release
from .storage_remote import (
    RemoteRangeFile,
    find_run_artifact,
    resolve_artifact_zip_url,
)
from .storage_upload import (
    store_large_tidy_local,
    upload_raw_original_from_stream,
)

__all__ = [
    "API_URL",
    "BIG_SOURCE",
    "BIG_TIDY_PART_MIN_BYTES",
    "DEFAULT_REPOSITORY",
    "DOWNLOAD_COMMAND",
    "GitHubReleaseClient",
    "RAW_PART_MAX_BYTES",
    "RELEASE_BODY",
    "RELEASE_TITLE",
    "RemoteRangeFile",
    "STORAGE_INDEX_NAME",
    "STORAGE_PROVIDER",
    "StorageError",
    "TIDY_ARCHIVE_MAX_BYTES",
    "apply_storage_metadata",
    "asset_url",
    "build_month_snapshot",
    "default_repository",
    "default_storage_index",
    "default_token",
    "fetch_bigfiles",
    "fetch_month",
    "finalize_storage_index",
    "find_run_artifact",
    "load_storage_index",
    "local_path_for",
    "member_name",
    "merge_storage_index",
    "migrate_raw_artifact",
    "migrate_tidy_to_release",
    "month_download_command",
    "month_release_tag",
    "raw_full_path",
    "raw_full_path_map",
    "resolve_artifact_zip_url",
    "rewrite_storage_index_for_month",
    "save_storage_index",
    "should_externalize",
    "storage_summary",
    "store_chunk_outputs",
    "store_large_tidy_local",
    "tidy_archive_specs",
    "upload_raw_original_from_stream",
    "validate_month",
    "write_tidy_tar_http",
    "write_tidy_tar_local",
]
