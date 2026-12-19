# Sources and access methods

This file lists every source the collector tries, how it is reached, and what
happens when it cannot be reached unattended. Nothing in this pipeline bypasses
a login, a paywall or a CAPTCHA. NHS Digital is read with a normal headless
Chromium browser because plain HTTP receives a Cloudflare browser challenge;
every other source keeps plain HTTP.

## NHS England statistical work areas

- **What:** every statistical work area published under
  <https://www.england.nhs.uk/statistics/statistical-work-areas/> (A&E, beds,
  cancer waiting times, RTT, diagnostics, ambulance, community services,
  discharge delays, vaccinations, mental health, maternity, screening, and the
  discontinued series).
- **Discovery:** the statistics WordPress JSON index at
  <https://www.england.nhs.uk/statistics/wp-json/wp/v2/pages>. The HTML pages
  return an AWS WAF browser challenge (HTTP 202) to scripted reads; the JSON
  index does not. Page bodies come back as rendered HTML inside the JSON, so
  file links and periods are read from that HTML. Twelve seed area URLs in
  `nhs_public_data/work_area_overrides.json` are used only if the JSON index
  cannot be read.
- **What is collected:** for each work area, the newest published month,
  quarter, week or day found on the area page and its newest year / collection
  pages (one level deeper where files sit there). CSV wins over XLSX when both
  cover the same table. ZIP files that hold CSV are read. XLSX is read when no
  CSV covers the table; sheets whose XML declares a broken `A1` dimension are
  reset before read-only streaming so rows are not missed. ODS is read with a
  streaming reader. Legacy `.xls` is read with `xlrd`; a file that still cannot
  be read is listed as a gap.
- **Non-data files:** guidance and technical-note workbooks are skipped as a
  class (listed in the report) so a newer note cannot win latest-period
  selection over the actual data table.
- **RTT:** the latest month publishes a complete CSV ZIP plus separate provider
  and commissioner extracts. The override keeps the complete CSV file and skips
  the repeating extracts; the skip is in the report. The wide extract is
  streamed into tidy long rows (one row per published week band) and split into
  Parquet parts, so it does not sit in memory.
- **Update rhythm:** most areas publish monthly, some weekly or daily.
- **Gaps:** files above the file-size guard (300 MB by default) are skipped and
  listed. Area pages with no linked data file are reported empty. A file with
  no stated or page period is skipped, not given a made-up date.

## Care Quality Commission (CQC)

- **What:** the CQC care directory (locations) and the latest published ratings
  (location and provider level, by service/population group and domain).
- **Discovery:** <https://www.cqc.org.uk/about-us/transparency/using-cqc-data>
  is read each run and the newest `*_CQC_directory.csv` and
  `*_Latest_ratings.ods` links are selected by the date in the file name.
- **Access:** direct file downloads from `www.cqc.org.uk/system/files/...`. The
  directory CSV is read streaming. The ratings ODS has a very large XML stream
  inside the zip; it is parsed as a stream, sheet by sheet (`Locations`,
  `Providers`) without loading the whole file into memory.
- **Output:** the directory becomes catalogue rows (`cqc_directory_entry`,
  `value_text = listed`, with address, postcode, provider, region and service
  types in `dimensions`). Ratings become one row per published rating with
  `value_text` holding the rating label (for example `Good`) and `value` left
  empty, so no made-up number is attached to a judgement.
- **Update rhythm:** monthly.

## NHS Business Services Authority (NHSBSA) open data

- **What:** curated NHSBSA official statistics families on the CKAN portal
  <https://opendata.nhsbsa.net/>: NHS dental statistics and monthly dental
  activity, dispensing doctor / pharmacy dispensing data, prescription cost
  analysis (PCA) annual and monthly releases, community pharmacy vaccination
  service reports, overseas healthcare cost recovery KPIs and HRT PPC volumes.
- **Access:** CKAN API (`/api/3/action/package_show`) and direct CSV resource
  downloads. The list of packages is in `nhs_public_data/sources/nhsbsa.py`.
- **Selection:** packages with one long time series use the newest resource;
  multi-table packages keep the newest resource per table family up to eight
  files. Resources over the file-size guard (for example the 300 MB+ PCA files)
  are skipped and listed in the report. This keeps the repository snapshot
  useful without dropping a table silently.
- **Update rhythm:** monthly, plus annual releases.

## Office for National Statistics (ONS)

- **What:** health-related ONS datasets with a CSV download: weekly deaths
  (region, local authority, health board, age and sex), personal well-being,
  life expectancy by local authority, healthy life expectancy (male and
  female), avoidable mortality, suicides, population estimates, UK health
  accounts, children's well-being and care-worker earnings.
- **Access:** ONS beta API <https://api.beta.ons.gov.uk/v1/datasets> (paged,
  offset based). For each matching dataset the latest version link is followed
  and the CSV (`downloads.csv`) plus CSVW metadata (`downloads.csvw`) are read.
  The CSVW column names are mapped to readable column titles. A small curated
  set is read directly: Explore Local Statistics healthy life expectancy CSVs,
  the avoidable mortality XLSX, and the population estimates time-series CSV.
- **Selection:** only the newest published period in each CSV is kept (for
  example the latest week in weekly deaths) so the dataset is a current
  snapshot. Three-year healthy life expectancy periods such as
  `2022-01-01/P3Y` are parsed as a range. Census topic summaries (`TS*`, `RM*`,
  `ST*` ids) are population census tables and are excluded from the health
  release set; population estimates are included on purpose.
- **Update rhythm:** weekly, quarterly and annual depending on the release.

## UK Health Security Agency (UKHSA) on GOV.UK

- **What:** healthcare-associated infections (C. difficile, E. coli, MRSA,
  MSSA, Klebsiella and P. aeruginosa bacteraemia), notifiable diseases last 52
  weeks, HPV / Td-IPV / meningococcal ACWY vaccine coverage, NHS population
  screening KPI reports, breastfeeding at 6 to 8 weeks, child development
  outcomes at 2 to 2.5 years, oral health surveys, and health visitor service
  delivery metrics.
- **Discovery:** the public GOV.UK search API
  <https://www.gov.uk/api/search.json> finds candidate statistics and
  publications; the content API <https://www.gov.uk/api/content> supplies the
  attachment list. Only file attachments with a CSV, XLSX, XLS, ODS or ZIP
  extension are parsed. HTML attachments are ignored.
- **Selection:** the newest matching publication with a data attachment is
  used. HCAI keeps the newest monthly table for each of the six organisms;
  the other topics keep files from the newest year named in the file or title.
  Older editions and months are listed as skipped, never mixed into the latest
  snapshot.
- **Update rhythm:** monthly for HCAI, breastfeeding, child development and
  health visitor metrics; annual or quarterly for vaccine coverage, screening
  KPIs and oral health surveys.
- **Gaps:** a publication with no data attachment is reported empty. A file
  with no stated period is skipped rather than given a made-up date.

## OHID Fingertips profiles

- **What:** five Fingertips profiles: Mortality Profile, Obesity / physical
  activity / nutrition, Sexual and Reproductive Health, Wider Determinants of
  Health, and National General Practice Profiles.
- **Access:** the public Fingertips API <https://fingertips.phe.org.uk/api>.
  The collector reads `/api/profile` for the group list, `/api/areas/by_area_type`
  for area names, `/api/grouproot_summaries/by_profile_id` for indicator names,
  units and value types, and
  `/api/latest_data/all_indicators_in_profile_group_for_child_areas` for values.
- **Geography:** area type 502 (local authorities) for mortality, obesity,
  sexual health and wider determinants; area type 221 (ICBs) for National GP
  Profiles. This keeps the volume bounded and the geography consistent.
- **Selection:** the latest data point for each indicator, sex, age, category
  and area. Older points remain on the API and are not in the snapshot. The
  API JSON response is kept as a raw file for each profile group.
- **Update rhythm:** varies by indicator; Fingertips refreshes indicators on
  their own publication cycles.
- **Gaps:** blank or non-numeric values, missing periods and duplicate
  indicator/area/period rows are counted as gaps, never filled in.

## NHS Oversight Framework (NOF)

- **URL:** current metadata page
  <https://www.england.nhs.uk/long-read/nhs-oversight-framework-csv-metadata-file/>;
  archive
  <https://www.england.nhs.uk/publication/nhs-trust-performance-league-tables-process-and-results-archive/>;
  methodology manual
  <https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/>.
- **What:** quarterly NOF trust data and trust league tables for acute,
  ambulance and mental health/community trusts. Older quarters use
  `non-acute-hospital` in file names. Trust data carries `Quarter`, region,
  trust type/subtype, trust code/name, domain, sub-domain, `Metric_ID`,
  description, reporting date, units, value, median, quartiles and rank.
  League tables carry average score, likely range, segment, financial deficit
  flag, rank and likely rank range.
- **Access method:** the HTML pages return an AWS WAF browser challenge
  (HTTP 202) to scripted reads, so discovery uses the public WordPress REST
  JSON fallback (`/wp-json/wp/v2/long-read`, `/documents` and `/search`) in the
  same way as the NHS England statistics source. CSV files under
  `/wp-content/uploads/YYYY/MM/` are plain downloads. Any page or file that
  fails is recorded by URL and reason in the source report.
- **Quarters and files:** every quarter linked from the current page, archive
  and search results is collected. The current set is Q1 2025/26, Q2 2025/26,
  Q3 2025/26, Q4 2025/26, Q1 2026/27 and Q2 2026/27, with six CSV files per
  quarter (trust data and league table for acute, ambulance and
  mental-health-and-community; older files use `non-acute-hospital`).
- **Missing Quarter column:** older files (for example Q4 2025/26 acute and
  ambulance files and the Q1 2025/26 baseline files) omit `Quarter`. Their
  rows take the quarter stated on the linking page; the quarter is never
  guessed from the publication folder date.
- **Repeated quarters:** a newer cumulative file can include earlier quarters
  (for example the Q2 2026/27 file includes Q1 2026/27). Files are processed
  newest quarter first; a quarter already covered by a newer published CSV
  vintage is not duplicated in tidy. The older file is still downloaded and
  kept in raw, and its report entry is marked `skipped_duplicate`.
- **Tidy mapping:** trust data emits one tidy row for `Value` (metric =
  `Metric_ID`) and one for each numeric context field (`Median_value`,
  `Lower_quartile`, `Upper_quartile`, `Rank`). League tables emit
  `Average_score`, `Segment` and `Rank`. Metric definitions and reporting
  dates are in `dimensions`; the full definition table is written to
  `data/reference/nof_metrics.json` with the methodology manual URL.
- **Derived NOF metrics:** `nhs_public_data/nof_derivation.py` and
  `nhs_public_data/nof_extended.py` compare independently derived values with
  published NOF values only for the same trust and period, and write them
  separately to `data/nof/derived.parquet` with
  `source=nhs-oversight-framework-derived`. Each derivation records its
  formula, numerator, denominator, period mapping, source URL, file SHA-256
  and source dataset/file. The derivation is manual-only: run
  `derive_nof(data_dir)` by hand or use the collect CLI flag `--derive-nof`;
  scheduled workflows do not run it. RTT originals and full MRSA ODS files are
  fetched into the cache with SHA-256 checked against `raw/index.json` when the
  snapshot holds only a sample. RTT excludes `Commissioner Org Code == NONC`
  rows (fixing OF0003 and OF0023 RL1); RHQ Dec-25 has no public submission and
  is counted as a missing input. Historical 2025/26 RTT and cancer originals
  are recorded with URL and SHA-256 in
  `data/reference/nof_original_sources.json` (cancer uses the provisional
  monthly files for published 2025/26 values, with final files retained for
  traceability). Individual scores use the documented scoring models in the
  2025/26 technical metric specification annex linked from the 2026/27
  methodology manual; raw measure values are separate from published score
  rows until comparison. 2026/27 per-metric scoring rules were searched and
  are not public; URLs checked are in
  `data/reference/nof_missing_dataset_collection.json`. `comparison.csv`
  records published vs derived values, absolute difference, tolerance,
  `exact_match` (at published rounding) and `status` (`exact`,
  `within_tolerance`, `mismatch`, `rule not published`). A value that matches
  at the published precision counts as matched even when the raw difference
  exceeds the tolerance because the published value is coarser than 0.01. For
  any metric and quarter where the published value comes from an unpublished
  2026/27 scoring rule, the row has `status="rule not published"` with
  `matched`/`exact_match` blank; the legacy-rule derived value is labelled
  `UNVERIFIED LEGACY-RULE VALUE - 2026/27 SCORING RULE NOT PUBLISHED` in its
  dimensions and listed under `rule_not_published_metrics` in
  `data/nof/unverified_metrics.json`. Such rows are excluded from compared and
  mismatch totals; all 2025/26 comparisons remain unchanged. Current result:
  122 of 154 Metric_IDs derived (42 raw, 51 individual scores, 29 summaries);
  54,286 comparison rows, of which 48,593 are compared: 40,026 exact, 1,964
  within rounding tolerance only, 6,603 real mismatches (kept as findings) and
  5,693 rows across 20 `OF2xxx` metrics marked `rule not published`. Of the 122
  derived metrics, 42 pass every comparison, 60 have at least one real
  mismatch, 20 are unverified legacy-rule 2026/27 scores, and 29 Metric_IDs
  remain on the unverified, not built list in `data/nof/unverified_metrics.json`
  with reasons; 3 further Metric_IDs (`OF5004`/`OF5007`/`OF5204`) are recorded
  separately as published flag, no base data. The legacy unverified mean-based
  calculations remain in `data/nof/unverified_summary_derivations.json` for
  traceability; 29 summary metrics now have formal derivations from published
  component scores, segment rows and supplied flag rows. All 86 atlas NOF
  measures are registered; 39 are derived and 47 unverified. One-line evidence for
  each still-unbuilt metric is in `data/nof/not_built_evidence.md`.
- **Newly wired inputs:** NHS Staff Survey benchmark (`OF0047`, `OF0061`,
  `OF0084`, `OF0120`) derives 2025 values that match published rows and 2024
  values that differ for some trusts because of benchmark v2 vintage
  differences (up to about 0.03); missing benchmark trusts (R1F, and 10 trusts
  in 2024) are missing inputs, not mismatches. `OF0120` uses the published
  six-standard question list with BME `eth_summary_2` columns; BME Q16a is not
  published, so all-staff Q16a is a documented proxy and differences (up to
  0.355) are kept as findings. Sickness absence (`OF0082`) is wired to monthly
  rates as a quarterly aggregate; the held rates files cover January-July 2026,
  so 2026/27 Q1 (Jan-Mar) and Q2 (Apr-Jun) are complete and built. All 12
  months of 2025 are now also held from the published monthly releases, so all
  four 2025/26 quarters build too: 1,223 rows compared (930 exact, 159 within
  tolerance, 134 mismatches up to 0.0537 percentage points). 2025/26 Q1, Q4 and
  2026/27 Q2 match all rows; 2025/26 Q2 (34), Q3 (55) and 2026/27 Q1 (45) have
  source/vintage mismatches kept as findings. National Cost Collection
  (`OF0086`) uses the trust-level NCCI ZIPs from the 2024/25 and 2025/26 NCC
  publications (provider overall NCCI Total from the MFF-adjusted NCCI by
  Mapping Pot workbook) and, because no 2023/24 NCCI ZIP was published, the
  2023/24 MFF-adjusted organisation-level source data part 2 CSV summed over
  numeric cost rows. G6V2S maps to RRP in 2023/24, TAF in 2024/25 and direct
  G6V2S in 2025/26. All six quarters build (686 rows: 663 exact, 7 within, 16
  mismatches); 2025/26 Q1 has 15 source-CSV mismatches and 2026/27 Q1 has
  G6V2S published 88.0 vs TAF-derived 87.5182, kept as findings. Data Quality
  Maturity Index (`OF0096`) uses the monthly DQMI-103 April 2026 and DQMI-106
  July 2026 CSVs downloaded through a real browser navigation because plain
  HTTP gets HTTP 403 from Cloudflare; provider DQMI = mean of standard data
  item scores (dataset score weighted by Standard Item=1 row count) times the
  row-weighted coverage factor. All 193 Q1 and 186 Q2 published rows are
  compared (321 exact, 57 within rounding, 1 mismatch: Q1 RMY published 96.5
  vs official DQMI 59.6). The official DQMI methodology keeps zero-coverage
  providers and gives RMY 59.6; published NOF 96.5 equals the weighted mean of
  covered IAPT/MHSDS items only, omitting RMY's zero-coverage OP dataset; kept
  as a real coverage/methodology finding.
- **Additional batch builds:** `OF0041` and `OF0063` from published MHSDS
  files (OF0063 192/192 matched within tolerance; OF0041 278 rows with 207
  MHSDS rounding/source-vintage differences kept as findings); `OF1067` from
  CQC Care directory ratings snapshots (54/54 exact); `OF0077` from monthly
  Intermediate Care Table 10 workbooks (169 rows, 110 revision/source
  mismatches kept); `OF0081` from 2026/27 Q1/Q2 financial performance
  workbooks (403/403 exact; 2025/26 HTML-only reports are not built); `OF2046`
  SHMI band score and raw `OF0048`/`OF0088` 2026/27 inputs feeding
  `OF2048`/`OF2088` (20 OF2xxx score metrics remain rule-not-published and
  unverified); and 29 summary metrics from published component scores, segment
  rows and supplied flag rows using the published 2025/26 scoring code or
  2026/27 methodology manual (17,033 rows: 16,049 exact, 944 within
  tolerance, 40 segment-boundary mismatches kept; 2026/27 membership
  validated against published component rows because the technical annex is
  unpublished). New builds: `OF0102` from the trust-level 2025 NETS Overall
  Experience export of the public Power BI report (exported 2026-12-19; CSV
  SHA-256 recorded; 403/403 exact); `OF1035` and `OF1069` from CQC/NHS Surveys
  trust benchmark ODS files using the published CQC band -> NOF 1-4 mapping
  (`OF1035` 195/195 exact with the published G6V2S -> TAF/RRP merger alias for
  2024; `OF1069` 520/520 exact); `OF1080` from the public 2025/26 4x4 combined
  finance grid applied to published OF1079/OF1081 (820/820 exact); and
  `OF5000`/`OF5005`/`OF5200` from published OF5003/OF5203 segment rows and
  published OF5004/OF5007/OF5204 flag rows (820/820, 410/410 and 403/403
  exact). `OF5004`/`OF5007`/`OF5204` are recorded as published flag, no base
  data.
  Clinical trials (`OF0094`) parses the public UKCRD trust-level HTML tables
  directly (tables 0+1: 208 trust rows including 0-study `-` rows taken as 0%;
  report date 03 Dec 2026; whole-percent values; tolerance 0.5) and records the
  page URL and HTML SHA-256 in derived dimensions and the registry; all 168 Q1
  and 176 Q2 published trusts are compared, and differences are real
  source/definition differences (NIHR first-participant definition versus
  public set-up table). URLs and SHA-256 are recorded in
  `data/reference/nof_missing_dataset_collection.json`. No value is fitted,
  calibrated or invented.
- **Update rhythm:** quarterly.

## Facts and Dimensions (F&D) catalogue and England page crawl

- **Catalogue:** the live list is stored at
  `data/reference/facts_and_dimensions_catalogue.json` (8,493 entries). After
  every full run `nhs_public_data/fad.py` writes
  `data/reference/facts_and_dimensions_coverage.json`, `.csv` and `.md`: one
  row per catalogue entry with source URL, domain, status, reason, match method,
  datasets/rows added now, datasets/total rows held, and oversize gap files with
  URL and size. Active entries are classified as England public health-related
  (including wider determinants: deprivation, housing, education, employment,
  income, crime, environment, population, births/deaths, ethnicity, disability)
  or excluded as devolved/foreign, discontinued, data dictionary definitions or
  vendor-internal tables with no public data.
- **What is collected:** source pages are grouped in
  `nhs_public_data/fad_pages.json` (main job) and
  `nhs_public_data/fad_open_pages.json` (`fad-open` job: the 452 open catalogue
  pages plus retried no-data, failed and no-data-on-page entries). Adapters
  cover GOV.UK content API attachments, Geoportal and ArcGIS Hub downloads,
  OBR `/download/` redirects, Nomis API CSV, ONS, NHS England WordPress REST,
  NHSBSA collections and CKAN portal, NIHR OpenDataSoft, EES all-files ZIPs,
  OS Open Names, NHS Digital through the public mirror, Fingertips and generic
  HTML pages. There is no row cap, no per-page file cap and no global file
  budget. GOV.UK collections keep the newest published edition of each table
  series; older editions remain on GOV.UK and are counted as superseded.
- **Routing guard and big files:** the main jobs use 300 MB for single files
  and 20 MB for compressed workbooks/ZIP archives only as a routing threshold.
  Files above it (the 46 known files: 29 NHSBSA resources up to about 7.5 GB
  and 17 F&D compressed workbooks/ZIPs over 20 MB, about 21.85 GB in total) are
  written to `data/bigfiles_queue.json` (or listed in
  `nhs_public_data/fad_bigfiles.json`) with URL, byte size and page metadata.
  `.github/workflows/collect-big.yml` runs eight parallel chunks with
  `--max-file-mb 0`, streaming download and row-by-row parse. Each chunk uploads
  its big tidy Parquet parts (packed into per-area tar archives below 1.5 GB) and
  full raw originals (split into parts below 1.8 GB) to GitHub Releases, then a
  merge job joins only metadata into `data/bigfiles_storage.json`,
  `data/bigfiles_bundle.json` and the combined outputs, coverage and raw index.
  Big binaries are not committed to git or uploaded as large workflow artifacts.
  Any file that still fails stays queued and in `gap_files` with its exact URL
  and size. Users download the big files with
  `python -m nhs_public_data.fetch_bigfiles --out-dir data`.
- **No-URL entries:** entries with no source URL are matched by embedded URL or
  known official page where possible, and the rest are recorded as
  `no_data_found`/`cannot_collect` with the reason (data dictionary definition,
  vendor-internal table, CDC system table, or no official page found).
- **Update rhythm:** monthly, aligned with the daily collection schedule.

## Raw layer

- **What:** the original downloaded files, one folder per source and period,
  untouched and unparsed, with a `.source.json` sidecar for each file. The
  sidecar records the source URL, fetch date and SHA-256. `data/raw/index.json`
  lists every raw file.
- **Policy:** files up to 1 MiB are committed in full within a 24 MiB budget.
  Larger files are committed as the first 32 KiB within a 12 MiB sample budget.
  Small full originals stay in git; full originals for the big-file source are
  stored in GitHub Releases and indexed in `data/bigfiles_storage.json` (and in
  the manifest `storage` field), and `fetch-bigfiles` restores them under
  `data/raw/fad-bigfiles/full/` after checking SHA-256. The manifest records
  every raw file's URL, SHA-256, byte count and published path.
- **Why:** the raw layer is the untouched record; the tidy layer is the
  consistent schema built from it. Keeping both lets another project re-parse
  a source without re-downloading it.

## NHS England Digital (NHS Digital) statistical publications

- **URL:** <https://digital.nhs.uk/data-and-information/publications/statistical>
- **What:** curated statistical work areas listed by UKHF:
  - Hospital activity: hospital admitted patient care activity, hospital
    outpatient activity, hospital accident and emergency activity, and the
    monthly A&E attendances and emergency admissions series.
  - Mental health: Mental Health Services Monthly Statistics (MHSDS), NHS
    Talking Therapies monthly statistics including employment advisers, and
    out of area placements in mental health services.
  - Community and primary care: general practice workforce, appointments in
    general practice, NHS dental statistics, general ophthalmic services
    activity statistics, and community services statistics.
  - Prescribing and medicines: prescribing costs in hospitals and the
    community, prescriptions dispensed in the community, and practice level
    prescribing data.
  - Workforce and earnings: NHS workforce statistics and NHS staff earnings
    estimates.
  - Adult social care: adult social care activity and finance report.
  - Quality and outcomes: Quality and Outcomes Framework (QOF) achievement,
    prevalence and exceptions data, and the NHS Outcomes Framework.
- **Access method:** **Playwright Chromium (headless).** `digital.nhs.uk`
  returns HTTP 403 with a Cloudflare browser challenge to plain scripted HTTP,
  so this source uses one headless Chromium page for discovery and the browser
  context's request client for file downloads. Every other source keeps the
  plain HTTP fetcher, so the rest of the run stays fast. CI installs Playwright,
  runs `python -m playwright install --with-deps chromium`, and caches
  `~/.cache/ms-playwright` between runs. The collector uses one page at a time,
  a short delay between requests (the shared `--delay`, default 0.5 s), no
  logins and no CAPTCHA solving; it only waits for a normal page load.
  Browser file downloads retry up to 4 times with backoff on
  429/500/502/503/504 and have a 300 s download timeout. If the browser request
  still fails for a `files.digital.nhs.uk` file (for example HTTP 503 or a
  body read error), the collector retries that file with the plain HTTP
  streaming fetcher (the same one other sources use). The file entry records
  `download_route` (`playwright-chromium` or `http-fallback`) and the report
  lists each fallback under `fallback_downloads` with the original error.
  - Direct `digital.nhs.uk` pages still sometimes show an interactive
    Cloudflare Turnstile box from GitHub-hosted runners (their datacenter IP
    is challenged, and Cloudflare's challenge host
    `brunhild.challenges.cloudflare.com` publishes only IPv6 addresses). When
    the direct challenge does not clear, the same Chromium session reads the
    series and edition pages through OpenPrescribing's public NHS Digital
    mirror at `https://nhsd-proxy.openprescribing.net`. The mirror preserves
    the pages and their `files.digital.nhs.uk` file links; every recorded
    source URL is rewritten back to the canonical `digital.nhs.uk` URL, file
    downloads still go direct to `files.digital.nhs.uk`, and the run report
    records how many pages used the mirror.
- **Discovery:** for each series page the collector reads the
  **Latest statistics** link. If a series has no Latest statistics section (for
  example a discontinued series), it takes the first **Past publications**
  edition. The edition is never hardcoded. On the edition page it collects
  links to `files.digital.nhs.uk` with CSV, XLSX, XLS, ODS or ZIP extensions,
  and follows one-level **Data sets** chapter pages inside the same edition
  (used by Community Services Statistics). PDFs and other non-data links are
  ignored.
- **Selection and schema:** all CSV, XLSX, XLS, ODS and ZIP data files on the
  latest edition that pass the NHS Digital file guard are downloaded and
  parsed into the shared 18-column long schema. The NHS Digital file guard is
  1024 MB (1 GiB) by default (`--nhs-digital-max-file-mb`), so the six largest
  files on the current editions (up to 777 MB) are downloaded; other sources
  keep the shared 50 MB guard (`--max-file-mb`). XLSX workbooks are opened with
  openpyxl; ZIP archives are read for both CSV and XLSX members. If a
  published XLSX has an error-valued defined name such as `#N/A` in
  `Print_Titles` or `Print_Area`, the collector retries with only those broken
  name entries removed; cell values are unchanged. CSV field size is raised
  above the Python default 128 KiB so tables with long free-text fields parse
  without a field-size error.
  - **Row cap:** there is no NHS Digital source row cap and no per-file row
    cap. Every row in every file on the latest editions is parsed and written
    to the tidy layer. Any cell that is blank, a marker or not a number is
    recorded as a gap, never filled in. A column whose name is numeric (for
    example `COVERAGE_COUNT`) is treated as a metric when it has numbers even
    if most cells are markers such as `*`. A file with no readable metric
    columns is recorded as empty or failed with its reason. Every row keeps
    the exact file URL and SHA-256, and the manifest records the source URL,
    fetch date and licence (Open Government Licence v3.0).
- **Update rhythm:** varies by series: monthly for MHSDS, NHS Talking Therapies,
  GP workforce, GP appointments, community services, NHS workforce statistics
  and NHS staff earnings estimates; annual for hospital admitted patient care,
  hospital outpatient activity, hospital A&E activity, NHS dental statistics,
  general ophthalmic services activity statistics, prescribing costs,
  prescriptions dispensed in the community, adult social care activity and
  finance, QOF and the NHS Outcomes Framework. Some series are discontinued or
  moved: out of area placements ended at March 2024 (data moved into MHSDS),
  NHS dental statistics latest NHS Digital edition is 2022-23 (later data is on
  NHSBSA), ophthalmic activity latest NHS Digital edition is year ending March
  2020, prescribing costs latest is 2019-20, prescriptions dispensed latest is
  2007-2017, practice level prescribing moved to NHSBSA after December 2019,
  adult social care latest NHS Digital edition is 2023-24 (later reporting is
  on GOV.UK), and NHS Outcomes Framework was last updated in February 2025.
- **What still fails or is a gap:**
  - A page or file that stays on a Cloudflare/WAF challenge or returns an
    access block (including when the public NHSD mirror fallback also fails)
    is recorded per series or per file in the `blocked` list in
    `data/report.json` and in the NHS Digital section of `data/report.md`, with
    the exact URL and reason. The source is not dropped; other series and files
    still run. The OpenPrescribing mirror is a third-party convenience, not a
    publisher API; if it is unavailable, the affected page is recorded as
    blocked and the direct Playwright attempt still runs first each time.
  - Files above the 1024 MB NHS Digital file guard are skipped and listed as
    `skipped_oversize` (none on the current editions; the largest is 777 MB).
  - Some old or discontinued series have no data files on the NHS Digital
    edition page. The monthly A&E attendances and emergency admissions series
    moved to NHS England: its NHS Digital edition page links to
    <https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/>
    and has no data files. That NHS England work area is collected by the
    `nhs-england` source (`ae-waiting-times-and-activity`) and is reported in
    the NHS Digital series notes, not invented.
  - Four files with no numeric metric values are downloaded and parsed, then
    recorded as `empty` with the note "downloaded and parsed; no numeric
    metric columns (metadata or reference file, not a fetch failure)". They
    are metadata/reference files at source: AE metadata workbook, MHSDS data
    quality comments, prescribing chemical names reference, and HCHS data
    quality annex. The MHSDS data coverage CSV
    (`DQ_coverage_OctPerf_2026.csv`) has numeric `COVERAGE_COUNT` values and
    is now parsed; its `*` cells are recorded as gaps.
  - PDFs, DOCX files and external HTML links are not data files and are
    skipped. ZIP archives that contain only XLSX workbooks are now parsed
    through their XLSX members.
  - The `2019_12_Dec.zip` archive on the Practice Level Prescribing edition
    contains a second copy of `T201912PDPI BNFT.csv` (same CSV as the
    standalone link) plus address and chemical reference CSVs; both file URLs
    are parsed separately, so this table appears from two source URLs.
  - If Chromium cannot start (for example Playwright is not installed or the
    browser cannot launch), the source is reported as `failed` with the exact
    launch error and each series is listed as blocked with that reason.

## Other access notes

- HTML pages on `www.england.nhs.uk/statistics/statistical-work-areas/...`
  themselves are behind an AWS WAF challenge; only the JSON index and uploaded
  data files are used.
- Requests are one at a time with a delay (default 0.5 s), a clear user agent,
  a timeout and retry with backoff on 429 and 5xx. NHS Digital browser page loads
  and downloads share the same sequential delay; no CAPTCHA is clicked or solved. The cache stores each file by
  URL with SHA-256, ETag and Last-Modified; a cached file with a validator is
  revalidated with a conditional GET.
- All source data is published under the Open Government Licence v3.0 (or the
  publisher's stated licence). Keep the source URL and attribution when reusing
  the data.
- The raw layer is written before the manifest. If a raw file is a sample, the
  manifest records the full original's URL, SHA-256 and byte count. For
  `fad-bigfiles` the full original is stored in GitHub Releases and indexed in
  `data/bigfiles_storage.json`; `fetch-bigfiles` restores it. Other sources'
  full originals stay in `.cache/downloads` for that run.
