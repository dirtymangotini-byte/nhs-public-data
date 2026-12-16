# NHS public data

Python pipeline that collects publicly available NHS and health data into one normalised dataset with source links.

It discovers and downloads published tables from NHS England statistical work areas, CQC ratings and locations, NHSBSA open data, ONS health releases, UKHSA publications on GOV.UK, OHID Fingertips profiles and NHS England Digital (NHS Digital) statistical publications, then writes a raw layer and one tidy long Parquet dataset, a JSON manifest, a state file and a run report. Every tidy row keeps the source URL and the SHA-256 checksum of the file it came from. A GitHub Actions workflow runs it every morning (UK time) and commits updated outputs only when they change.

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

See [docs/sources.md](docs/sources.md) for the access method, selection rules and known gaps for each source.

## Outputs

Everything is written under `data/`:

- `data/raw/` - the untouched record: original downloaded files, one folder per source and period, exactly as published and not parsed. Each file has a `.source.json` sidecar with its source URL, fetch date and SHA-256. `data/raw/index.json` lists every raw file. Small files are committed in full; large files are committed as a size-capped prefix sample so the repository stays small, while the full copy stays in the run cache and every raw file's URL and checksum is recorded in the manifest.
- `data/tidy/` - the consistent schema built from the raw files: one tidy long Parquet dataset (zstd), partitioned by `source=.../area=.../part-NNN.parquet`. Parts rotate at 500,000 rows so no file grows unbounded. The folder is replaced only after a clean finish.
- `data/manifest.json` - small index: run date, row counts, schema, source URLs, periods, checksums, `raw_files` (path, URL, fetch date, SHA-256, published bytes) and `dataset_files` (path, source, area, rows, bytes, SHA-256 for every part).
- `data/state.json` - per-dataset state (source URLs, file checksums, rows, periods, status) used for change detection and regression checks.
- `data/report.json` / `data/report.md` - what succeeded, what was empty and why, what failed, unsourceable sources and gaps.

### Raw and tidy layers

- **Raw** (`data/raw/...`) is the untouched record: the original file bytes exactly as downloaded, kept for provenance and re-parsing.
- **Tidy** (`data/tidy/...`) is the consistent schema built from the raw files: the same 18 columns for every source, with gaps recorded rather than invented.

### Schema

One row is one published value for one organisation, metric and period. Blank cells, dashes, `NA`, `[c]` and similar markers are never turned into zero; they are left out and counted as gaps. Published zeros stay zero. Nothing is invented or filled in.

There are 18 columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `source` | string | `nhs-england`, `cqc`, `nhsbsa`, `ons`, `ukhsa`, `ohid-fingertips`, `nhs-digital` |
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

Useful manifest fields:

- `run_date` - UTC date of the run.
- `dataset_path` (`data/tidy`), `raw_path` (`data/raw`), `raw_index_path`, `dataset_format`, `raw_format`, `dataset_file_count`, `raw_file_count`.
- `dataset_files` - list of Parquet parts with `path`, `source`, `area`, `rows`, `bytes`, `sha256`.
- `raw_files` - list of raw files with `raw_path`, `metadata_path`, `url`, `fetched_at`, `sha256`, `bytes`, `kind`, `published_bytes`, `published_sha256`.
- `raw_summary` - counts of full files, samples and metadata-only entries, committed bytes and the raw policy.
- `dataset_sha256` - fingerprint over all part checksums; changes when any published value changes.
- `dataset_bytes`, `rows`.
- `schema` - column names in order, with `schema_types`.
- `datasets` - per dataset: `source`, `area`, `dataset`, `status`, `rows`, `tables`, `files`, `periods`, `source_urls`, `source_files`, `file_sha256`, `license`, `update_rhythm`, `notes`.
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
python -m nhs_public_data collect --nhs-digital-file-row-cap 1000000 --nhs-digital-max-file-mb 1024
python -m nhs_public_data collect --raw-full-mb 1 --raw-total-mb 24 --raw-sample-kb 32 --raw-sample-total-mb 12
```

Exit codes: `0` success, `1` fatal error, `2` regression detected (a dataset dropped sharply, a download failed, or rows disappeared). A regression prevents the workflow from committing the snapshot and fails the job visibly.

The download cache stores the body, SHA-256, ETag, Last-Modified, fetch time and status per URL. Reruns make conditional requests where the server gave a validator and reuse unchanged files. Requests are sequential, with a clear user agent, a 0.5 s delay, timeouts and retries with backoff on 429/5xx.

## Tests

```bash
python -m pytest -q
```

Tests cover period parsing, value normalisation (zeros, null markers, numeric parsing), raw publishing (full files, samples, sidecars), and source discovery/selection logic (NHS England work area parse, NHSBSA, ONS, UKHSA, OHID and NHS Digital edition/file selection, blocked and oversize file accounting, licence retention, manifest/state round trip, Parquet writer).

## Schedule

`.github/workflows/collect.yml` runs at **05:17 UTC every day** (early morning UK time, after the previous day's NHS England, CQC, NHSBSA, ONS, UKHSA, OHID and NHS Digital publications) and on manual `workflow_dispatch`. It installs Playwright and Chromium, caches `~/.cache/ms-playwright` and `.cache/downloads`, runs the collection, runs the tests, commits `data/` only when something changed using the repo's `GITHUB_TOKEN`, and uploads `report.json`/`report.md` as an artifact. No secrets are stored. Manual test runs can pass a `sources` subset or `dry_run`; those runs do not commit outputs.

`.github/workflows/ci.yml` runs the test suite on pushes and pull requests to `main`. It also caches and installs Chromium with Playwright.

## Current snapshot

Snapshot from **16 December 2026** (full collection run finished `2026-12-16T08:36:31Z` in GitHub Actions):

- **63,748,598 rows** across **444 datasets** in **215 Parquet files** (195,820,747 bytes, about 186.8 MiB), with **0 regressions**.
- **395 raw files** are published under `data/raw/`: **179 full originals** and **216 size-capped samples** (31,888,265 bytes, about 30.4 MiB). Every raw file is listed in `data/manifest.json` with its source URL, fetch date and SHA-256; the full original of every sample stays in the run cache.
- Every tidy row has its source URL, source file SHA-256 and fetch timestamp.

| Source | Status | Rows | Datasets | Coverage |
| --- | --- | ---: | ---: | --- |
| NHS England | ok | 17,451,511 | 103 | 63 work areas: 52 with data, 11 empty |
| CQC | ok | 396,140 | 2 | Locations directory and latest ratings |
| NHSBSA | ok | 8,465,465 | 67 | 20 curated packages: 17 with data, 3 empty |
| ONS | ok | 476,136 | 17 | 16 with data; mid-year population estimates CSV skipped by the 50 MB guard |
| UKHSA | ok | 260,000 | 10 | HCAI monthly (6 organisms, October 2026), notifiable diseases, HPV, Td/IPV, MenACWY, screening KPIs, breastfeeding, child development, oral health, health visitors |
| OHID Fingertips | ok | 86,815 | 108 | 5 profiles, 47 groups, latest data per indicator and area |
| NHS England Digital / NHS Digital | ok | 36,612,531 | 137 | 20 series: 19 with rows, 1 empty; 137 data files logged: 113 ok, 20 capped at 1,000,000 tidy rows per file, 4 metadata/reference files with no numeric values; 0 blocked, 0 skipped for size; no source row cap; 7 downloads used the plain HTTP fallback; 42 discovery pages read through the OpenPrescribing mirror |

Gap accounting for the same snapshot: **13,903,035 cells** were left out rather than invented. The largest reasons were blank cell (6,677,600), source marker `*` (5,515,991), not a number (843,439), source marker `NONE` (755,585), source marker `-` (45,201), source marker `c` (28,884), source marker `X` (12,514), source marker `[x]` (5,250), blank or placeholder CQC rating (4,709), and source marker `..` (3,918). This cell total covers parsed rows only; rows beyond the 1,000,000-row per-file cap are not parsed and are listed as capped files, not counted as cell gaps. The 20 capped NHS Digital files, 4 NHS Digital metadata/reference files with no numeric values, 272 files with no published period, one NHS England XLSX that fails to open (invalid XML in the published workbook), three NHSBSA packages with no CSV under the 50 MB guard, the ONS mid-year population estimates CSV over the 50 MB guard (68,413,226 bytes), and 7 NHS Digital files downloaded through the plain HTTP fallback are listed by exact URL or reason in `data/report.json` / `data/report.md`. No files or pages were blocked in this snapshot.

## Limitations and gaps

- **NHS Digital** uses Playwright headless Chromium because plain HTTP gets a Cloudflare browser challenge. It does not solve CAPTCHAs. When the direct challenge stays up on a hosted runner, discovery reads series and edition pages through the public NHSD mirror (`nhsd-proxy.openprescribing.net`) in the same Chromium session; recorded source URLs stay on `digital.nhs.uk`, and file downloads go direct to `files.digital.nhs.uk`. Pages or files that still block are recorded by exact URL and reason in `data/report.json` and `data/report.md` under NHS Digital `blocked` items rather than dropping the source. In this snapshot 42 pages used the mirror and 0 pages or files were blocked. NHS Digital has no source row cap; each file has a stated per-file tidy row cap of 1,000,000 rows (`--nhs-digital-file-row-cap`, 0 = none), and 20 files reached it. The NHS Digital file guard is 1024 MB (`--nhs-digital-max-file-mb`), so the six files over 50 MB (up to 776,786,604 bytes) are downloaded. Browser downloads retry on 429/5xx; if a browser download still fails, the file is retried with plain HTTP and recorded under `fallback_downloads` (7 files in this snapshot). Some older or discontinued series have no current data files on NHS Digital (for example monthly A&E attendances and emergency admissions points to NHS England); those series are reported empty with the reason. The monthly A&E series is collected from NHS England as area `ae-waiting-times-and-activity`.
- Legacy `.xls` files are parsed with `xlrd`; a file that still cannot be read is listed as a gap in the report. XLSX files are read with `openpyxl`. One NHS England XLSX on the current editions (`CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx`) fails to open because the published workbook contains invalid XML; it is listed as a failed file in the report while the rest of `cyped-waiting-times` succeeds.
- Files larger than 50 MB are skipped by default for sources other than NHS Digital and listed as gaps; pass `--max-file-mb 0` to try them. The 68 MB ONS mid-year population estimates CSV and several NHSBSA dental and prescription cost analysis resources (up to 7.5 GB) remain gaps under the 50 MB guard; three NHSBSA packages have no CSV under the guard and are empty.
- Raw files above the full-file cap are committed as a prefix sample, not the whole file. The full original stays in the run cache and the manifest records its URL, SHA-256 and byte count. Use `--raw-full-mb` / `--raw-total-mb` to change the policy.
- Fingertips keeps the latest data point for each indicator and area; older points remain on the API and are not in the snapshot. UKHSA keeps the newest publication and, for HCAI, the newest month per organism; older editions are listed as skipped.
- Only the newest published period per area/dataset is collected into the snapshot; older periods remain on the source sites and are listed in the report as skipped.
- No source is accessed behind a login or paywall, and no CAPTCHA is clicked or solved. NHS Digital waits for its Cloudflare page load; if that direct challenge stays up, it reads series and edition pages through the public NHSD mirror inside the same Chromium session.
- Data licences: Open Government Licence v3.0 unless the publisher states otherwise. Keep the source URL and attribution when reusing rows.

## Licence

MIT
