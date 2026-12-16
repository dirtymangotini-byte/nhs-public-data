# NHS public data run report

- Run started: 2026-12-16T02:19:17Z
- Run finished: 2026-12-16T02:44:41Z
- Duration: 1523.9 seconds
- Mode: collection
- Rows in tidy dataset: 31,134,182
- Raw files recorded: 388 (179 full, 209 samples, 0 metadata only)
- Raw committed bytes: 31,658,889

## Sources

| Source | Status | Datasets | Files | Rows | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| nhs-england | ok | 103 | 0 | 17,450,977 | cap 20,000,000; capped rows 0.  |
| cqc | ok | 2 | 0 | 396,140 | cap 1,000,000; capped rows 0.  |
| nhsbsa | ok | 67 | 0 | 8,465,465 | cap 10,000,000; capped rows 0.  |
| ons | ok | 17 | 0 | 476,136 | cap 1,000,000; capped rows 0.  |
| ukhsa | ok | 10 | 23 | 258,649 | cap 1,500,000; capped rows 0.  |
| ohid-fingertips | ok | 108 | 0 | 86,815 | cap 1,500,000; capped rows 0.  |
| nhs-digital | ok | 137 | 0 | 4,000,000 | cap 4,000,000; capped rows 260,205. Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.; Data is published under the Open Government Licence v3.0 (OGL). |

- `nhs-digital`: Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.
- `nhs-digital`: Data is published under the Open Government Licence v3.0 (OGL).
- `nhs-digital`: The direct Cloudflare challenge did not clear; discovery read 42 page(s) through the public NHSD mirror https://nhsd-proxy.openprescribing.net in the same Chromium session. Recorded source URLs remain digital.nhs.uk URLs.
- `nhs-digital`: 1 blocked item(s) recorded; see blocked list and docs/sources.md.
- `nhs-digital`: row cap reached; 260,205 rows were not added


## NHS England statistical work areas

- Discovery method: rest
- Areas: 63 total, 52 with rows, 11 empty, 0 failed, 0 skipped

| Area | Status | Period | Rows | Files | Notes |
| --- | --- | --- | ---: | ---: | --- |
| `2-hour-urgent-community-response` | ok | 2026-27 | 5,838 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `acute-provider-table` | ok | 2026-12 | 13,644 | 1 | 1 file(s) from an older period were skipped. |
| `ae-waiting-times-and-activity` | ok | 2026-11 | 104,106 | 5 | 96 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: Quarterly-Annual-Time-Series-Sw39Tc-Revised-12.11.26-XLS-178KB-after.xls |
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
| `critical-care-capacity` | ok | 2020-02 | 1,380 | 1 | 46 file(s) from an older period were skipped. |
| `cyped-waiting-times` | ok | 2022-23 Q4 | 802 | 3 | 50 file(s) from an older period were skipped.; XLSX-only area: 3 XLSX file(s), no CSV for this period. |
| `delayed-transfers-of-care` | ok | 2020-02 | 41,142 | 2 | 78 file(s) from an older period were skipped.; XLSX files used where no CSV file covers the same table. |
| `dementia` | ok | 2020-02 | 1,146 | 1 | 22 file(s) from an older period were skipped.; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
| `dental-commissioning` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `dental-workforce` | ok | 2024-12 | 20,647 | 2 | 1 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `diagnostic-imaging-dataset` | ok | 2026-11-26 | 7,969 | 2 | 39 file(s) from an older period were skipped.; 5 file(s) have no stated or page period and were skipped: Annex-1-DID_lookup_group.xls, Annex-1-Exam-LookUp-Table-v8.xlsx, Annex-5-DID-Interventional-procedures-version-1.xlsx, Annex-5-DID-Interventional-procedures-version-2-XLSX-438KB-2.xlsx; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `diagnostics-waiting-times-and-activity` | ok | 2026-06-11 | 139 | 1 | 23 file(s) from an older period were skipped.; 17 file(s) have no stated or page period and were skipped: DM01_Revision-Request-Form.xlsx, KH12-CSV1.csv, dh_129322.xls, dh_113804.xls; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `direct-access-audiology` | ok | 2020-02 | 176,997 | 4 | 252 file(s) from an older period were skipped.; 120 file(s) have no stated or page period and were skipped: Download-Completed-Pathways-Provider-View-–-1011-March-XLS-263K.xls, Download-Incomplete-Pathways-Provider-View-–-1011-March-XLS-107K.xls, Download-Completed-Pathways-Commissioner-View-–-1011-March-XLS-357K.xls, Download-Incomplete-Pathways-Commissioner-View-–-1011-March-XLS-116K.xls |
| `discharge-delays` | ok | 2026-11 | 86,329 | 2 | 156 file(s) from an older period were skipped.; 3 file(s) have no stated or page period and were skipped: Daily-discharge-sitrep-monthly-data-webfile-March2026v1.xlsx, Daily-discharge-sitrep-monthly-data-webfile-1-CSV-apr25v2.csv, Daily-discharge-sitrep-monthly-data-CSV-webfile-June2025v3.csv |
| `discharge-delays-acute-data` | ok | 2024-10 | 25,921 | 1 | 52 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: Daily-discharge-sitrep-monthly-data-webfile-May2024revised.csv, Discharge-Ready-Date-monthly-data.zip; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
| `discharge-delays-community-data` | ok | 2024-07 | 23,843 | 1 | 14 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `eip-waiting-times` | ok | 2019-09 | 6,018 | 3 | 46 file(s) from an older period were skipped. |
| `extended-access-general-practice` | ok | 2018-09 | 38,276 | 2 | 8 file(s) from an older period were skipped. |
| `flu-vaccinations` | ok | 2026-12-10 | 739 | 2 | 125 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `genomic-testing-activity` | ok | 2026-27 Q2 | 559 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `health-visitors` | ok | 2015-09 | 355 | 1 | 2 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: Total-established-workforce4.csv, Starters-and-leavers13.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `hospital-activity` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `integrated-performance-measures-monitoring` | ok | 2012-13 Q4 | 2,475 | 3 | 43 file(s) from an older period were skipped. |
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

## NHS England Digital (Playwright Chromium)

- Access method: playwright-chromium
- Licence: Open Government Licence v3.0 (OGL)
- Update rhythm: varies by series (monthly, quarterly and annual)
- Browser requests: 311
- Series: 18 with rows, 2 empty, 0 failed; blocked files: 1

| Work area | Series | With rows | Datasets/files | Rows |
| --- | ---: | ---: | ---: | ---: |
| `hospital-activity` | 4 | 3 | 38 | 225,818 |
| `mental-health` | 3 | 3 | 18 | 321,182 |
| `community-primary-care` | 5 | 4 | 35 | 1,545,917 |
| `prescribing-medicines` | 3 | 3 | 6 | 12,052 |
| `workforce-earnings` | 2 | 2 | 18 | 918,879 |
| `adult-social-care` | 1 | 1 | 5 | 50,981 |
| `quality-outcomes` | 2 | 2 | 17 | 925,171 |

| Series | Work area | Latest edition | Period | Status | Rows | Files | Notes |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `hospital-admitted-patient-care-activity` | hospital-activity | Hospital Admitted Patient Care Activity, 2025-26 | 2025-26 | ok | 93,782 | 14 | selected first edition link outside Upcoming publications |
| `hospital-outpatient-activity` | hospital-activity | Hospital Outpatient Activity 2025-26 | 2025-26 | ok | 124,839 | 15 | selected first edition link outside Upcoming publications |
| `hospital-accident--emergency-activity` | hospital-activity | Hospital Accident & Emergency Activity, 2025-26 | 2025-26 | ok | 7,197 | 9 | selected first edition link outside Upcoming publications |
| `nhse-ae-attendances-and-emergency-admissions` | hospital-activity | A&E attendances and emergency admissions for February 2026 | 2026-02 | empty | 0 | 0 | selected first edition link outside Upcoming publications; no CSV/XLSX/XLS/ODS/ZIP file links on the latest edition page |
| `mental-health-services-monthly-statistics` | mental-health | Mental Health Services Monthly Statistics, Performance October 2026 | 2026-10 | ok | 210,924 | 11 | selected first edition link outside Upcoming publications |
| `nhs-talking-therapies-monthly-statistics-including-employment-advisors` | mental-health | NHS Talking Therapies Monthly Statistics Including Employment Advisors, Performance October 2026 | 2026-10 | ok | 42,869 | 5 | selected first edition link outside Upcoming publications |
| `out-of-area-placements-in-mental-health-services` | mental-health | Out of Area Placements in Mental Health Services, March 2024 | 2024-03 | ok | 67,389 | 2 | selected first edition link outside Upcoming publications |
| `general-and-personal-medical-services` | community-primary-care | General Practice Workforce, 31 October 2026 | 2026-10-31 | ok | 105,184 | 3 | selected first edition link outside Upcoming publications |
| `appointments-in-general-practice` | community-primary-care | Appointments in General Practice, October 2026 | 2026-10 | ok | 768,540 | 11 | selected first edition link outside Upcoming publications |
| `nhs-dental-statistics` | community-primary-care | NHS Dental Statistics for England, 2022-23, Annual Report | 2022-23 | ok | 671,497 | 15 | selected first edition link outside Upcoming publications |
| `general-ophthalmic-services-activity-statistics` | community-primary-care | General Ophthalmic Services Activity Statistics England, year ending 31 March 2020 | 2020-03-31 | ok | 696 | 1 | selected first edition link outside Upcoming publications |
| `community-services-statistics-for-children-young-people-and-adults` | community-primary-care | Community Services Statistics, September 2026 | 2026-09 | empty | 0 | 5 | selected first edition link outside Upcoming publications |
| `prescribing-costs-in-hospitals-and-the-community` | prescribing-medicines | Prescribing Costs in Hospitals and the Community 2019-2020 | 2019-20 | ok | 141 | 1 | selected first edition link outside Upcoming publications |
| `prescriptions-dispensed-in-the-community` | prescribing-medicines | Prescriptions Dispensed in the Community - Statistics for England, 2007-2017 | 2007-2017 | ok | 2,588 | 1 | selected first edition link outside Upcoming publications |
| `practice-level-prescribing-data` | prescribing-medicines | Practice Level Prescribing December 2019 | 2019-12 | ok | 9,323 | 4 | selected first edition link outside Upcoming publications |
| `nhs-workforce-statistics` | workforce-earnings | NHS Workforce Statistics - September 2026 | 2026-09 | ok | 693,745 | 10 | selected first edition link outside Upcoming publications |
| `nhs-staff-earnings-estimates` | workforce-earnings | NHS Staff Earnings Estimates, September 2026 | 2026-09 | ok | 225,134 | 8 | selected first edition link outside Upcoming publications |
| `adult-social-care-activity-and-finance-report` | adult-social-care | Adult Social Care Activity and Finance Report, England, 2023-24 | 2023-24 | ok | 50,981 | 5 | selected first edition link outside Upcoming publications |
| `quality-and-outcomes-framework-achievement-prevalence-and-exceptions-data` | quality-outcomes | Quality and Outcomes Framework, 2025-26 | 2025-26 | ok | 925,147 | 14 | selected first edition link outside Upcoming publications |
| `nhs-outcomes-framework` | quality-outcomes | NHS Outcomes Framework Indicators, February 2025 release | 2025-02 | ok | 24 | 3 | selected first edition link outside Upcoming publications |

### Blocked NHS Digital items

- `file` adult-social-care-activity-and-finance-report https://files.digital.nhs.uk/4D/088189/CSV%20data%20pack%202023-24%20%28V2%29.zip: HTTP 503 browser challenge or access block for https://files.digital.nhs.uk/4D/088189/CSV%20data%20pack%202023-24%20%28V2%29.zip

## What was empty, skipped or failed

- Empty or skipped datasets: 67
- Failed files: 2
- Blocked files: 1
- Files over the size guard: 6
- Files without a published period: 272
- Reported gaps (cells left out, not zero): 7,389,832

| Gap reason | Count |
| --- | ---: |
| blank cell | 6,539,480 |
| marker '*' in the source | 329,182 |
| row cap reached | 260,205 |
| not a number | 147,845 |
| marker '-' in the source | 42,757 |
| marker 'NONE' in the source | 29,693 |
| marker 'c' in the source | 20,991 |
| marker 'X' in the source | 5,582 |
| blank or placeholder rating | 4,709 |
| marker '..' in the source | 3,918 |
| marker '[c]' in the source | 2,066 |
| marker '[x]' in the source | 1,257 |
| marker 'Unknown' in the source | 711 |
| marker 'NULL' in the source | 402 |
| marker '.' in the source | 379 |

### Area, package and dataset notes

- `nhs-england/cyped-waiting-times` file CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx: failed ValueError: Unable to read workbook: could not assign names from .cache/downloads/nhs-england/fb61d8898ee3/CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx.
This is most probably because the workbook source files contain some invalid XML.
Please see the exception for more details.
- `nhs-england/iucadc-new-from-april-2021` file IUC-ADC-Glossary-v4.xlsx: ok IUC ADC Glossary: no numeric metric columns
- `nhsbsa/dispensing-practices-dispensing-data`: empty 115 more unselected resources not listed; No CSV resource fits the file guard for this package.
- `nhsbsa/prescription-cost-analysis-pca-annual-statistics`: empty No CSV resource fits the file guard for this package.
- `nhsbsa/prescription-cost-analysis-pca-monthly-data`: empty 44 more unselected resources not listed; No CSV resource fits the file guard for this package.
- `ons/mid-year-pop-est`: skipped CSV is 68413226 bytes, over the file guard
- `nhs-digital` file hosp-epis-stat-admi-diag-imd-2025-26-tab.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file hosp-epis-stat-admi-proc-2025-26-tab.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file hosp-epis-stat-admi-diag-2025-26.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file hosp-epis-stat-admi-proc-2025-26.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file hosp-epis-stat-admi-pla-2025-26.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file hosp-epis-stat-outp-prim-diag-main-proc-2025-26-data.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file hosp-epis-stat-outp-pla-2025-26-tab.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file AE2526_ECDS_National_Data_Tables.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file AE2526_CQI_Open_Data_AR.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file AE_2526_ECDS_open_data_csv.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file AE_2526_ECDS_pla_output.csv: skipped_oversize file is 60846489 bytes, over the 52428800 byte limit
- `nhs-digital` file AE_2526_Metadata.xlsx: empty Front Sheet: no header row found; Version History: no numeric metric columns; Table Descriptions: no numeric metric columns; Technical Descriptions: no numeric metric columns; Column Descriptions-csv: no numeric metric columns; Measure Descriptions-PLA: no numeric metric columns; CQI Descriptions: no numeric metric columns
- `nhs-digital` file MHSDS%20Data_OctPerf_2026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file MHSDS%20Data_OAPs_OctPerf_2026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file MHSDS%20Time_Series_data_Apr_2016_Oct_Perf_2026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file MHSDS%20OAPs_Time_Series_Apr_2023_Oct_2026_Perf.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file DQ_coverage_OctPerf_2026.csv: empty csv: no numeric metric columns
- `nhs-digital` file DQ_vodim_OctPerf_2026.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file MHSDS_DQ_prov_comms_Oct26.csv: empty csv: no numeric metric columns
- `nhs-digital` file nhstalkingtherapies_month_oct_2026_activity_performance.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file nhstalkingtherapies_month_oct_2026_ea_performance.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file nhstalkingtherapies_time_series_oct_2025_oct_2026_key_measures.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file oaps-open-data-mar-2024.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file GPWIndividualCSV.102026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file GPWPracticeCSV.102026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file Appointments_GP_Daily_CSV_Oct_26.zip: skipped_oversize file is 55401449 bytes, over the 52428800 byte limit
- `nhs-digital` file Appointments_GP_Regional_CSV_Oct_26.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file Appointments_GP_National_Categories_CSV_Oct_26.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file National_Overview.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file GPAD_Annex1_Practice_Level_Breakdown_Summary_October_2026.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file Practice_Level_Crosstab_Oct_26.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file PCN_GRANULAR.csv: skipped_oversize file is 64505577 bytes, over the 52428800 byte limit
- `nhs-digital` file dental_activity_201819_202223.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file geo_dental_patients_seen_201819_202324_v2.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file dental_patients_seen_201819_202324_v2.zip: skipped_oversize file is 89202738 bytes, over the 52428800 byte limit
- `nhs-digital` file geo_dental_clinical_201819_2022223_v2.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file dental_mapping_2023_v2.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file csds-sep26-exp-core-data.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file csds-sep26-exp-hv-data.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file csds-sep26-exp-dq.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file csds-exp-metadata-v3-2.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file csds-oct26-exp-prov-data.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file T201912PDPI%20BNFT.csv: skipped_oversize file is 776786604 bytes, over the 52428800 byte limit
- `nhs-digital` file T201912CHEM%20SUBS.csv: empty csv: no numeric metric columns
- `nhs-digital` file 2019_12_Dec.zip: skipped_oversize file is 214337948 bytes, over the 52428800 byte limit
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%2C%20Trusts%20and%20core%20organisations%20-%20data%20tables%2C%20September%202026.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%2C%20Trusts%20and%20core%20organisations%20-%20CSV%20data%20files%2C%20September%202026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%2C%20Support%20organisations%20and%20central%20bodies%20-%20CSV%20data%20files%2C%20September%202026.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%20-%20Data%20Quality%20Annex%2C%20September%202026.xlsx: empty Title sheet: no header row found; Notes and definitions: no numeric metric columns; DQ Annex - Core NHS: no numeric metric columns; DQ Annex - Wider NHS: no numeric metric columns
- `nhs-digital` file Monthly%20Earnings%20Estimates%20to%20September%202026%2C%20NHS%20Trusts%20and%20other%20core%20orgs%2C%20CSV.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file Monthly%20Earnings%20Estimates%20to%20September%202026%2C%20NHS%20Support%20Orgs%20and%20Central%20Bodies%2C%20CSV.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file Monthly%20Non%20Basic%20Pay%20to%20September%202026%2C%20NHS%20Trusts%20and%20other%20core%20orgs%2C%20CSV.csv: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file Data%20Quality%20Summary%202023-24.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file CSV%20data%20pack%202023-24%20%28V2%29.zip: failed HTTP 503 browser challenge or access block for https://files.digital.nhs.uk/4D/088189/CSV%20data%20pack%202023-24%20%28V2%29.zip
- `nhs-digital` file qof-2526-prac-prev-ach-pca-cv-v2.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file qof-2526-prac-prev-ach-pca-resp.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file qof-2526-prac-prev-ach-pca-hd.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file qof-2526-prac-prev-ach-pca-neu.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file qof-2526-prac-dom-ach.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file qof-2526-prac-dom-pca-v2.xlsx: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file QOF_2526_v2.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file nhs-out-fram-feb-25-xlsx.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed
- `nhs-digital` file nhs-out-fram-feb-25-csv.zip: skipped_row_cap source row cap reached; raw file downloaded, rows not parsed

## Changes since the previous run

- New datasets: 137
- Datasets that disappeared: 0
- Files with a new checksum: 0
- Datasets with a row-count change: 0
- Regressions: 0

## How another repo reads this

- Raw: `data/raw/` (original files, one folder per source and period, with `.source.json` sidecars).
- Tidy: `data/tidy/` (Parquet zstd parts, partitioned by source and area).
- Index: `data/manifest.json` (`raw_files`, `dataset_files`, rows, periods, source URLs, checksums, run date).
- Raw index: `data/raw/index.json`. State: `data/state.json`. Report: `data/report.json` and `data/report.md`.
- Tidy rows: 31,134,182
