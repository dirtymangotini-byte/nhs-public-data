# NHS public data

Python pipeline that collects publicly available NHS and health data into one normalised dataset with source links.

It discovers and downloads published tables from NHS England statistical work areas, CQC ratings and locations, NHSBSA open data, ONS health releases, UKHSA publications on GOV.UK, OHID Fingertips profiles, NHS England Digital (NHS Digital) statistical publications, the NHS Oversight Framework (NOF) quarterly trust data and league tables, and the live Facts and Dimensions (F&D) catalogue's remaining England health-related source pages, then writes a raw layer and one tidy long Parquet dataset, a JSON manifest, a state file and a run report. Every tidy row keeps the source URL and the SHA-256 checksum of the file it came from. A GitHub Actions workflow runs it every morning (UK time) and commits updated outputs only when they change. A separate daily refresh checks source listings every day at 23:17 UTC and refreshes the current month release only when there is new data.

This repo is the collection layer for [nhs-provider-atlas](https://github.com/dirtymangotini-byte/nhs-provider-atlas). The atlas stays a presentation app and reads the committed snapshot from here.

## What it collects

| Source | What | Access method |
| --- | --- | --- |
| **NHS England** | Every statistical work area under [statistical-work-areas](https://www.england.nhs.uk/statistics/statistical-work-areas/): A&E, ambulance, beds, cancer waiting times, RTT, diagnostics, community services, discharge delays, vaccinations, mental health, maternity, screening and more. Latest published period per area. | WordPress JSON index (`/statistics/wp-json/wp/v2/pages`); data files downloaded directly. HTML pages are WAF-blocked and are not scraped. |
| **CQC** | Care directory (locations) and latest ratings (locations and providers). | Newest directory CSV and ratings ODS linked from [using CQC data](https://www.cqc.org.uk/about-us/transparency/using-cqc-data). |
| **NHSBSA** | Curated official statistics packages on the [NHSBSA open data portal](https://opendata.nhsbsa.net/): dental statistics and activity, dispensing data, prescription cost analysis, pharmacy vaccinations, overseas cost recovery, HRT PPC. | CKAN API and direct CSV downloads. |
| **ONS** | Health-related releases: weekly deaths (region, local authority, health board, age and sex), personal well-being, life expectancy, healthy life expectancy (male and female), avoidable mortality, suicides, population estimates, health accounts, children's well-being, care-worker earnings. | ONS beta API, CSV + CSVW column metadata, plus curated ONS CSV/XLSX releases. Newest period per dataset. |
| **UKHSA** | Healthcare-associated infections (C. difficile, E. coli, MRSA, MSSA, Klebsiella, P. aeruginosa bacteraemia), notifiable diseases last 52 weeks, HPV / Td-IPV / MenACWY vaccine coverage, NHS population screening KPIs, breastfeeding, child development at 2 to 2.5 years, oral health surveys, health visitor service delivery metrics. | GOV.UK search and content APIs; newest matching publication and its data attachments. HCAI keeps the newest month per organism; other topics keep the newest year. |
| **OHID Fingertips** | Mortality, obesity / physical activity / nutrition, sexual and reproductive health, wider determinants, National GP Profiles. | Fingertips API: profile groups, latest data for child areas, indicator names and metadata. Local authorities for the first four profiles; ICBs for National GP Profiles. |
| **NHS England Digital (NHS Digital)** | Curated statistical work areas: hospital activity (admitted patient care, outpatient activity, A&E activity and monthly A&E attendances/emergency admissions), mental health (MHSDS, NHS Talking Therapies, out of area placements), community and primary care (GP workforce, GP appointments, dental, ophthalmology, community services), prescribing and medicines, workforce and earnings, adult social care activity and finance, and quality and outcomes (QOF, NHS Outcomes Framework). Latest edition per series, CSVs and XLSX/XLS/ODS/ZIP workbooks. | Playwright headless Chromium: series page -> Latest statistics edition -> data file links on `files.digital.nhs.uk`, with one-level Data sets chapter pages where used. If the direct Cloudflare challenge does not clear on a hosted runner, discovery reads the same pages through the public NHSD mirror (`nhsd-proxy.openprescribing.net`) in the same Chromium session; recorded URLs stay on `digital.nhs.uk` and downloads use `files.digital.nhs.uk`. CI installs and caches Chromium. |
| **NHS Oversight Framework (NOF)** | Quarterly trust data (acute, ambulance, mental health and community; older files use `non-acute-hospital`) and trust league tables for every linked quarter, plus metric definitions and the methodology manual URL. | WordPress REST JSON fallback for the current metadata page, archive document and quarter long-read pages (the HTML pages are WAF-blocked); CSV files downloaded directly from `/wp-content/uploads/YYYY/MM/`. Older files without a `Quarter` column take the quarter from the linking page; a newer cumulative file wins over older repeated quarters. |
| **Facts and Dimensions England pages (`fad-england`)** | Remaining England health-related source pages from the live Facts and Dimensions catalogue that are not already held by the other sources: ONS releases, GOV.UK statistics collections, NHS England statistical pages, NHSBSA statistical collections and plain HTML publication pages. | Adapter per source page: ONS page links, GOV.UK content API attachments, NHS England WordPress REST page bodies, NHSBSA collection publication pages and generic HTML data links. No row cap or per-page file cap. GOV.UK collections keep the newest published edition of each table series (older editions remain on GOV.UK and are counted as superseded). Files over the main-run routing guard (300 MB, or compressed workbooks/ZIPs over 20 MB) are queued with URL and size for the scheduled big-file workflow; nothing is dropped. |
| **F&D open and no-data pages (`fad-open`)** | The 452 open catalogue source pages plus the retried no-data, failed and no-data-on-page entries (192 pages: Geoportal, NHS Digital via mirror, Nomis, ONS/OBR, NIHR, EES, CKAN, NHSBSA, OS Open Names, HTML pages). | Same page adapters as `fad-england`, in a parallel job. Files over the routing guard go to the big-file workflow. |
| **F&D big files (`fad-bigfiles`)** | All 46 files over the main-run guard (29 NHSBSA resources up to about 7.5 GB and 17 F&D compressed workbooks/ZIPs over 20 MB, about 21.85 GB total), plus any new file routed to it. | Separate scheduled workflow `.github/workflows/collect-big.yml`: 8 parallel chunks balanced by file size, streaming download and row-by-row parse with no file guard or row cap. Big tidy Parquet parts and full raw originals are uploaded to GitHub Releases (see [Big-file storage](#big-file-storage-github-releases)); a merge job joins only metadata and small samples into git. Raw files keep prefix samples in git with URLs and SHA-256. |

See [docs/sources.md](docs/sources.md) for the access method, selection rules and known gaps for each source.

## Outputs

Everything is written under `data/`:

- `data/raw/` - the untouched record: original downloaded files, one folder per source and period, exactly as published and not parsed. Each file has a `.source.json` sidecar with its source URL, fetch date and SHA-256. `data/raw/index.json` lists every raw file. Small files are committed in full; large files are committed as a size-capped prefix sample so the repository stays small. The full originals of the big-file source (`fad-bigfiles`) are stored in GitHub Releases (see [Big-file storage](#big-file-storage-github-releases)); every raw file's URL, checksum and storage location are recorded in the manifest and storage index.
- `data/tidy/` - the consistent schema built from the raw files: one tidy long Parquet dataset (zstd), partitioned by `source=.../area=.../part-NNN.parquet`. Parts rotate at 500,000 rows so no file grows unbounded. The folder is replaced only after a clean finish. Small parts stay in git; `fad-bigfiles` parts and any part of 50 MB or more are stored in GitHub Releases and downloaded with `fetch-bigfiles`.
- `data/manifest.json` - small index: run date, row counts, schema, source URLs, periods, checksums, `raw_files` (path, URL, fetch date, SHA-256, published bytes, storage location for stored full originals) and `dataset_files` (path, source, area, rows, bytes, SHA-256 and storage location for every part).
- `data/bigfiles_storage.json` - index of the big files kept outside git: Release tag and asset URL, asset size and SHA-256, tar member or raw part list, dataset, area, rows and the full-original path. `fetch-bigfiles` reads this index.
- `data/state.json` - per-dataset state (source URLs, file checksums, rows, periods, status) used for change detection and regression checks.
- `data/report.json` / `data/report.md` - what succeeded, what was empty and why, what failed, unsourceable sources and gaps.
- `data/reference/facts_and_dimensions_coverage.json` / `.csv` / `.md` - per-entry coverage report for every live F&D catalogue entry: source URL, status (`collected_now`, `already_held`, `no_data_found`, `cannot_collect`, `too_big`, `open`), datasets and rows added, total rows held, reason and oversize gap files with URL and size. Generated after every full collection run.
- `data/reference/nof_metrics.json` - NOF metric definitions (`Metric_ID`, domain, sub-domain, description, units, reporting dates, quarters and source URLs) and the methodology manual URL.
- `data/nof/` - derived NOF outputs kept separate from published NOF rows: `derived.parquet` (same 18-column schema, `source=nhs-oversight-framework-derived`), `comparison.csv` (published vs derived by trust and quarter), `derivation_registry.json` (formula, numerator, denominator, period mapping, source dataset/file, match rate and definitional gaps for every published Metric_ID and every atlas NOF measure) and `unverified_metrics.json` (the unverified, not built list with reasons, plus the unverified legacy-rule 2026/27 metrics listed separately under `rule_not_published_metrics` and the three published flags with no base data recorded separately under `published_flags_no_base_data`), and `not_built_evidence.md` (one line per still-unbuilt metric with the checked publisher pages, dates and missing item).

### Raw and tidy layers

- **Raw** (`data/raw/...`) is the untouched record: the original file bytes exactly as downloaded, kept for provenance and re-parsing.
- **Tidy** (`data/tidy/...`) is the consistent schema built from the raw files: the same 18 columns for every source, with gaps recorded rather than invented.

### Schema

One row is one published value for one organisation, metric and period. Blank cells, dashes, `NA`, `[c]` and similar markers are never turned into zero; they are left out and counted as gaps. Published zeros stay zero. Nothing is invented or filled in.

There are 18 columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `source` | string | `nhs-england`, `cqc`, `nhsbsa`, `ons`, `ukhsa`, `ohid-fingertips`, `nhs-digital`, `nhs-oversight-framework`, `fad-england` (and `nhs-oversight-framework-derived` in `data/nof/derived.parquet`) |
| `area` | string | Work area slug, CQC dataset name or NHSBSA package name |
| `dataset` | string | Source table or file family |
| `period` | string | Published period label, e.g. `2026-10`, `2026-27 Q2`, `2026-W25` |
| `period_start` / `period_end` | string | ISO dates for the period, when the period has a known range |
| `period_type` | string | `month`, `quarter`, `year`, `week`, `day`, `range` |
| `org_code` / `org_name` | string | Organisation or geography identifier and name as published |
| `geography_level` | string | `provider`, `icb`, `region`, `local_authority`, `national`, ... |
| `metric` | string | Column or row label for the value, e.g. `Gt 00 To 01 Weeks SUM 1` |
| `dimensions` | string | Compact JSON of remaining breakdown columns (treatment function, commissioner, age, sex, sheet, ...) |
| `value` | double | Numeric published value, null when the value is text (`value_text` is then set) |
| `value_text` | string | Published text value (for example a CQC rating like `Good`) |
| `unit` | string | Unit read from the header or inferred from whole numbers (`count`, `percent`, ...) |
| `source_url` | string | Exact URL of the file the row came from |
| `source_file_sha256` | string | SHA-256 of the downloaded file |
| `fetched_at` | string | UTC ISO timestamp when the file was fetched or revalidated |

## How the atlas reads it

Do not hard-code cell positions or scrape the source again. Read the manifest, the raw files and the Parquet parts:

1. Fetch `data/manifest.json` (raw URL `https://raw.githubusercontent.com/dirtymangotini-byte/nhs-public-data/main/data/manifest.json`).
2. Use `dataset_files` (or the `datasets` map) to choose tidy parts. Each entry has `path`, `source`, `area`, `rows`, `bytes` and `sha256`.
3. Use `raw_files` to find the original file for a source and period. Each entry has `raw_path`, `url`, `fetched_at`, `sha256`, `bytes`, `kind` (`original` or `sample`) and `published_bytes`.
4. Use each `path` relative to the repo root (for example `data/tidy/source=.../part-000.parquet` or `data/raw/...`), fetch it from `https://raw.githubusercontent.com/dirtymangotini-byte/nhs-public-data/main/<path>`, or read it directly when the repo is cloned.
5. Read the Parquet parts and filter on `source`, `area`, `dataset`, `period`, `metric`, `org_code` or `geography_level`.

```python
import json
import pandas as pd
import pyarrow.parquet as pq
from pathlib import Path

manifest = json.loads(Path("data/manifest.json").read_text())
parts = [Path(item["path"]) for item in manifest["dataset_files"]]  # e.g. data/tidy/source=.../part-000.parquet
tables = [pq.read_table(part).to_pandas() for part in parts]
df = pd.concat(tables, ignore_index=True)
```

For big files stored outside git, read `data/bigfiles_storage.json` or the `storage` field on the manifest entry, then run `python -m nhs_public_data.fetch_bigfiles --out-dir data` once to rebuild the local tidy and raw files with verified checksums. Small files in git stay where they are and need no download.

Useful manifest fields:

- `run_date` - UTC date of the run.
- `dataset_path` (`data/tidy`), `raw_path` (`data/raw`), `raw_index_path`, `dataset_format`, `raw_format`, `dataset_file_count`, `raw_file_count`.
- `dataset_files` - list of Parquet parts with `path`, `source`, `area`, `rows`, `bytes`, `sha256`.
- `raw_files` - list of raw files with `raw_path`, `metadata_path`, `url`, `fetched_at`, `sha256`, `bytes`, `kind`, `published_bytes`, `published_sha256`.
- `raw_summary` - counts of full files, samples and metadata-only entries, committed bytes and the raw policy.
- `dataset_sha256` - fingerprint over all part checksums; changes when any published value changes.
- `dataset_bytes`, `rows`.
- `schema` - column names in order, with `schema_types`.
- `datasets` - current per dataset: `source`, `area`, `dataset`, `status`, `rows`, `tables`, `files`, `periods`, `source_urls`, `source_files`, `file_sha256`, `license`, `update_rhythm`, `notes`, `current`. Their `rows` sum to the file-backed `rows`. Superseded history is kept in `superseded_datasets` (`current: false`, `superseded: true`) and is not part of that total.
- `sources` - per source summary (`areas_total`, `areas_ok`, `areas_empty`, `areas_failed`, `rows`, ...).
- `periods` - sorted distinct period labels in the snapshot.
- `unsourceable` - sources that cannot be reached unattended, with reason and probe URL.

## Run it

Requires Python 3.10+.

```bash
pip install -r requirements.txt
python -m nhs_public_data collect
```

Default output is `data/` and cache is `.cache/downloads` (gitignored). One command runs all sources.

Useful options:

```bash
python -m nhs_public_data collect --sources nhs-england,cqc --area-filter rtt
python -m nhs_public_data collect --sources ukhsa,ohid-fingertips
python -m nhs_public_data collect --source-row-cap ukhsa=1000000
python -m nhs_public_data collect --dry-run
python -m nhs_public_data collect --refresh          # ignore cache, download again
python -m nhs_public_data collect --max-file-mb 0    # no file-size guard
python -m nhs_public_data collect --nhs-digital-max-file-mb 1024
python -m nhs_public_data collect --raw-full-mb 1 --raw-total-mb 24 --raw-sample-kb 32 --raw-sample-total-mb 12
```

Exit codes: `0` success, `1` fatal error, `2` regression detected (a dataset dropped sharply, a download failed, or rows disappeared without a same-area replacement at the same or a later period). Datasets replaced by a newer period in the same source and area are recorded as superseded, not as regressions. A regression prevents the workflow from committing the snapshot and fails the job visibly.

The download cache stores the body, SHA-256, ETag, Last-Modified, fetch time and status per URL. Reruns make conditional requests where the server gave a validator and reuse unchanged files. Requests are sequential, with a clear user agent, a 0.5 s delay, timeouts and retries with backoff on 429/5xx.

## Big-file storage (GitHub Releases)

Git history is not a good place for multi-gigabyte data, so the big data lives in **GitHub Releases attached to this repository**. This needs no new account, no payment and no new secret: the existing workflow token has write access and release downloads are public.

GitHub Releases limits (checked against GitHub's documentation): each asset must be **under 2 GiB**, and a release can hold **up to 1,000 assets**, with **no limit on the total size of a release or on download bandwidth**. The current migration fits in one release with far fewer than 1,000 assets. If a future release ever approaches 1,000 assets, a new release tag is opened automatically by `store-large` / `collect-big` (each run uses its own tag `bigfiles-<run_id>`).

What is stored in Releases:

- **Big tidy Parquet parts** (`fad-bigfiles`, and any future tidy part at or above 50 MB), packed into uncompressed tar archives per source and area, each below 1.5 GB. `data/bigfiles_storage.json` records each archive URL, size, SHA-256 and the member path of every Parquet file, with its rows and file SHA-256.
- **Full raw originals** for `fad-bigfiles` (all 107 cached originals, about 40.6 GB: NHSBSA CSV resources, ONS/GLA ZIPs and F&D workbooks), split into parts below 1.8 GB. Each part has its own SHA-256, and the index records the SHA-256 of the whole original, its dataset and rows, and the path where it is restored under `data/raw/fad-bigfiles/full/`.

Small files stay in git as before. Workflows upload new big files to Releases and commit only metadata, indexes and small samples (`collect-big.yml`, `collect.yml`, `publish-big.yml`, `publish-snapshot.yml`). Old big files that were in git history were removed by a history rewrite (see the size note below).

### Download the big files

From a clone of the repository, run:

```bash
pip install -r requirements.txt
python -m nhs_public_data.fetch_bigfiles --out-dir data
```

The command reads `data/bigfiles_storage.json`, downloads the indexed release assets from their public GitHub URLs with plain Python (`requests`), verifies every archive, member, part and whole-original SHA-256, and rebuilds the same local layout:

- tidy parts: `data/tidy/source=fad-bigfiles/area=.../part-NNN.parquet`
- raw originals: `data/raw/fad-bigfiles/full/<period>/<filename>` plus a `.source.json` sidecar

It is safe to run again: files that are already present and match their SHA-256 are skipped. Useful options: `--tidy-only`, `--raw-only`, and `--path PREFIX` (repeatable, only files whose path or filename contains that text). Big tidy output needs about 13.2 GB of free disk and big raw originals need about 40.6 GB more. No GitHub token is needed for downloads because the repository and its releases are public.

### Repository size and git history

Earlier big-file runs (commits `8555cd7`..`29aa37b`) committed about 13.2 GB of big Parquet to git history. On 27 December 2026 the repository history was rewritten with `git filter-repo` to remove historical payloads (`data/tidy/source=fad-bigfiles/**` and older versions of data files) from all commits while keeping the current tree unchanged. A fresh full clone went from about **18.15 GB** to **4.45 GB** (GitHub recommends repositories stay under 5 GB; the hard limit is 100 GB). The rewrite replaced `main` with `47ec89a60e8097b8d1bd048009a3564fe0db8fda` and rewrote all 11 release tags to new SHAs; the old commit and tag objects are gone. Existing clones and pins to old commits or tags no longer match the remote: **reclone the repository**, or rebase local work onto the rewritten `main`, before you pull or push. All GitHub Releases and their assets are unchanged.

## Monthly download snapshots (GitHub Releases)

Each month has one self-contained snapshot release tagged `month-YYYY-MM` (for example `month-2026-12`), holding all tidy datasets, all raw originals (big and small), the manifest, the storage index, the report and the other small files needed to rebuild `data/`. Full guide: [docs/monthly_snapshots.md](docs/monthly_snapshots.md).

### Download a whole month

```bash
pip install -r requirements.txt
python -m nhs_public_data.fetch_month --month 2026-12 --out-dir data
```

This finds the release through the public GitHub API, downloads `monthly_index.json` and every listed asset, verifies SHA-256 checksums, and rebuilds the repository `data/` layout plus big files. It needs no token for public downloads and skips files already matching their checksum. `python -m nhs_public_data.fetch_bigfiles --out-dir data` remains the lower-level big-file command (`--tidy-only`, `--raw-only`).

### Naming, contents, limits and retention

- **Naming:** `month-YYYY-MM` is primary; if a month exceeds 1,000 assets, numbered releases `month-YYYY-MM-part-2`, `-part-3`, ... hold the overflow. `monthly_index.json` stays in the primary release and gives the release tag for every asset, so `fetch_month` follows all parts. The current snapshot has 136 big assets, so one release fits.
- **Contents:** `monthly_index.json`; metadata assets `manifest.json`, `bigfiles_storage.json`, `report.json`, `report.md`, `state.json`; deterministic snapshot tars `snapshot-YYYY-MM-NNN.tar` of small tidy/raw files, references, NOF files, base snapshot, bundle and queue; and copies of every big tidy archive and raw original part with the same names and checksums. Storage URLs in the index, manifest and report point at the month release.
- **Limits:** each asset must be under 2 GiB and each release holds at most 1,000 assets. Snapshot tars split below 1.5 GB; big tidy archives are below 1.5 GB and raw parts below 1.8 GB; the build rejects any asset at or above 2 GiB. A single small file too large to fit one tar stops the build; externalize it as a big asset first. Overflow beyond 1,000 assets uses the numbered `-part-N` releases above.
- **Retention and cost:** all month releases are kept; nothing is pruned automatically. Each month copies the big assets and costs roughly **54-55 GB** (53.82 GB big assets plus small data and metadata), so 12 months cost roughly **650 GB**. If pruning is ever needed, delete the oldest `month-YYYY-MM` release manually and keep `bigfiles-*`; deleting a month removes `fetch_month` access for it. Keep `bigfiles-2026-12-19` unless every month release that copied its assets is also retired.
- **Automatic build and refresh:** after a successful scheduled collect and publish in each UTC month, the `month` job in `.github/workflows/collect.yml` runs `storage_cli build-month --if-missing` for the current UTC month to create the release. `.github/workflows/build-month.yml` runs **every day at 23:17 UTC** (cron `17 23 * * *`, after the main collect at 05:17 UTC and big-file collect at 13:43 UTC) and on manual dispatch with the `month` and `replace` inputs. The daily run first does a cheap source listing check (`python -m nhs_public_data.source_check`) of file URLs, dates, sizes, ETags and listing hashes without downloading data files, compared with `data/source_check.json` and the release's `snapshot_fingerprint`. With no new data it stops early, publishes nothing, commits nothing and exits green. When new data exists it rebuilds the current `month-YYYY-MM` release from the committed snapshot with `--replace`, replaces changed assets in place, removes stale assets, refreshes the release title, body and `monthly_index.json` date, and keeps older months. If the listing changed but the snapshot is stale, it runs the existing collection workflow to download the new files first and never publishes a stale release. Manual build/rebuild (needs `contents: write`): `python -m nhs_public_data.storage_cli build-month --out-dir data --month 2026-12 [--replace]`. The build copies about 54 GB one asset at a time and allows up to 360 minutes.
- **Real `month-2026-12` not built now:** it would re-upload about 54 GB of already published assets, so code and fixture tests prove the end-to-end build and restore; the next scheduled collect after merge creates that month's release if missing.

### Source update rhythms and the monthly run

Collection stays daily at **05:17 UTC** (big files at **13:43 UTC**); sources and schedules are unchanged. The month release packages the latest collected state at the first successful publish in that UTC month, not a separate collection:

| Source | Update rhythm | Mapping to the monthly run |
| --- | --- | --- |
| NHS England work areas | Mostly monthly; some weekly/daily | Daily collect; included in that month's snapshot at first publish. |
| CQC | Monthly | Daily collect; included in that month's snapshot. |
| NHSBSA open data | Monthly plus annual | Daily collect; included in that month's snapshot. |
| ONS | Weekly, quarterly or annual | Daily collect catches each release; packaged that month. |
| UKHSA on GOV.UK | Monthly for HCAI, breastfeeding, child development, health visitors; annual/quarterly for vaccines, screening, surveys | Daily collect; newest collected edition per topic is in the month snapshot. |
| OHID Fingertips | Varies by indicator; refreshed as published | Daily collect fetches the latest values; month snapshot freezes them. |
| NHS Oversight Framework | Quarterly | Daily collect checks new quarters; month snapshot takes the latest. |
| NHS Digital | Varies: monthly for MHSDS, Talking Therapies and some series; annual for others | Daily collect; latest edition per series in the month snapshot. |
| F&D England pages (`fad-england`) | Monthly, aligned with daily collection; some pages vary | Daily collect keeps newest editions; packaged in the month snapshot. |
| F&D open/no-data pages (`fad-open`) | Varies by publisher; retried daily | Daily collect retries; whatever is collected goes in the month snapshot. |
| NOF inputs (`nof-inputs`) | Quarterly, refreshed from original publishers during daily collection | Daily collect updates inputs; month snapshot takes the latest. |
| `fad-bigfiles` big files | Monthly and annual original-source files, plus daily big-file additions | Daily big-file collect streams to Releases; month snapshot copies current `bigfiles_storage.json` assets. |

The release is checked every day at 23:17 UTC and refreshed in place only when a source listing and the committed snapshot show new data. Later same-month source updates are picked up by the next daily collect and the next daily refresh; older months are never changed. The pipeline has no separate complete-month gate: it keeps the newest published period per source/area and records gaps, so a new month's release is refreshed as files arrive rather than frozen as final. Use `build-month --replace` (or a manual dispatch with `replace=true`) to refresh the current month manually at any time.

## Tests

```bash
python -m pytest -q
```

Tests cover period parsing, value normalisation (zeros, null markers, numeric parsing), raw publishing (full files, samples, sidecars), source discovery/selection logic (NHS England work area parse, NHSBSA, ONS, UKHSA, OHID and NHS Digital edition/file selection, F&D England page adapters and coverage classification, blocked and oversize file accounting, licence retention, manifest/state round trip, Parquet writer), and the NOF source (WordPress REST discovery, missing `Quarter` fallback, duplicate-quarter handling, league tables, metric definitions) and NOF derivation (same-period comparison, match rate, derived-vs-published separation, unverified registry).

## Schedule

`.github/workflows/collect.yml` runs at **05:17 UTC every day** (early morning UK time, after the previous day's NHS England, CQC, NHSBSA, ONS, UKHSA, OHID and NHS Digital publications) and on manual `workflow_dispatch`. It runs the main collection, the `fad-open` pages and the GOV.UK F&D pages in three parallel jobs, then a publish job merges their artifacts with the stored base snapshot and the big-file bundle, moves any new tidy part of 50 MB or more to GitHub Releases (`store-large`), runs the tests and commits `data/` only when something changed. The commit step fetches and rebases onto the latest `main` before each push and retries once on rejection. No secrets are stored. Manual test runs can pass a `sources` subset or `dry_run`; those runs do not commit outputs.

`.github/workflows/collect-big.yml` runs at **13:43 UTC every day** and on manual dispatch. Eight parallel chunk jobs stream the big-file queue with no size guard or row cap; each chunk uploads its big tidy parts and full raw originals to GitHub Releases (`store-chunk`, release tag `bigfiles-<run_id>`) and uploads only metadata and small samples as workflow artifacts. A merge job joins the chunk metadata into `data/bigfiles_storage.json`, `data/bigfiles_bundle.json` and the combined outputs, then commits small files with `commit_snapshot.py` (batched push with fetch, rebase and retry).

`.github/workflows/store-bigfiles.yml` is the one-off migration workflow that moved the existing big tidy files and the raw originals from the `big-raw-50401810327-{0..7}` workflow artifacts into GitHub Releases, wrote `data/bigfiles_storage.json`, rebuilt the combined outputs and removed `data/tidy/source=fad-bigfiles` from the git tree. `.github/workflows/publish-big.yml` and `.github/workflows/publish-snapshot.yml` are manual recovery workflows for existing run artifacts; they also store any large local tidy parts in Releases.

`.github/workflows/build-month.yml` runs **every day at 23:17 UTC** (cron `17 23 * * *`) and on manual dispatch (with `month` and `replace` inputs). The daily run checks source listings without downloading data files; it skips rebuilds and publishes nothing when there is no new data, and otherwise refreshes the current month release in place with `--replace`. Manual dispatches that pass `month` or `replace=true` keep the old manual build behaviour (`--replace` or `--if-missing`). The manual NOF derivation and ICB mapping rebuilds are not scheduled. `.github/workflows/collect.yml` keeps its daily 05:17 UTC schedule and is also usable as a reusable workflow so the refresh can download new files before publishing.

`.github/workflows/ci.yml` runs the test suite on pushes and pull requests to `main`. It also caches and installs Chromium with Playwright.

## Current snapshot

Snapshot from **18 December 2026** (full collection run finished `2026-12-18T11:48:52Z` in GitHub Actions, 9,603 seconds):

- **265,672,525 rows** across **1,036 datasets with rows** (1,269 tracked datasets, including 225 empty and 8 failed) in **689 Parquet files** (764,257,217 bytes, about 728.9 MiB), with **0 regressions**.
- **1,010 raw files** are published under `data/raw/`: **351 full originals**, **384 size-capped samples** and **275 metadata-only entries** (37,697,576 bytes, about 36.0 MiB). Every raw file is listed in `data/manifest.json` with its source URL, fetch date and SHA-256; the full original of every sample stays in the run cache.
- **10 of 10 sources finished ok.** Two sources reached their row caps: NHSBSA (669,861 rows over the cap) and `fad-england` (168,893 rows over the cap).
- Every tidy row has its source URL, source file SHA-256 and fetch timestamp.

| Source | Status | Rows | Datasets | Coverage |
| --- | --- | ---: | ---: | --- |
| NHS England | ok | 51,464,616 | 143 | 63 work areas: 52 with data, 11 empty |
| CQC | ok | 396,190 | 2 | Locations directory and latest ratings |
| NHSBSA | ok | 15,000,000 | 63 | Row cap reached (669,861 rows over cap); 29 files over the 300 MB guard listed as gaps |
| ONS | ok | 767,448 | 17 | Health-related ONS releases, including the suicide workbook with 136,861 rows |
| UKHSA | ok | 260,000 | 10 | HCAI monthly (6 organisms, October 2026), notifiable diseases, vaccine coverage, screening KPIs, breastfeeding, child development, oral health, health visitors |
| OHID Fingertips | ok | 215,656 | 376 | 18 profiles, latest data per indicator and area |
| NHS England Digital / NHS Digital | ok | 167,050,768 | 137 | 20 series; 137 data files logged; no row cap; 0 blocked; 0 downloads used the plain HTTP fallback |
| NHS Oversight Framework | ok | 178,804 | 34 | Six quarters (Q1 2025/26 to Q2 2026/27); 14 duplicate older files skipped from tidy |
| NOF inputs (`nof-inputs`) | ok | 339,043 | 4 | Curated high-priority NOF gap inputs from original publishers |
| Facts and Dimensions England pages (`fad-england`) | ok | 30,000,000 | 483 | 199 pages: 76 with data, 120 no data, 3 failed; 504 files ok, 17 oversize gaps, 8 failed; row cap reached (168,893 rows over cap); 512 files considered |

**Facts and Dimensions coverage** (`data/reference/facts_and_dimensions_coverage.json` / `.csv` / `.md`): of **3,359 England health-related catalogue entries**, **1,940 are covered** (**849 collected now**, **1,091 already held**), **700 have no data found**, **24 are too big** (all reachable files over the parse guard), and **452 remain open**. The remaining 5,134 catalogue entries are out of scope or cannot be collected: 2,909 NHS Data Dictionary definitions, 2,018 discontinued tables, 191 terminology/TRUD releases, 207 non-England geographies, 41 vendor-internal definitions with no public data, 5 legacy HSCIC URLs, 3 page fetch failures and 3 no-URL internal sheets or lookups. Oversize gap files are listed with URL and size: 29 NHSBSA resources (including the 7.5 GB, 511 MB, 438 MB and 1.0 GB dental files) and 17 `fad-england` compressed workbooks or ZIP archives over the 20 MB parse guard (including NHS Staff Survey 86 MB / 72 MB / 51 MB ZIPs, NCC 32–33 MB ZIPs, three TAC workbooks 39–42 MB, London housing-led mortality/migration ZIPs up to 1.07 GB, and the 61 MB Skills for Care workbook).

Gap accounting for the same snapshot: **42,202,240 cells** were left out rather than invented. The largest reasons were blank cell (24,825,343), source marker `*` (7,260,092), not a number (3,982,701), no period for row (3,105,057), row cap reached (838,754), source marker `NONE` (755,585), source marker `[c]` (701,692), source marker `[x]` (132,656), source marker `N/A` (113,913), source marker `-` (111,642) and marker `.` (107,209). No files or pages were blocked in this snapshot. Changes since the previous run: 237 new datasets and **0 regressions**.

## NHS Oversight Framework derivation

The NOF source is `nhs-oversight-framework` (area `nhs-oversight-framework`). It collects every linked quarter from the current metadata page and the archive: Q1 2025/26, Q2 2025/26, Q3 2025/26, Q4 2025/26, Q1 2026/27 and Q2 2026/27, six CSV files per quarter (trust data and league tables for acute, ambulance and mental health/community). In the current run that is 36 raw CSV files, 178,804 tidy rows and 34 datasets; 14 older files repeat a quarter already covered by a newer cumulative CSV, so they are kept in raw but their repeated rows are not duplicated in tidy. Metric definitions are in `data/reference/nof_metrics.json`; the methodology manual URL is <https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/>.

Derived NOF values are written only to `data/nof/derived.parquet` with `source=nhs-oversight-framework-derived`, never mixed into the published `nhs-oversight-framework` rows. Each derived row records its formula, numerator, denominator, period mapping, source URL, file SHA-256, source dataset/file and tolerance in `dimensions`. The derivation is manual-only: `derive_nof(data_dir)` is run by hand, and the CLI only runs it with the explicit `--derive-nof` flag; scheduled workflows do not run it.

The current derivations (`nhs_public_data/nof_derivation.py`, `nhs_public_data/nof_extended.py` and the `nhs_public_data/nof_batch_*.py` modules) are:

- `OF0001` and `OF0005` from `nhs-england/community-health-services-waiting-lists` for Q1 2026/27 (June 2026 workbook) and Q2 2026/27 (September 2026 workbook): sum of the relevant waiting-time bands divided by the Table 4 total waiting list, times 100.
- `OF0020` from the UKHSA HCAI monthly MRSA table for Q1 and Q2 2026/27: hospital-onset healthcare-associated plus community-onset healthcare-associated MRSA bacteraemia cases summed over the 12 months ending with the reporting month. If the snapshot holds only a sample, the full original ODS is fetched into the cache and checked against the SHA-256 in `raw/index.json`.
- `OF0003` and `OF0023` from the original NHS England RTT full CSV ZIP files for 2026/27 (Jun-26, Sep-26) and historical 2025/26 (Jun-25, Sep-25, Dec-25, Mar-26 revised): 52+ weeks and 18-weeks-or-less incomplete pathways divided by total incomplete pathways, times 100. Rows with `Commissioner Org Code == NONC` are excluded from numerator and denominator. This fixed OF0003 all 775 compared rows and the OF0023 RL1 Q1 2026/27 65.05 vs 53.63 mismatch (now derived 65.045 and exact at published precision). RHQ (Sheffield Teaching Hospitals) did not submit Dec-25 RTT data, so its published Q3 2025/26 row has no input row and is counted as a missing input, not a mismatch.
- `OF0010` and `OF0011` from the monthly combined/provisional cancer waiting-times originals for all four 2025/26 quarters and Q1/Q2 2026/27: FDS and 62-day `Within` counts summed over the quarter divided by summed `Total` counts, times 100. Published 2025/26 NOF values match the provisional monthly files, not the later final files; final and provisional files are both recorded with URL and SHA-256 in `data/reference/nof_original_sources.json`.
- `OF0047`, `OF0061`, `OF0084` and `OF0120` from the NHS Staff Survey benchmark workbook 2021-2025 (`E_3`, `PP3_2`, `theme_engagement` and the six-standard staff standards score). Reporting dates map to benchmark years (`2025`/`Dec-25` -> 2025, `2024` -> 2024, fallback 2025/26 Q1-Q3 -> 2024 else 2025). `OF0120` uses the published six-standard question list with BME `eth_summary_2` columns for tackling racism; BME Q16a is not published, so all-staff Q16a is used as a documented proxy. 2025 values match exactly; 2024 benchmark v2 values differ for some trusts (up to about 0.03) and lack 10 published trusts (R1F is also absent from 2025), so those differences are reported as mismatches and missing rows as missing inputs, not tuned.
- `OF0082` (sickness absence) is wired to monthly rates CSVs as a quarterly aggregate (`sum FTE_DAYS_LOST / sum FTE_DAYS_AVAILABLE * 100`). The held rates files now cover all 12 months of 2025 and January-July 2026, so all six published quarters are complete and built: 2025/26 Q1-Q4 and 2026/27 Q1-Q2, 1,223 compared rows (930 exact, 159 within rounding tolerance, 134 mismatches up to 0.0537 percentage points). 2025/26 Q1 and Q4 and 2026/27 Q2 match all published rows; 2025/26 Q2 has 34 mismatches, 2025/26 Q3 has 55 and 2026/27 Q1 has 45, all kept as real source/vintage findings, not tuned.
- `OF0086` (National Cost Collection Index) is derived from the trust-level NCCI ZIPs in the 2024/25 and 2025/26 National Cost Collection publications (provider overall NCCI Total from the MFF-adjusted NCCI by Mapping Pot workbook) and, because no 2023/24 NCCI ZIP was published (that publication is Power BI only), the 2023/24 MFF-adjusted organisation-level source data part 2 CSV summed by provider over numeric cost rows. G6V2S maps to predecessor RRP in 2023/24, TAF in 2024/25 and direct G6V2S in 2025/26. All 686 rows across six quarters build: 663 exact, 7 within tolerance, 16 mismatches. 2025/26 Q1 (2023/24 source data) has 15 mismatches and 2026/27 Q1 has one: G6V2S published 88.0 vs TAF-derived 87.5182, kept as a real mapping/source finding. The National Schedule workbooks contain national aggregates only and are not used for trust values.
- `OF0096` (Data Quality Maturity Index) is derived from the monthly DQMI-103 April 2026 and DQMI-106 July 2026 CSVs downloaded through a real browser navigation (plain HTTP gets HTTP 403 from Cloudflare). Provider DQMI = mean of standard data item scores (dataset score weighted by Standard Item=1 row count) times the row-weighted coverage factor. All 193 Q1 and 186 Q2 published rows are compared: 321 exact, 57 within rounding tolerance, and 1 real mismatch: Q1 RMY published 96.5 vs derived 59.6. The official DQMI methodology keeps zero-coverage providers (score = mean data item scores x coverage; DQMI-103 gives RMY 59.6), while published NOF 96.5 equals the weighted mean of covered IAPT/MHSDS items only, omitting RMY's zero-coverage OP dataset; kept as a real coverage/methodology finding, not tuned.
- `OF0041` and `OF0063` from published MHSDS provider files and annual time series. `OF0063` builds 192/192 rows (6 exact, 186 within tolerance, 0 mismatches, max difference 0.5). `OF0041` builds 278/278 rows with 207 residual differences (47 exact, 24 within tolerance), kept as real MHSDS rounding/source-vintage findings (max difference 24.09), not tuned.
- `OF1067` (CQC Safe inspection score) uses the monthly CQC Care directory with ratings ODS snapshots (01 July 2025 and 01 December 2025) mapped to 1-4 using the published reporting-date windows; all 54 published rows match exactly.
- `OF0102` (NETS overall experience sub-score) uses the trust-level 2025 NETS Overall Experience export from the public Power BI report (report refreshed 2026-04-23; exported 2026-12-19; CSV SHA-256 `1e3b5246bc1ec01cd01980bda9e0a16955dd2a0c05e95fcc35951a3d3c99dd56`; report URL, API endpoint, raw query SHA-256 and exclusions are recorded in the sidecar under `data/raw/nof-inputs/batch-final/nets`): 403/403 published 2026/27 Q1-Q2 rows match exactly at 2dp.
- `OF1035` and `OF1069` (CQC community mental health and inpatient survey satisfaction rates) use CQC/NHS Surveys trust benchmark ODS files and the published CQC band -> NOF 1-4 mapping (bands 1-2 -> 4, 3 -> 3, 4-5 -> 2, 6-7 -> 1): `OF1035` builds 195/195 exact using the published North London merger alias `G6V2S` -> `TAF`/`RRP` (both predecessor band 4 -> score 2) for the 2024 survey; `OF1069` builds 520/520 exact.
- `OF1080` (combined finance) uses the public 2025/26 4x4 grid from the Oversight Framework scoring code and technical specification image (image SHA-256 `74447780a69bf1066a19f96464621773448f75bbd2cd124eea40c487edd1e04e`) applied to the published individual scores `OF1079`/`OF1081`: 820/820 exact.
- `OF5000`, `OF5005` and `OF5200` use the published unadjusted segment rows (`OF5003`/`OF5203`) and published supplied flag rows (`OF5004`/`OF5007`/`OF5204`) from the NOF trust CSV: 820/820, 410/410 and 403/403 exact. `OF5004`, `OF5007` and `OF5204` are recorded as **published flag, no base data** because the published dataset carries the supplied flag column but no public trust-level base finance/RSP file exists.
- `OF0077` uses Table 10 provider rows from the revised monthly Intermediate Care workbooks for 2026/27 Q1-Q2: 169/169 rows built, 56 exact, 3 within tolerance, 110 mismatches (max 1.52), kept as revision/source findings. `OF0081` uses provider YTD variance to plan as % of turnover from the 2026/27 Q1/Q2 financial performance workbooks: 403/403 rows exact (202 and 201). OF0081 2025/26 is not built because those reports are HTML-only with one-decimal variance and no downloadable workbook; OF0079 is not built because annual planned turnover/DSF denominators are not published.
- `OF2046` (SHMI band score) uses the SHMI trust-level files for 2026/27 Q1/Q2 and the documented 2025/26 band-to-score rule: 235 rows built, marked rule-not-published/unverified. The same batch derives raw `OF0048` (E. coli) and `OF0088` (C. difficile) rows for 2026/27 Q1/Q2 from UKHSA monthly ODS tables and NHS Standard Contract 2026/27 trust thresholds to feed `OF2048`/`OF2088`; because the 2026/27 per-metric scoring rule is not published, OF2046/OF2048/OF2088 remain unverified legacy-rule values and their 769 comparison rows are marked `rule not published`.
- 32 of the 32 summary metrics (the 26 component-score summaries plus `OF5000`/`OF5005`/`OF5200`) are derived from published component scores and published segment/flag rows using the published 2025/26 scoring-code formulas or the 2026/27 methodology-manual formulas; the published summary value is never used as an input. 2026/27 component membership/exclusions were validated against published component rows because the 2026/27 technical annex is unpublished. 17,033 rows are compared (16,049 exact, 944 within tolerance, 40 segment-boundary mismatches kept as findings). The remaining three summaries (`OF5004`/`OF5007`/`OF5204`) are published flag columns with no public base finance data and are recorded separately as published flag, no base data.
- `OF0094` (clinical trials set-up within 90 days) parses the public trust-level UKCRD HTML tables directly and treats the parsed rows as the input. The page URL and SHA-256 of the fetched HTML are recorded in every derived row's dimensions and in the registry (report date 03 December 2026; HTML SHA-256 `9b4c24af...332d3e`). Tables 0+1 give 208 trust rows including trusts with 0 studies and displayed `-` (taken as 0%); whole-percent display values are used with inferred numerator `round_half_up(n * pct / 100)`, tolerance 0.5, and all 168 Q1 and 176 Q2 published trusts are covered. The public table is study set-up within 90 days of approval/selection, while published NOF uses NIHR portfolio studies recruiting the first participant within 90 days, so the remaining differences are real source/definition differences and are kept as findings.
- Individual score metrics: 28 `OF1xxx` 2025/26 metrics use the four documented scoring models in the 2025/26 technical metric specification annex linked from the 2026/27 methodology manual: even spread, target and spread, floor and spread, and banded. Raw measure values are read separately from published score rows; published score rows are loaded only at comparison. Target-higher rules use `>= target` except OF1011/OF2011, where published boundary scores treat a value exactly at target as below target. 20 `OF2xxx` 2026/27 score metrics (17 legacy plus OF2046/OF2048/OF2088) apply the legacy 2025/26 rule because the 2026/27 per-metric scoring rule is not published; their derived values are labelled `UNVERIFIED LEGACY-RULE VALUE - 2026/27 SCORING RULE NOT PUBLISHED`, their comparison rows have status `rule not published`, and they are excluded from mismatch counts. The 2,460 survey-score comparisons (`OF0047`/`OF0061`/`OF0084`/`OF0120`) and the legacy score comparisons remain from the previous pass, with differences kept as findings. CQC survey scores (`OF1035`/`OF1069`) are built from published CQC band files; `OF1080` uses the public scoring grid; the three published summary flags (`OF5004`/`OF5007`/`OF5204`) are recorded as published flag, no base data.

Historical originals were fetched into `.cache/downloads` with SHA-256 recorded in `data/reference/nof_original_sources.json` (39 entries): four revised RTT full CSV ZIPs (Jun-25, Sep-25, Dec-25, Mar-26), and cancer provisional plus final monthly files covering every 2025/26 month. The manual NOF source manifest is `data/reference/nof_original_sources.json`; the missing-dataset collection record is `data/reference/nof_missing_dataset_collection.json`.

The comparison has 54,286 rows in total. Of these, 48,593 are comparable same-trust, same-period rows: 40,026 match exactly at the published rounding, 1,964 match within rounding tolerance only, and 41,990 match within tolerance overall (86.4%); 6,603 rows are real mismatches and are kept as findings. A separate 5,693 rows across 20 `OF2xxx` 2026/27 score metrics are marked `status="rule not published"` with `matched` and `exact_match` blank, because the 2026/27 per-metric scoring rule is not published; their legacy-rule values remain unverified and are not counted as compared rows or mismatches. Mismatches are: 3,345 under 0.1, 2,080 from 0.1 to 0.5, 487 from 0.5 to 1, and 691 at 1 or more. The maximum absolute difference among compared rows is 100.0 `OF0094` (HTML set-up definition/snapshot difference). Reasons for the mismatches are: (a) `OF0041` MHSDS rounding/source-vintage differences (207 rows, max 24.09); (b) `OF0077` revised intermediate-care workbook differences (110 rows, max 1.52); (c) legacy `OF1xxx` score metrics where the documented rule is applied to published 2dp raw values instead of unrounded source values or ties, with a few threshold-boundary cases; (d) survey-score vintage/definition differences (`OF0047`/`OF0061`/`OF0084` 2024 benchmark v2 up to 0.031; `OF0120` method/Q16a proxy up to 0.355; `OF0094` source/definition); (e) `OF0082` sickness quarter vintage differences (134 rows up to 0.054); (f) `OF0086` NCCI differences (15 in 2025/26 Q1 from the 2023/24 source CSV and 1 for 2026/27 Q1 G6V2S 88.0 vs 87.5182); (g) 40 summary segment-boundary rows caused by 2dp component rounding; (h) `OF0096` Q1 RMY coverage/methodology finding (1 row); and (i) five `OF0011` Q2 2026/27 trusts differing by at most 0.096 percentage points. In total 122 of the 154 published Metric_IDs have derived values (42 raw measures, 51 individual scores and 29 summary metrics): 42 pass every comparison, 60 have at least one real mismatch, 20 are derived under the unpublished 2026/27 rule and marked rule-not-published/unverified, 29 remain on the unverified, not built list with reasons, and 3 (`OF5004`/`OF5007`/`OF5204`) are recorded as published flag, no base data. All 86 atlas NOF measures are registered; 39 are derived and 47 unverified. No value is fitted, calibrated or invented.

For the 32 domain, segment and average summary Metric_IDs (`OF4xxx`, `OF5xxx`), 29 now have formal derivations from published component scores, published segment rows and published supplied flags and are compared above; the legacy transparent mean-based file remains at `data/nof/unverified_summary_derivations.json` labelled `UNVERIFIED MEAN-BASED SUMMARY CALCULATIONS - OUR CALCULATION, NOT A MATCH` and is not counted as a match. The three remaining summaries (`OF5004`/`OF5007`/`OF5204`) are published flag columns with no public base finance data and are recorded as published flag, no base data.

NOF input collection (`nof-inputs`) now has 32 curated files from original publishers plus the batch input folders (MHSDS annual/quarterly, SHMI, UKHSA HCAI and 2026/27 thresholds, CQC ratings snapshots, intermediate care, financial performance, summary scoring-code snapshots and the batch-final NETS/CQC/combined-finance grid files) and 12 monthly 2025 sickness CSVs; every original file has a URL and SHA-256 sidecar. The 2023/24 NCC organisation-level source data part 2 CSV is held for `OF0086`. DQMI CSV files were fetched through a real browser navigation with a download listener because plain HTTP gets HTTP 403 from Cloudflare. The directly parsed public UKCRD clinical trials HTML tables are recorded with URL and SHA-256. Details, checked pages and missing items for all 29 unbuilt metrics and the 3 published-flag metrics are in `data/reference/nof_missing_dataset_collection.json`; one-line evidence for each still-unbuilt metric is in `data/nof/not_built_evidence.md`.

The 2026/27 scoring rules were searched across the NHS England oversight framework pages, methodology manual, publication page, data.england reference and WordPress REST endpoints. They are **not public**: all official links point to the 2025/26 technical metric specification annex, whose page says 2026/27 metric details are pending accessibility and gives the interim contact `england.nhs.oversightandassessment@nhs.net`. The URLs checked are recorded in `data/reference/nof_missing_dataset_collection.json`. Therefore 20 `OF2xxx` metrics remain labelled rule-not-published/unverified, 21 further `OF2xxx` score metrics remain unbuilt because their 2026/27 scoring rule is not public, 5 further `OF2xxx` metrics (`OF2045`/`OF2097`/`OF2108`/`OF2207`/`OF2208`) remain unbuilt for specific missing inputs or band rules, and 2026/27 score comparisons remain blocked by unpublished rules, not by missing base data. The three finance flags (`OF5004`/`OF5007`/`OF5204`) are recorded separately as published flag, no base data.

## Limitations and gaps

- **NHS Digital** uses Playwright headless Chromium because plain HTTP gets a Cloudflare browser challenge. It does not solve CAPTCHAs. When the direct challenge stays up on a hosted runner, discovery reads series and edition pages through the public NHSD mirror (`nhsd-proxy.openprescribing.net`) in the same Chromium session; recorded source URLs stay on `digital.nhs.uk`, and file downloads go direct to `files.digital.nhs.uk`. Pages or files that still block are recorded by exact URL and reason in `data/report.json` and `data/report.md` under NHS Digital `blocked` items rather than dropping the source. In this snapshot 42 pages used the mirror and 0 pages or files were blocked. NHS Digital has no source row cap and no per-file row cap. The NHS Digital file guard is 1024 MB (`--nhs-digital-max-file-mb`), so the six files over 50 MB (up to 776,786,604 bytes) are downloaded. Browser downloads retry on 429/5xx; if a browser download still fails, the file is retried with plain HTTP and recorded under `fallback_downloads` (0 files in this snapshot). Some older or discontinued series have no current data files on NHS Digital (for example monthly A&E attendances and emergency admissions points to NHS England); those series are reported empty with the reason. The monthly A&E series is collected from NHS England as area `ae-waiting-times-and-activity`.
- Legacy `.xls` files are parsed with `xlrd`; a file that still cannot be read is listed as a gap in the report. XLSX files are read with `openpyxl`. If a published workbook has an error-valued defined name such as `#N/A` in `Print_Titles`, the collector retries after removing only those broken name entries; cell values are unchanged.
- No source has a row cap. The 300 MB file guard and the 20 MB compressed workbook/ZIP guard are routing thresholds, not drops: files above them are queued in `data/bigfiles_queue.json` (with URL, byte size and metadata) for `.github/workflows/collect-big.yml`, which runs with `--max-file-mb 0` and streams each file row by row. If a file still fails in the big-file job, it stays in the queue and in `gap_files` with its exact URL and size.
- Raw files above the full-file cap are committed as a prefix sample, not the whole file. For `fad-bigfiles`, the full originals are stored in GitHub Releases (indexed in `data/bigfiles_storage.json`) and restored by `fetch-bigfiles`; for other sources the full original stays in the run cache for that run. The manifest records every raw file's URL, SHA-256, byte count and storage location. Use `--raw-full-mb` / `--raw-total-mb` to change the small-file policy.
- Fingertips keeps the latest data point for each indicator and area; older points remain on the API and are not in the snapshot. UKHSA keeps the newest publication and, for HCAI, the newest month per organism; older editions are listed as skipped.
- Only the newest published period per area/dataset is collected into the snapshot; older periods remain on the source sites and are listed in the report as skipped.
- **NHS Oversight Framework:** `www.england.nhs.uk` HTML pages return an AWS WAF browser challenge (HTTP 202) to scripted reads, so discovery uses the public WordPress REST JSON endpoints (the same fallback used by the NHS England statistics source) and reports any page or file that fails. CSV files are downloaded directly from `/wp-content/uploads/`. Older files without a `Quarter` column take the quarter from the linking page; files with a `Quarter` column use the row quarter. A newer cumulative file wins over older repeated quarters, and the skipped duplicate files are listed in the report. Derived NOF values are only built where the input period and definition can be evidenced; the rest are listed in `data/nof/unverified_metrics.json` with reasons.
- No source is accessed behind a login or paywall, and no CAPTCHA is clicked or solved. NHS Digital waits for its Cloudflare page load; if that direct challenge stays up, it reads series and edition pages through the public NHSD mirror inside the same Chromium session.
- Data licences: Open Government Licence v3.0 unless the publisher states otherwise. Keep the source URL and attribution when reusing rows.

## Licence

MIT
