# NHS public data run report

- Run started: 2026-12-16T07:35:10Z
- Run finished: 2026-12-16T08:36:31Z
- Duration: 3681.3 seconds
- Mode: collection
- Rows in tidy dataset: 63,748,598
- Raw files recorded: 395 (179 full, 216 samples, 0 metadata only)
- Raw committed bytes: 31,888,265

## Sources

| Source | Status | Datasets | Files | Rows | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| nhs-england | ok | 103 | 0 | 17,451,511 | cap 20,000,000; capped rows 0.  |
| cqc | ok | 2 | 0 | 396,140 | cap 1,000,000; capped rows 0.  |
| nhsbsa | ok | 67 | 0 | 8,465,465 | cap 10,000,000; capped rows 0.  |
| ons | ok | 17 | 0 | 476,136 | cap 1,000,000; capped rows 0.  |
| ukhsa | ok | 10 | 23 | 260,000 | cap 1,500,000; capped rows 0.  |
| ohid-fingertips | ok | 108 | 0 | 86,815 | cap 1,500,000; capped rows 0.  |
| nhs-digital | ok | 137 | 0 | 36,612,531 | Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.; Data is published under the Open Government Licence v3.0 (OGL). |

- `nhs-digital`: Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.
- `nhs-digital`: Data is published under the Open Government Licence v3.0 (OGL).
- `nhs-digital`: Per-file tidy row cap: 1,000,000 rows; no source row cap. 20 file(s) reached the per-file cap.
- `nhs-digital`: 7 file(s) were downloaded through the plain HTTP streaming fallback after the browser download failed; see fallback_downloads.
- `nhs-digital`: The direct Cloudflare challenge did not clear; discovery read 42 page(s) through the public NHSD mirror https://nhsd-proxy.openprescribing.net in the same Chromium session. Recorded source URLs remain digital.nhs.uk URLs.


## NHS England statistical work areas

- Discovery method: rest
- Areas: 63 total, 52 with rows, 11 empty, 0 failed, 0 skipped

| Area | Status | Period | Rows | Files | Notes |
| --- | --- | --- | ---: | ---: | --- |
| `2-hour-urgent-community-response` | ok | 2026-27 | 5,838 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `acute-provider-table` | ok | 2026-12 | 13,644 | 1 | 1 file(s) from an older period were skipped. |
| `ae-waiting-times-and-activity` | ok | 2026-11 | 104,507 | 5 | 96 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: Quarterly-Annual-Time-Series-Sw39Tc-Revised-12.11.26-XLS-178KB-after.xls |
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
| `winter-daily-sitreps` | ok | 2020-02-24 | 21,370 | 1 | 29 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |

## NHS England Digital (Playwright Chromium)

- Access method: playwright-chromium
- Licence: Open Government Licence v3.0 (OGL)
- Update rhythm: varies by series (monthly, quarterly and annual)
- Browser requests: 213
- Series: 19 with rows, 1 empty, 0 failed; blocked files: 0
- Per-file tidy row cap: 1,000,000 rows; files capped: 20; file-size guard: 1024.0 MB

| Work area | Series | With rows | Datasets/files | Rows |
| --- | ---: | ---: | ---: | ---: |
| `hospital-activity` | 4 | 3 | 38 | 4,284,081 |
| `mental-health` | 3 | 3 | 18 | 2,246,929 |
| `community-primary-care` | 5 | 5 | 35 | 14,498,934 |
| `prescribing-medicines` | 3 | 3 | 6 | 2,012,052 |
| `workforce-earnings` | 2 | 2 | 18 | 4,362,797 |
| `adult-social-care` | 1 | 1 | 5 | 1,051,392 |
| `quality-outcomes` | 2 | 2 | 17 | 8,156,346 |

| Series | Work area | Latest edition | Period | Status | Rows | Files | Notes |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `hospital-admitted-patient-care-activity` | hospital-activity | Hospital Admitted Patient Care Activity, 2025-26 | 2025-26 | ok | 2,907,771 | 14 | selected first edition link outside Upcoming publications |
| `hospital-outpatient-activity` | hospital-activity | Hospital Outpatient Activity 2025-26 | 2025-26 | ok | 237,608 | 15 | selected first edition link outside Upcoming publications |
| `hospital-accident--emergency-activity` | hospital-activity | Hospital Accident & Emergency Activity, 2025-26 | 2025-26 | ok | 1,138,702 | 9 | selected first edition link outside Upcoming publications |
| `nhse-ae-attendances-and-emergency-admissions` | hospital-activity | A&E attendances and emergency admissions for February 2026 | 2026-02 | empty | 0 | 0 | selected first edition link outside Upcoming publications; NHS England publishes this monthly series at https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/ ; it is collected by the nhs-england source as area ae-waiting-times-and-activity. The NHS Digital edition page has no CSV/XLSX/XLS/ODS/ZIP data files. |
| `mental-health-services-monthly-statistics` | mental-health | Mental Health Services Monthly Statistics, Performance October 2026 | 2026-10 | ok | 1,902,805 | 11 | selected first edition link outside Upcoming publications |
| `nhs-talking-therapies-monthly-statistics-including-employment-advisors` | mental-health | NHS Talking Therapies Monthly Statistics Including Employment Advisors, Performance October 2026 | 2026-10 | ok | 210,299 | 5 | selected first edition link outside Upcoming publications |
| `out-of-area-placements-in-mental-health-services` | mental-health | Out of Area Placements in Mental Health Services, March 2024 | 2024-03 | ok | 133,825 | 2 | selected first edition link outside Upcoming publications |
| `general-and-personal-medical-services` | community-primary-care | General Practice Workforce, 31 October 2026 | 2026-10-31 | ok | 1,731,087 | 3 | selected first edition link outside Upcoming publications |
| `appointments-in-general-practice` | community-primary-care | Appointments in General Practice, October 2026 | 2026-10 | ok | 5,835,745 | 11 | selected first edition link outside Upcoming publications |
| `nhs-dental-statistics` | community-primary-care | NHS Dental Statistics for England, 2022-23, Annual Report | 2022-23 | ok | 4,758,590 | 15 | selected first edition link outside Upcoming publications |
| `general-ophthalmic-services-activity-statistics` | community-primary-care | General Ophthalmic Services Activity Statistics England, year ending 31 March 2020 | 2020-03-31 | ok | 696 | 1 | selected first edition link outside Upcoming publications |
| `community-services-statistics-for-children-young-people-and-adults` | community-primary-care | Community Services Statistics, September 2026 | 2026-09 | ok | 2,172,816 | 5 | selected first edition link outside Upcoming publications |
| `prescribing-costs-in-hospitals-and-the-community` | prescribing-medicines | Prescribing Costs in Hospitals and the Community 2019-2020 | 2019-20 | ok | 141 | 1 | selected first edition link outside Upcoming publications |
| `prescriptions-dispensed-in-the-community` | prescribing-medicines | Prescriptions Dispensed in the Community - Statistics for England, 2007-2017 | 2007-2017 | ok | 2,588 | 1 | selected first edition link outside Upcoming publications |
| `practice-level-prescribing-data` | prescribing-medicines | Practice Level Prescribing December 2019 | 2019-12 | ok | 2,009,323 | 4 | selected first edition link outside Upcoming publications |
| `nhs-workforce-statistics` | workforce-earnings | NHS Workforce Statistics - September 2026 | 2026-09 | ok | 3,585,143 | 10 | selected first edition link outside Upcoming publications |
| `nhs-staff-earnings-estimates` | workforce-earnings | NHS Staff Earnings Estimates, September 2026 | 2026-09 | ok | 777,654 | 8 | selected first edition link outside Upcoming publications |
| `adult-social-care-activity-and-finance-report` | adult-social-care | Adult Social Care Activity and Finance Report, England, 2023-24 | 2023-24 | ok | 1,051,392 | 5 | selected first edition link outside Upcoming publications |
| `quality-and-outcomes-framework-achievement-prevalence-and-exceptions-data` | quality-outcomes | Quality and Outcomes Framework, 2025-26 | 2025-26 | ok | 6,156,322 | 14 | selected first edition link outside Upcoming publications |
| `nhs-outcomes-framework` | quality-outcomes | NHS Outcomes Framework Indicators, February 2025 release | 2025-02 | ok | 2,000,024 | 3 | selected first edition link outside Upcoming publications |

### NHS Digital plain HTTP download fallback

- `practice-level-prescribing-data` https://files.digital.nhs.uk/5A/CA6C2E/2019_12_Dec.zip: browser download failed (browser download body failed for https://files.digital.nhs.uk/5A/CA6C2E/2019_12_Dec.zip: APIResponse.body: Response has been disposed); plain HTTP streaming fallback worked
- `practice-level-prescribing-data` https://files.digital.nhs.uk/82/4A18B0/T201912PDPI%20BNFT.csv: browser download failed (browser request failed for https://files.digital.nhs.uk/82/4A18B0/T201912PDPI%20BNFT.csv: Playwright connection closed); plain HTTP streaming fallback worked
- `community-services-statistics-for-children-young-people-and-adults` https://files.digital.nhs.uk/5B/94EA24/csds-sep26-exp-core-data.zip: browser download failed (browser request failed for https://files.digital.nhs.uk/5B/94EA24/csds-sep26-exp-core-data.zip: Playwright connection closed); plain HTTP streaming fallback worked
- `community-services-statistics-for-children-young-people-and-adults` https://files.digital.nhs.uk/1D/98B480/csds-sep26-exp-hv-data.csv: browser download failed (browser request failed for https://files.digital.nhs.uk/1D/98B480/csds-sep26-exp-hv-data.csv: Playwright connection closed); plain HTTP streaming fallback worked
- `community-services-statistics-for-children-young-people-and-adults` https://files.digital.nhs.uk/76/4B97AB/csds-sep26-exp-dq.csv: browser download failed (browser request failed for https://files.digital.nhs.uk/76/4B97AB/csds-sep26-exp-dq.csv: Playwright connection closed); plain HTTP streaming fallback worked
- `community-services-statistics-for-children-young-people-and-adults` https://files.digital.nhs.uk/0C/7E779B/csds-exp-metadata-v3-2.xlsx: browser download failed (browser request failed for https://files.digital.nhs.uk/0C/7E779B/csds-exp-metadata-v3-2.xlsx: Playwright connection closed); plain HTTP streaming fallback worked
- `community-services-statistics-for-children-young-people-and-adults` https://files.digital.nhs.uk/38/BA0840/csds-oct26-exp-prov-data.zip: browser download failed (browser request failed for https://files.digital.nhs.uk/38/BA0840/csds-oct26-exp-prov-data.zip: Playwright connection closed); plain HTTP streaming fallback worked

## What was empty, skipped or failed

- Empty or skipped datasets: 8
- Failed files: 1
- Blocked files: 0
- Files at the per-file row cap: 20
- Files with no numeric values: 4
- Files over the size guard: 0
- Files without a published period: 272
- Reported gaps (cells left out, not zero): 13,903,035

| Gap reason | Count |
| --- | ---: |
| blank cell | 6,677,600 |
| marker '*' in the source | 5,515,991 |
| not a number | 843,439 |
| marker 'NONE' in the source | 755,585 |
| marker '-' in the source | 45,201 |
| marker 'c' in the source | 28,884 |
| marker 'X' in the source | 12,514 |
| marker '[x]' in the source | 5,250 |
| blank or placeholder rating | 4,709 |
| marker '..' in the source | 3,918 |
| marker 'NA' in the source | 3,432 |
| marker '[c]' in the source | 2,066 |
| marker 'z' in the source | 1,258 |
| marker 'Unknown' in the source | 951 |
| marker ':' in the source | 598 |

### Area, package and dataset notes

- `nhs-england/cyped-waiting-times` file CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx: failed ValueError: Unable to read workbook: could not assign names from .cache/downloads/nhs-england/fb61d8898ee3/CYPED-Publication-Q4-2022-23-Provider-SubICB-new-codes-V2-1.xlsx.
This is most probably because the workbook source files contain some invalid XML.
Please see the exception for more details.
- `nhs-england/iucadc-new-from-april-2021` file IUC-ADC-Glossary-v4.xlsx: ok IUC ADC Glossary: no numeric metric columns
- `nhsbsa/dispensing-practices-dispensing-data`: empty 115 more unselected resources not listed; No CSV resource fits the file guard for this package.
- `nhsbsa/prescription-cost-analysis-pca-annual-statistics`: empty No CSV resource fits the file guard for this package.
- `nhsbsa/prescription-cost-analysis-pca-monthly-data`: empty 44 more unselected resources not listed; No CSV resource fits the file guard for this package.
- `ons/mid-year-pop-est`: skipped CSV is 68413226 bytes, over the file guard
- `nhs-digital` file hosp-epis-stat-admi-diag-imd-2025-26-tab.xlsx: capped Diagnosis Introduction: no numeric metric columns; stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file AE_2526_Metadata.xlsx: empty Front Sheet: no header row found; Version History: no numeric metric columns; Table Descriptions: no numeric metric columns; Technical Descriptions: no numeric metric columns; Column Descriptions-csv: no numeric metric columns; Measure Descriptions-PLA: no numeric metric columns; CQI Descriptions: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file MHSDS_DQ_prov_comms_Oct26.csv: empty csv: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file GPWPracticeCSV.102026.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file Appointments_GP_Daily_CSV_Oct_26.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file Appointments_GP_National_Categories_CSV_Oct_26.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file Practice_Level_Crosstab_Oct_26.zip: capped Mapping.csv: no numeric metric columns; stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file dental_activity_201819_202223.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file geo_dental_patients_seen_201819_202324_v2.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file dental_patients_seen_201819_202324_v2.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file geo_dental_clinical_201819_2022223_v2.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file csds-sep26-exp-core-data.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file csds-oct26-exp-prov-data.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file T201912PDPI%20BNFT.csv: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file T201912CHEM%20SUBS.csv: empty csv: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file 2019_12_Dec.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%2C%20Trusts%20and%20core%20organisations%20-%20data%20tables%2C%20September%202026.xlsx: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%2C%20Trusts%20and%20core%20organisations%20-%20CSV%20data%20files%2C%20September%202026.zip: capped Core 0. CSV data files description, notes and metadata.xlsx: CSV description: no numeric metric columns; Core 0. CSV data files description, notes and metadata.xlsx: CSV data items: no numeric metric columns; stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%20-%20Data%20Quality%20Annex%2C%20September%202026.xlsx: empty Title sheet: no header row found; Notes and definitions: no numeric metric columns; DQ Annex - Core NHS: no numeric metric columns; DQ Annex - Wider NHS: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file CSV%20data%20pack%202023-24%20%28V2%29.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file qof-2526-prac-prev-ach-pca-cv-v2.xlsx: capped Title sheet: no numeric metric columns; Notes and definitions: no numeric metric columns; stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file QOF_2526_v2.zip: capped MAPPING_NHS_GEOGRAPHIES_2526.csv: no numeric metric columns; stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file nhs-out-fram-feb-25-xlsx.zip: capped NHSOF_3a_I00711_D.xlsx: Title sheet: no numeric metric columns; NHSOF_3a_I00711_D.xlsx: Notes and definitions: no header row found; NHSOF_5.1_I00675_D.xlsx: Title sheet: no numeric metric columns; NHSOF_5.1_I00675_D.xlsx: Notes and definitions: no numeric metric columns; NHSOF_2.3.i_I00708_D.xlsx: Title sheet: no numeric metric columns; NHSOF_2.3.i_I00708_D.xlsx: Notes and definitions: no header row found; stopped at the per-file row limit of 1,000,000; rest of file not parsed
- `nhs-digital` file nhs-out-fram-feb-25-csv.zip: capped stopped at the per-file row limit of 1,000,000; rest of file not parsed

## Changes since the previous run

- New datasets: 0
- Datasets that disappeared: 0
- Files with a new checksum: 7
- Datasets with a row-count change: 68
- Regressions: 0

## How another repo reads this

- Raw: `data/raw/` (original files, one folder per source and period, with `.source.json` sidecars).
- Tidy: `data/tidy/` (Parquet zstd parts, partitioned by source and area).
- Index: `data/manifest.json` (`raw_files`, `dataset_files`, rows, periods, source URLs, checksums, run date).
- Raw index: `data/raw/index.json`. State: `data/state.json`. Report: `data/report.json` and `data/report.md`.
- Tidy rows: 63,748,598
