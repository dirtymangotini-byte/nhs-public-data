# NHS public data run report

- Run started: 2026-12-15T22:35:43Z
- Run finished: 2026-12-15T22:49:53Z
- Duration: 850.5 seconds
- Mode: collection
- Rows in tidy dataset: 26,325,784

## Sources

| Source | Status | Datasets | Files | Rows | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| nhs-england | ok | 103 | 0 | 17,368,583 |  |
| cqc | ok | 2 | 0 | 396,140 |  |
| nhsbsa | ok | 67 | 0 | 8,465,465 |  |
| ons | ok | 11 | 0 | 95,596 |  |
| nhs-digital | unsourceable | 0 | 0 | 0 | HTTP 403 for https://digital.nhs.uk/data-and-information/publications/statistical |

- `nhs-digital`: Blocked by a browser challenge (Cloudflare/WAF). Cannot be reached unattended; listed as unsourceable.


## NHS England statistical work areas

- Discovery method: rest
- Areas: 63 total, 50 with rows, 13 empty, 0 failed, 0 skipped

| Area | Status | Period | Rows | Files | Notes |
| --- | --- | --- | ---: | ---: | --- |
| `2-hour-urgent-community-response` | ok | 2026-27 | 5,838 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `acute-provider-table` | ok | 2026-12 | 13,644 | 1 | 1 file(s) from an older period were skipped. |
| `ae-waiting-times-and-activity` | ok | 2026-11 | 78,216 | 5 | 96 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: Quarterly-Annual-Time-Series-Sw39Tc-Revised-12.11.26-XLS-178KB-after.xls |
| `ambulance-quality-indicators` | ok | 2026-11 | 260,386 | 3 | 51 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: 20260130-AmbSYS-AmbCO-indicator-list.xlsx, Handover-time-series-to-20261130-reh02.xlsx; XLSX-only area: 3 XLSX file(s), no CSV for this period. |
| `bed-availability-and-occupancy` | ok | 2026-27 Q2 | 2,065 | 1 | 165 file(s) from an older period were skipped.; 6 file(s) have no stated or page period and were skipped: KH03-Occupied-by-Spec-Day-only.csv, KH03-Occupied-Day-only.csv, KH03-Available-Day-only.csv, KH03-Occupied-by-Spec-Overnight-only.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `cancelled-elective-operations` | ok | 2026 Q2 | 745 | 1 | 127 file(s) from an older period were skipped.; 42 file(s) have no stated or page period and were skipped: dh_134036.xls, dh_134035.xls, dh_134033.xls, dh_134030.xls; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `cancer-waiting-times` | ok | 2026-09 | 1,816,854 | 4 | 1 guidance/technical-note file(s) skipped, not data tables: Technical-note-on-tumour-classifications-in-31-and-62-day-combined-standards-Nov26-update.xlsx; 89 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: Backlog-of-patients-waiting-longer-than-62-days-from-urgent-GP-referral-for-suspected-cancer-we-27092026.xlsx |
| `child-immunisation` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `combined-performance-summary` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `community-bed-audit` | ok | 2026-03-04 | 1,396 | 1 | XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `community-health-services-waiting-lists` | ok | 2026-27 | 222,519 | 7 | 39 file(s) from an older period were skipped.; XLSX-only area: 7 XLSX file(s), no CSV for this period. |
| `corridor-care-urgent-and-emergency-care-daily-situation-reports` | ok | 2026 | 146,726 | 7 | 7 non-CSV duplicate file(s) skipped in favour of CSV. |
| `covid-19-deaths` | ok | 2023-03-30 | 314,898 | 2 | 956 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: COVID-19-total-announced-deaths-21-May-weekly-tables.xlsx; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `covid-19-hospital-activity` | ok | 2026-11-01 | 8,460 | 1 | 32 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `covid-19-post-covid-assessment-service` | ok | 2024-02-01 | 353 | 1 | 33 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `covid-19-vaccinations` | ok | 2026-12-10 | 1,674 | 2 | 31 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: COVID-19-Vaccinations-of-NHS-Trust-Health-Care-Workers.xlsx, Older-Adult-Care-homes-vaccinating-80-of-staff-and-90-of-residents-1.xlsx; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `covid-19-vaccinations-archive-publications` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `covid-therapeutics-antivirals-and-neutralising-monoclonal-antibodies` | ok | 2023-07 | 3,931 | 1 | 1 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `critical-care-capacity` | empty | 2020-02 | 0 | 1 | 46 file(s) from an older period were skipped. |
| `cyped-waiting-times` | ok | 2022-23 Q4 | 802 | 3 | 50 file(s) from an older period were skipped.; XLSX-only area: 3 XLSX file(s), no CSV for this period. |
| `delayed-transfers-of-care` | ok | 2020-02 | 30,792 | 2 | 78 file(s) from an older period were skipped.; XLSX files used where no CSV file covers the same table. |
| `dementia` | ok | 2020-02 | 1,146 | 1 | 22 file(s) from an older period were skipped.; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
| `dental-commissioning` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `dental-workforce` | ok | 2024-12 | 20,647 | 2 | 1 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `diagnostic-imaging-dataset` | ok | 2026-11-26 | 7,969 | 2 | 39 file(s) from an older period were skipped.; 5 file(s) have no stated or page period and were skipped: Annex-1-DID_lookup_group.xls, Annex-1-Exam-LookUp-Table-v8.xlsx, Annex-5-DID-Interventional-procedures-version-1.xlsx, Annex-5-DID-Interventional-procedures-version-2-XLSX-438KB-2.xlsx; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `diagnostics-waiting-times-and-activity` | ok | 2026-06-11 | 139 | 1 | 23 file(s) from an older period were skipped.; 17 file(s) have no stated or page period and were skipped: DM01_Revision-Request-Form.xlsx, KH12-CSV1.csv, dh_129322.xls, dh_113804.xls; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `direct-access-audiology` | ok | 2020-02 | 137,280 | 4 | 252 file(s) from an older period were skipped.; 120 file(s) have no stated or page period and were skipped: Download-Completed-Pathways-Provider-View-–-1011-March-XLS-263K.xls, Download-Incomplete-Pathways-Provider-View-–-1011-March-XLS-107K.xls, Download-Completed-Pathways-Commissioner-View-–-1011-March-XLS-357K.xls, Download-Incomplete-Pathways-Commissioner-View-–-1011-March-XLS-116K.xls |
| `discharge-delays` | ok | 2026-11 | 86,329 | 2 | 156 file(s) from an older period were skipped.; 3 file(s) have no stated or page period and were skipped: Daily-discharge-sitrep-monthly-data-webfile-March2026v1.xlsx, Daily-discharge-sitrep-monthly-data-webfile-1-CSV-apr25v2.csv, Daily-discharge-sitrep-monthly-data-CSV-webfile-June2025v3.csv |
| `discharge-delays-acute-data` | ok | 2024-10 | 25,921 | 1 | 52 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: Daily-discharge-sitrep-monthly-data-webfile-May2024revised.csv, Discharge-Ready-Date-monthly-data.zip; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
| `discharge-delays-community-data` | ok | 2024-07 | 23,843 | 1 | 14 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `eip-waiting-times` | ok | 2019-09 | 3,436 | 3 | 46 file(s) from an older period were skipped. |
| `extended-access-general-practice` | ok | 2018-09 | 38,276 | 2 | 8 file(s) from an older period were skipped. |
| `flu-vaccinations` | ok | 2026-12-10 | 739 | 2 | 125 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `genomic-testing-activity` | ok | 2026-27 Q2 | 559 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `health-visitors` | ok | 2015-09 | 355 | 1 | 2 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: Total-established-workforce4.csv, Starters-and-leavers13.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `hospital-activity` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `integrated-performance-measures-monitoring` | empty | 2012-13 Q4 | 0 | 3 | 43 file(s) from an older period were skipped. |
| `intermediate-care` | ok | 2026-11 | 86,011 | 1 | 28 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `iucadc-new-from-april-2021` | empty | 2026-04-01/2027-03-31 | 0 | 1 | 38 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `marthas-rule` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `maternity-and-breastfeeding` | ok | 2016-17 | 172,990 | 3 | 8 file(s) from an older period were skipped.; XLSX-only area: 3 XLSX file(s), no CSV for this period. |
| `mental-health-community-teams-activity` | ok | 2017-08 | 3,328 | 2 | 45 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `mixed-sex-accommodation` | ok | 2026-10 | 1,728 | 1 | 106 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `national-wheelchair` | ok | 2026-09 | 3,008 | 2 | 10 file(s) from an older period were skipped. |
| `nhs-chc-fnc` | ok | 2026-11-12 | 12,607 | 1 | 41 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: CHC-and-FNC-Metadata.xlsx; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `outpatient-referrals` | ok | 2024-03 | 2,918 | 3 | 94 file(s) from an older period were skipped.; XLSX-only area: 3 XLSX file(s), no CSV for this period. |
| `outpatient-transformation` | ok | 2026-04 | 3,127 | 1 | 5 file(s) from an older period were skipped.; 3 file(s) have no stated or page period and were skipped: PIFU-Activity-Time-Series-by-Provider-and-Specialty-1.xlsx, PIFU-Activity-by-month-and-specialty-data-extract.csv, PIFU-Activity-by-month-and-provider-data-extract.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `pat-exp` | empty |  | 0 | 0 | No published period is stated on these files or their pages; they are skipped, not given a date.; No file with a readable latest period was found. |
| `patient-safety` | ok | 2021-01-01/2024-12-31 | 61,313 | 4 | 17 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: the-lfpse-taxonomy-v6.xlsx, steis_variables.csv |
| `patient-surveys` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `polio-vaccinations-in-london-region` | ok | 2023-04-13 | 1 | 1 | 25 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `proms` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `rtt-waiting-times` | ok | 2026-10 | 13,595,835 | 1 | 18 file(s) from an older period were skipped. |
| `screening` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `serious-mental-illness-smi` | ok | 2023-24 Q4 | 2,287 | 1 | 21 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: Physical-Health-Checks-SMI.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `supplementary-information` | ok | 2026-09 | 3,659 | 1 | 108 file(s) from an older period were skipped.; 60 file(s) have no stated or page period and were skipped: 20261016-Median-Waits-for-Breast-and-Surgery.xlsx, 20260512CommunityWaitingListMedianWaits.xlsx, T1-AE-Department-Published-revised-200426.xlsx, 20260410-Recent-change-in-RTT-performance-for-selected-providers.xlsx; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `uec-sitrep` | ok | 2026-27 | 138,997 | 4 | 5 file(s) from an older period were skipped.; XLSX-only area: 4 XLSX file(s), no CSV for this period. |
| `vaccinations-for-mpox` | ok | 2023-09-28 | 8 | 1 | 53 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: MVA-vaccinations-by-Region-Dose-and-Year.xlsx; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `vaccinations-menb` | ok | 2026-12-10 | 155 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `vaccinations-rsv` | ok | 2026-12-10 | 866 | 1 | 111 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `virtual-ward` | ok | 2026-04-01/2027-03-31 | 32 | 1 | 44 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `vte` | ok | 2026-08-13 | 2,538 | 1 | 3 file(s) from an older period were skipped. |
| `winter-daily-sitreps` | ok | 2020-02-24 | 21,237 | 1 | 29 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |

## What was empty, skipped or failed

- Empty or skipped datasets: 14
- Failed files: 1
- Files over the size guard: 0
- Files without a published period: 272
- Reported gaps (cells left out, not zero): 6,679,301

| Gap reason | Count |
| --- | ---: |
| blank cell | 6,484,217 |
| not a number | 135,741 |
| marker '-' in the source | 40,110 |
| marker '*' in the source | 13,082 |
| blank or placeholder rating | 4,709 |
| marker '[x]' in the source | 800 |
| marker '[c]' in the source | 412 |
| marker '..' in the source | 82 |
| marker 'x' in the source | 81 |
| marker 'N/A' in the source | 53 |
| marker 'NULL' in the source | 12 |
| marker '--' in the source | 2 |

### Area, package and dataset notes

- `nhs-england/ae-waiting-times-and-activity` file Monthly-AE-Time-Series-November-2026-GR37dc.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/ae-waiting-times-and-activity` file November-26-AE-by-provider-Lx3n7.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/critical-care-capacity` file MSitRep-Timeseries-February-2020-alHTC.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/cyped-waiting-times` file CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx: failed ValueError: Unable to read workbook: could not assign names from .cache/downloads/nhs-england/fb61d8898ee3/CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx.
This is most probably because the workbook source files contain some invalid XML.
Please see the exception for more details.
- `nhs-england/delayed-transfers-of-care` file DTOC-England-Timeseries-February-2020-4W5PA.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/direct-access-audiology` file ADWT-Timeseries-Feb20-XLS-59K.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/direct-access-audiology` file Completed-Pathways-Commissioner-Provider-View-Feb20-XLS-224K.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/direct-access-audiology` file Incomplete-Pathways-Commissioner-Provider-View-Feb20-XLS-219K.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/eip-waiting-times` file EIP-Publication-Sep19-XLS-.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/integrated-performance-measures-monitoring` file Diabetes-Web-file-Q4-2012-13.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/integrated-performance-measures-monitoring` file Health-Checks-web-file-Q4-2012-13.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/integrated-performance-measures-monitoring` file Maternity-Web-file-Q4-2012-13-v2.xls: ok legacy .xls format is not supported; listed as a gap
- `nhs-england/iucadc-new-from-april-2021` file IUC-ADC-Glossary-v4.xlsx: ok IUC ADC Glossary: no numeric metric columns
- `nhsbsa/dispensing-practices-dispensing-data`: empty 115 more unselected resources not listed; No CSV resource fits the file guard for this package.
- `nhsbsa/prescription-cost-analysis-pca-annual-statistics`: empty No CSV resource fits the file guard for this package.
- `nhsbsa/prescription-cost-analysis-pca-monthly-data`: empty 44 more unselected resources not listed; No CSV resource fits the file guard for this package.

## Changes since the previous run

- New datasets: 183
- Datasets that disappeared: 0
- Files with a new checksum: 0
- Datasets with a row-count change: 0
- Regressions: 0

## How another repo reads this

- Data: `data/tidy/` (Parquet zstd parts, partitioned by source and area).
- Index: `data/manifest.json` (`dataset_files`, rows, periods, source URLs, checksums, run date).
- State: `data/state.json`. Report: `data/report.json` and `data/report.md`.
- Tidy rows: 26,325,784
