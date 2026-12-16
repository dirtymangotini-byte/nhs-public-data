# Sources and access methods

This file lists every source the collector tries, how it is reached, and what
happens when it cannot be reached without a browser or a login. Nothing in this
pipeline bypasses a login, a paywall or a browser challenge.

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
- **Gaps:** files above the file-size guard (50 MB by default) are skipped and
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

## Raw layer

- **What:** the original downloaded files, one folder per source and period,
  untouched and unparsed, with a `.source.json` sidecar for each file. The
  sidecar records the source URL, fetch date and SHA-256. `data/raw/index.json`
  lists every raw file.
- **Policy:** files up to 1 MiB are committed in full within a 24 MiB budget.
  Larger files are committed as the first 32 KiB within a 12 MiB sample budget.
  The full original always stays in the run cache, and the manifest records
  every raw file's URL, SHA-256, byte count and published path.
- **Why:** the raw layer is the untouched record; the tidy layer is the
  consistent schema built from it. Keeping both lets another project re-parse
  a source without re-downloading it.

## NHS England Digital / NHS Digital statistical publications

- **URL:** <https://digital.nhs.uk/data-and-information/publications/statistical>
- **Status:** **unsourceable unattended.** A scripted request receives HTTP 403
  with a Cloudflare browser challenge ("Just a moment..."). No browser
  workaround or login is used. The provenance probe runs on every full
  collection and records the failure in `data/report.json` and
  `data/report.md` under `sources` / `unsourceable`.
- NHS England's published statistics are still collected from the statistical
  work areas source above.

## Other access notes

- HTML pages on `www.england.nhs.uk/statistics/statistical-work-areas/...`
  themselves are behind an AWS WAF challenge; only the JSON index and uploaded
  data files are used.
- Requests are one at a time with a delay (default 0.5 s), a clear user agent,
  a timeout and retry with backoff on 429 and 5xx. The cache stores each file by
  URL with SHA-256, ETag and Last-Modified; a cached file with a validator is
  revalidated with a conditional GET.
- All source data is published under the Open Government Licence v3.0 (or the
  publisher's stated licence). Keep the source URL and attribution when reusing
  the data.
- The raw layer is written before the manifest. If a raw file is a sample, the
  manifest still records the full original's URL, SHA-256 and byte count; the
  full file is in `.cache/downloads` for that run.
