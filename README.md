# NHS public data

Python pipeline that collects publicly available NHS and health data into one normalised dataset with source links.

It discovers and downloads published tables from NHS England statistical work areas, CQC ratings and locations, NHSBSA open data and ONS health releases, then writes one tidy long Parquet dataset, a JSON manifest, a state file and a run report. Every row keeps the source URL and the SHA-256 checksum of the file it came from. A GitHub Actions workflow runs it every morning (UK time) and commits updated outputs only when they change.

This repo is the collection layer for [nhs-provider-atlas](https://github.com/dirtymangotini-byte/nhs-provider-atlas). The atlas stays a presentation app and reads the committed snapshot from here.

## What it collects

| Source | What | Access method |
| --- | --- | --- |
| **NHS England** | Every statistical work area under [statistical-work-areas](https://www.england.nhs.uk/statistics/statistical-work-areas/): A&E, ambulance, beds, cancer waiting times, RTT, diagnostics, community services, discharge delays, vaccinations, mental health, maternity, screening and more. Latest published period per area. | WordPress JSON index (`/statistics/wp-json/wp/v2/pages`); data files downloaded directly. HTML pages are WAF-blocked and are not scraped. |
| **CQC** | Care directory (locations) and latest ratings (locations and providers). | Newest directory CSV and ratings ODS linked from [using CQC data](https://www.cqc.org.uk/about-us/transparency/using-cqc-data). |
| **NHSBSA** | Curated official statistics packages on the [NHSBSA open data portal](https://opendata.nhsbsa.net/): dental statistics and activity, dispensing data, prescription cost analysis, pharmacy vaccinations, overseas cost recovery, HRT PPC. | CKAN API and direct CSV downloads. |
| **ONS** | Health-related releases: weekly deaths (region, local authority, health board, age and sex), personal well-being, life expectancy, suicides, health accounts, children's well-being, care-worker earnings. | ONS beta API, CSV + CSVW column metadata. Newest period per dataset. |
| **NHS England Digital / NHS Digital** | Statistical publications hub. | **Unsourceable unattended:** Cloudflare challenge returns HTTP 403 to scripted reads. Recorded as a gap in every run report; no workaround is used. |

See [docs/sources.md](docs/sources.md) for the access method, selection rules and known gaps for each source.

## Outputs

Everything is written under `data/`:

- `data/tidy/` - one tidy long Parquet dataset (zstd), partitioned by `source=.../area=.../part-NNN.parquet`. Parts rotate at 500,000 rows so no file grows unbounded. The folder is replaced only after a clean finish.
- `data/manifest.json` - small index: run date, row counts, schema, source URLs, periods, checksums and `dataset_files` (path, source, area, rows, bytes, SHA-256 for every part).
- `data/state.json` - per-dataset state (source URLs, file checksums, rows, periods, status) used for change detection and regression checks.
- `data/report.json` / `data/report.md` - what succeeded, what was empty and why, what failed, unsourceable sources and gaps.

### Schema

One row is one published value for one organisation, metric and period. Blank cells, dashes, `NA`, `[c]` and similar markers are never turned into zero; they are left out and counted as gaps. Published zeros stay zero. Nothing is invented or filled in.

There are 18 columns:

| Column | Type | Meaning |
| --- | --- | --- |
| `source` | string | `nhs-england`, `cqc`, `nhsbsa`, `ons` |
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

Do not hard-code cell positions or scrape the source again. Read the manifest and the Parquet parts:

1. Fetch `data/manifest.json` (raw URL `https://raw.githubusercontent.com/dirtymangotini-byte/nhs-public-data/main/data/manifest.json`).
2. Use `dataset_files` (or the `datasets` map) to choose parts. Each entry has `path`, `source`, `area`, `rows`, `bytes` and `sha256`.
3. Use each `path` relative to the repo root (for example `data/tidy/source=.../part-000.parquet`), fetch it from `https://raw.githubusercontent.com/dirtymangotini-byte/nhs-public-data/main/<path>`, or read it directly when the repo is cloned.
4. Read the Parquet parts and filter on `source`, `area`, `dataset`, `period`, `metric`, `org_code` or `geography_level`.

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
- `dataset_path` (`data/tidy`), `dataset_format`, `dataset_file_count`.
- `dataset_files` - list of Parquet parts with `path`, `source`, `area`, `rows`, `bytes`, `sha256`.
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
python -m nhs_public_data collect --dry-run
python -m nhs_public_data collect --refresh          # ignore cache, download again
python -m nhs_public_data collect --max-file-mb 0    # no file-size guard
```

Exit codes: `0` success, `1` fatal error, `2` regression detected (a dataset dropped sharply, a download failed, or rows disappeared). A regression prevents the workflow from committing the snapshot and fails the job visibly.

The download cache stores the body, SHA-256, ETag, Last-Modified, fetch time and status per URL. Reruns make conditional requests where the server gave a validator and reuse unchanged files. Requests are sequential, with a clear user agent, a 0.5 s delay, timeouts and retries with backoff on 429/5xx.

## Tests

```bash
python -m pytest -q
```

Tests cover period parsing, value normalisation (zeros, null markers, numeric parsing), and source discovery/selection logic (NHS England work area parse, NHSBSA and ONS parsing, manifest/state round trip, Parquet writer).

## Schedule

`.github/workflows/collect.yml` runs at **05:17 UTC every day** (early morning UK time, after the previous day's NHS England, CQC, NHSBSA and ONS publications) and on manual `workflow_dispatch`. It caches `.cache/downloads`, runs the collection, runs the tests, commits `data/` only when something changed using the repo's `GITHUB_TOKEN`, and uploads `report.json`/`report.md` as an artifact. No secrets are stored.

`.github/workflows/ci.yml` runs the test suite on pushes and pull requests to `main`.

## Current snapshot

Snapshot from **15 December 2026** (run date `2026-12-15T22:49:53Z`, built by GitHub Actions run 49664749193):

- **26,325,784 rows** across **183 datasets** in **112 Parquet files** (51,910,073 bytes, about 49.5 MiB), with **0 regressions**.
- Every row has its source URL, source file SHA-256 and fetch timestamp.

| Source | Status | Rows | Coverage |
| --- | --- | ---: | --- |
| NHS England | ok | 17,368,583 | 63 work areas: 50 with data, 13 empty; 103 datasets |
| CQC | ok | 396,140 | 2 datasets: locations directory and latest ratings |
| NHSBSA | ok | 8,465,465 | 20 curated packages: 17 with data, 3 empty; 67 datasets |
| ONS | ok | 95,596 | 11 health-related datasets, all with data |
| NHS England Digital / NHS Digital | unsourceable | 0 | HTTP 403 browser challenge; listed in `unsourceable` |

Gap accounting for the same snapshot: **6,679,301 cells** were left out rather than invented. The largest reasons were blank cell (6,484,217), not a number (135,741), source marker `-` (40,110), source marker `*` (13,082), blank or placeholder CQC rating (4,709), and source marker `[x]` (800). Legacy `.xls` files, 272 files with no published period, three NHSBSA packages with no eligible CSV under the size guard, and one unreadable CYPED workbook are listed in `data/report.json` / `data/report.md`.

## Limitations and gaps

- **NHS Digital / NHS England Digital** cannot be reached unattended (Cloudflare 403) and is reported as unsourceable.
- Legacy `.xls` files are not parsed; they are listed as gaps in the report. XLSX-only areas are reported as such and read with `openpyxl`.
- Files larger than 50 MB are skipped by default and listed as gaps; pass `--max-file-mb 0` to try them (the 300 MB+ NHSBSA prescription cost analysis files remain a gap under the guard).
- Only the newest published period per area/dataset is collected into the snapshot; older periods remain on the source sites and are listed in the report as skipped.
- No source behind a login, paywall or browser challenge is accessed.
- Data licences: Open Government Licence v3.0 unless the publisher states otherwise. Keep the source URL and attribution when reusing rows.

## Licence

MIT
