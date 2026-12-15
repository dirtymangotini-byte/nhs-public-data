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
  streaming reader. Legacy `.xls` is not parsed and is listed as a gap.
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
  life expectancy by local authority, suicides, UK health accounts, children's
  well-being and care-worker earnings.
- **Access:** ONS beta API <https://api.beta.ons.gov.uk/v1/datasets> (paged,
  offset based). For each matching dataset the latest version link is followed
  and the CSV (`downloads.csv`) plus CSVW metadata (`downloads.csvw`) are read.
  The CSVW column names are mapped to readable column titles.
- **Selection:** only the newest published period in each CSV is kept (for
  example the latest week in weekly deaths) so the dataset is a current
  snapshot. Census topic summaries (`TS*`, `RM*`, `ST*` ids) are population
  census tables and are excluded from the health release set.
- **Update rhythm:** weekly, quarterly and annual depending on the release.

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
