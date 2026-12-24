# Monthly download snapshots (GitHub Releases)

Each month has one self-contained snapshot release tagged `month-YYYY-MM` (for example `month-2026-12`). It holds all tidy datasets, all raw originals (big and small), the manifest, the storage index, the report and the other small files needed to rebuild the repository's `data/` layout in one place.

### Download a whole month

From a clone of the repository, run:

```bash
pip install -r requirements.txt
python -m nhs_public_data.fetch_month --month 2026-12 --out-dir data
```

The command finds the `month-2026-12` release through the public GitHub API, downloads `monthly_index.json`, then downloads every asset listed there, verifies SHA-256 checksums, and rebuilds the same local layout as the repository plus the big-file downloads:

- small tidy parts (`data/tidy/...` except big externalized parts), small raw files, raw index, reference files, NOF files, base snapshot, big-file bundle and queue: restored from snapshot tar archives
- `manifest.json`, `bigfiles_storage.json`, `report.json`, `report.md` and `state.json`: downloaded as top-level metadata assets
- big tidy parts (`data/tidy/source=fad-bigfiles/...`) and full raw originals (`data/raw/fad-bigfiles/full/...` plus `.source.json` sidecars): downloaded from the month release and verified with the same checks as `fetch_bigfiles`

No GitHub token is needed for public downloads. The command can be run again safely: files that already exist and match their SHA-256 are skipped. Options include `--repository OWNER/NAME`, `--timeout` and `--attempts`; `--api-url` and `--asset-base-url` exist for GitHub Enterprise or test servers. `--out-dir` should be an empty folder for a clean restore.

`python -m nhs_public_data.fetch_bigfiles --out-dir data` still works as the lower-level big-file-only command, with `--tidy-only`, `--raw-only` and `--path PREFIX`. It does not download the small in-git files or the monthly metadata archive.

### What is in a month release

Every `month-YYYY-MM` release contains:

- **`monthly_index.json`** - the package index. It lists every metadata asset, snapshot archive, its members (path, bytes, SHA-256), every copied big asset and its release tag, plus sizes and SHA-256 checksums. It also holds a `snapshot_fingerprint` of the packaged data content (tidy parts, raw files and big assets), which ignores run dates and rewritten storage URLs. `fetch_month` reads this file first and checks every listed asset.
- **Metadata assets** - `manifest.json`, `bigfiles_storage.json`, `report.json`, `report.md`, `state.json`. The storage index, manifest and report are rewritten so their storage URLs and release tags point at the month release, not at the original `bigfiles-*` release.
- **Snapshot tar archives** - `snapshot-YYYY-MM-NNN.tar` files holding every small data file from `data/` that is not a big externalized file or top-level metadata: small tidy Parquet parts, small raw files and sidecars, `raw/index.json`, `reference/`, `nof/`, `base/`, `bigfiles_bundle.json` and `bigfiles_queue.json`. Tars are deterministic (fixed timestamps and owners) and split below 1.5 GB.
- **Big assets** - copies of every tidy archive and raw original part from `data/bigfiles_storage.json`, with the same asset names, bytes and SHA-256 checksums. They are copied into the month release so the month does not depend on another release staying present.

### Limits, splitting and overflow

GitHub Releases limits are **under 2 GiB per asset** and **at most 1,000 assets per release**; there is no per-release total size limit and no download bandwidth limit.

- Snapshot tar archives are split into numbered parts (`snapshot-YYYY-MM-000.tar`, `-001.tar`, ...) below 1.5 GB. Existing big tidy archives are packed below 1.5 GB and raw original parts below 1.8 GB; the build rejects any big asset at or above 2 GiB.
- If a single small file cannot fit in one snapshot archive (it would make the tar at or above 2 GiB), the build stops with an error instead of truncating it. Store that file as an externalized big asset first, then rebuild the month.
- If a month needs more than 1,000 assets, the build puts at most 1,000 assets in the primary `month-YYYY-MM` release (including `monthly_index.json`) and opens numbered overflow releases `month-YYYY-MM-part-2`, `month-YYYY-MM-part-3`, ... with up to 1,000 assets each. `monthly_index.json` stays in the primary release and records the release tag for every asset, so `fetch_month` downloads from all parts automatically. The current snapshot has 136 big assets, so one release is enough.

### Retention and storage cost

All month releases are kept by default; nothing is pruned automatically. Each month duplicates the big assets into its own release, so a month costs roughly **54-55 GB** (53.82 GB of big assets plus about 0.5-1 GB of small data and metadata; the exact total is in `monthly_index.json` and the run log). Keeping 12 months costs roughly **650 GB** of GitHub Release storage. GitHub currently allows this without a per-release total cap, but monitor account storage and release limits. If storage policy ever needs pruning, delete the oldest `month-YYYY-MM` release manually and keep the `bigfiles-*` releases; a month whose release is deleted can no longer be restored with `fetch_month`. Never delete `bigfiles-2026-12-19` unless every month release that copied its assets is also intentionally retired.

### Daily source check and month refresh

After a successful scheduled collect and publish in each UTC month, `.github/workflows/collect.yml` runs a `month` job that builds `month-YYYY-MM` if it does not exist yet. The first successful run in a month creates the release; later daily collects in that same month skip it.

`.github/workflows/build-month.yml` now runs **every day at 23:17 UTC**, after the daily main collect (05:17 UTC) and big-file collect (13:43 UTC). The new cron is `17 23 * * *` (it replaces the monthly-only `17 23 20 * *`). The daily run works in two stages:

1. **Cheap listing check first.** `python -m nhs_public_data.source_check` reads each source's public listing only: API listings, page links and HEAD metadata (file size, ETag, Last-Modified). It does not download data files. It compares what it sees with `data/source_check.json` (the stored manifest of per-source file URLs, sizes, dates and listing fingerprints from the last refresh) and with the current month release's `snapshot_fingerprint`. On the very first run it stores a baseline manifest instead of re-uploading an existing release. A full listing check of all sources can still take a while because the F&D and NHS Digital listings cover many pages, but it transfers no dataset files.
2. **Publish only when there really is new data.**
   - If no source listing and no committed snapshot changed, the run stops early with **"No new data"**. It publishes nothing, commits nothing and exits green. The run summary says nothing changed.
   - If a source has a new or changed file and the committed `data/` snapshot already holds new data (the normal case after the 05:17 UTC collect), the workflow rebuilds the current `month-YYYY-MM` release from that snapshot with `--replace`. It replaces changed assets in place, removes stale assets, updates the release title and body with the refresh date, updates `monthly_index.json` (`created_at`, `updated_at`, `snapshot_fingerprint`) and commits the updated `data/source_check.json`. The run summary lists the changed sources and files.
   - If a source has a new or changed file but the committed snapshot is still the same as the last release, the run does **not** publish a stale release. It reports the new files, calls the existing collection workflow (`collect.yml`, now also usable as a reusable workflow) to download them and rebuild the committed snapshot, and only then rebuilds the release. If the collection still does not change the snapshot, the refresh does not publish and says so.

Manual `workflow_dispatch` runs keep the `month` and `replace` inputs. A dispatch with a `month` or `replace=true` runs the manual build as before (with `--replace` or `--if-missing`); a dispatch with no inputs runs the same daily check. Older months are never touched or deleted. A scheduled run without new data does not take the release slot and does not change any release. The manual NOF derivation (`--derive-nof`) and ICB mapping rebuilds stay manual and are not part of this schedule. GitHub sets a release's original publish timestamp when the release is first created and does not change it on an in-place refresh; the current refresh date is in the release title and body and in `monthly_index.json`.

**New months and complete-month rule.** The pipeline has no rule that waits for a calendar month to be complete before a release exists. Its existing rule is: each source/area keeps only the newest published period it can read (older periods are skipped), missing cells are recorded as gaps, and nothing is invented. This change keeps that rule unchanged. When a source starts publishing files for a new month (for example month-2027-01 files during January), the daily listing check sees them, the daily collection downloads them as they arrive, and the daily refresh updates the current UTC month release (`month-YYYY-MM` for that UTC month) in place each day there is new data. It does not freeze a partial month as final, and it does not publish an older snapshot as if it were new. The previous UTC month release is left unchanged.

To build or rebuild a month manually (needs a token with `contents: write` in `GITHUB_TOKEN` or `GH_TOKEN`):

```bash
python -m nhs_public_data.storage_cli build-month --out-dir data --month 2026-12
python -m nhs_public_data.storage_cli build-month --out-dir data --month 2026-12 --if-missing
python -m nhs_public_data.storage_cli build-month --out-dir data --month 2026-12 --replace
```

The build reads the local `data/` snapshot and `data/bigfiles_storage.json`, stages the small snapshot archives, copies the big assets from their existing releases (downloading and re-uploading them one at a time), uploads `monthly_index.json` last, and on `--replace` removes stale assets left in that month's releases. Building copies the full big-file set (about 54 GB), so it needs a runner with enough time and disk; the scheduled job is allowed up to 360 minutes. This is why the real `month-2026-12` release was not built during the code change: it would re-upload about 54 GB of already published assets. The code and fixture tests prove the end-to-end build and restore instead.

### Source update rhythms and the monthly run

Collection stays daily at **05:17 UTC** (plus the big-file workflow at **13:43 UTC**); sources and schedules are unchanged. The month release is a complete package of the latest collected state, first built on the first successful publish in that UTC month and refreshed daily at 23:17 UTC only when the source check finds new data; it is not a separate collection. How each source's rhythm maps to it:

| Source | Update rhythm | How the monthly run maps to it |
| --- | --- | --- |
| NHS England statistical work areas | Most areas monthly; some weekly or daily | Daily collect picks up each new release; the month snapshot includes the latest collected period at the first successful publish in the month. |
| CQC | Monthly | Daily collect checks for the new monthly directory/ratings; included in that month's snapshot. |
| NHSBSA open data | Monthly, plus annual releases | Daily collect checks monthly and annual packages; included in the month snapshot. |
| ONS | Weekly, quarterly and annual depending on the release | Daily collect catches weekly and periodic releases; the month snapshot packages the latest files collected in the month. |
| UKHSA on GOV.UK | Monthly for HCAI, breastfeeding, child development and health visitor metrics; annual or quarterly for vaccine coverage, screening and surveys | Daily collect checks for new editions; the month snapshot includes the newest collected edition per topic. |
| OHID Fingertips | Varies by indicator; profiles refresh indicators as published | Daily collect fetches the latest data per indicator and area; the month snapshot freezes that latest set. |
| NHS Oversight Framework (NOF) | Quarterly | Daily collect checks for new quarters; the month snapshot includes the newest quarterly files collected. |
| NHS England Digital (NHS Digital) | Varies: monthly for MHSDS, Talking Therapies and some activity/workforce series; annual for others | Daily collect checks each series; the month snapshot includes the latest edition per series found that month. |
| Facts and Dimensions England pages (`fad-england`) | Monthly, aligned with the daily collection schedule; some pages vary by publisher | Daily collect pages and GOV.UK collections keep the newest edition; the month snapshot packages the latest collected files. |
| F&D open and no-data pages (`fad-open`) | Varies by catalogue publisher; retried with the daily crawl | Daily collect retries the catalogue; the month snapshot includes whatever those pages produced that month. |
| NOF inputs (`nof-inputs`) | Quarterly, refreshed from original publishers during daily collection | Daily collect updates the curated inputs; the month snapshot includes the latest collected input files. |
| `fad-bigfiles` big files | Monthly and annual files from original NHSBSA/ONS/F&D sources, plus any file added by the daily big-file workflow | Daily big-file collection (13:43 UTC) streams new big files into Releases; the month snapshot copies the current `bigfiles_storage.json` assets into the month release. |

The month release is checked automatically every day at 23:17 UTC and refreshed in place only when a source listing and the committed snapshot show new data. A source that updates later in the month is picked up by the next daily collect and appears in that day's refresh; only the current UTC month release is refreshed, and older months are kept unchanged. Use `build-month --replace` (or a manual dispatch with `replace=true`) to refresh the current month at any time.

