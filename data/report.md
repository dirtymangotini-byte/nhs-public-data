# NHS public data run report

- Run started: 2026-12-18T16:22:44Z
- Run finished: 2026-12-18T22:05:08Z
- Duration: 20543.2 seconds
- Mode: collection
- Rows in tidy dataset: 921,726,498
- Raw files recorded: 5,447 (2,078 full, 1,152 samples, 2,217 metadata only)
- Raw committed bytes: 113,134,806

## Sources

| Source | Status | Datasets | Files | Rows | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| nhs-england | ok | 143 | 143 | 51,464,613 |  |
| cqc | ok | 2 | 2 | 396,190 |  |
| nhsbsa | ok | 63 | 63 | 18,783,577 |  |
| ons | ok | 17 | 17 | 767,448 |  |
| ukhsa | ok | 10 | 23 | 260,000 |  |
| ohid-fingertips | ok | 376 | 114 | 215,656 |  |
| nhs-digital | ok | 137 | 137 | 167,050,768 | Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.; Data is published under the Open Government Licence v3.0 (OGL). |
| nhs-oversight-framework | ok | 34 | 36 | 178,804 | 14 older file(s) repeated a quarter already covered by a newer CSV vintage |
| nof-inputs | ok | 4 | 4 | 339,043 | Curated high-priority NOF gap inputs from original public publishers. This is not a full collection of the Facts and Dimensions catalogue. |
| fad-england | ok | 1320 | 3,030 | 526,154,384 |  |
| fad-open | ok | 2231 | 2,338 | 156,116,015 |  |

- `nhs-digital`: Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.
- `nhs-digital`: Data is published under the Open Government Licence v3.0 (OGL).
- `nhs-digital`: No source row cap and no per-file row cap.
- `nhs-digital`: The direct Cloudflare challenge did not clear; discovery read 42 page(s) through the public NHSD mirror https://nhsd-proxy.openprescribing.net in the same Chromium session. Recorded source URLs remain digital.nhs.uk URLs.
- `nhs-oversight-framework`: 14 older file(s) repeated a quarter already covered by a newer CSV vintage
- `nof-inputs`: Curated high-priority NOF gap inputs from original public publishers. This is not a full collection of the Facts and Dimensions catalogue.


## NHS England statistical work areas

- Discovery method: rest
- Areas: 63 total, 52 with rows, 11 empty, 0 failed, 0 skipped

| Area | Status | Period | Rows | Files | Notes |
| --- | --- | --- | ---: | ---: | --- |
| `2-hour-urgent-community-response` | ok | 2026-27 | 5,838 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `acute-provider-table` | ok | 2026-12 | 13,641 | 1 | 1 file(s) from an older period were skipped. |
| `ae-waiting-times-and-activity` | ok | 2026-11 | 397,926 | 17 | kept 17 file(s) for selected period(s) 2026-07, 2026-08, 2026-09, 2026-11; 85 other file(s) were skipped.; 1 file(s) have no stated or page period and were skipped: Quarterly-Annual-Time-Series-Sw39Tc-Revised-12.11.26-XLS-178KB-after.xls |
| `ambulance-quality-indicators` | ok | 2026-11 | 397,653 | 14 | kept 14 file(s) for selected period(s) 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-11; 42 other file(s) were skipped.; 2 file(s) have no stated or page period and were skipped: 20260130-AmbSYS-AmbCO-indicator-list.xlsx, Handover-time-series-to-20261130-reh02.xlsx; XLSX-only area: 14 XLSX file(s), no CSV for this period. |
| `bed-availability-and-occupancy` | ok | 2026-27 Q2 | 2,065 | 1 | 165 file(s) from an older period were skipped.; 6 file(s) have no stated or page period and were skipped: KH03-Occupied-by-Spec-Day-only.csv, KH03-Occupied-Day-only.csv, KH03-Available-Day-only.csv, KH03-Occupied-by-Spec-Overnight-only.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `cancelled-elective-operations` | ok | 2026 Q2 | 745 | 1 | 127 file(s) from an older period were skipped.; 42 file(s) have no stated or page period and were skipped: dh_134036.xls, dh_134035.xls, dh_134033.xls, dh_134030.xls; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `cancer-waiting-times` | ok | 2026-10 | 8,211,167 | 19 | 1 guidance/technical-note file(s) skipped, not data tables: Technical-note-on-tumour-classifications-in-31-and-62-day-combined-standards-Nov26-update.xlsx; kept 19 file(s) for selected period(s) 2026-04, 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10; 77 other file(s) were skipped.; 1 file(s) have no stated or page period and were skipped: Backlog-of-patients-waiting-longer-than-62-days-from-urgent-GP-referral-for-suspected-cancer-we-01112026.xlsx |
| `child-immunisation` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `combined-performance-summary` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `community-bed-audit` | ok | 2026-03-04 | 1,396 | 1 | XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `community-health-services-waiting-lists` | ok | 2026-27 | 222,519 | 7 | 39 file(s) from an older period were skipped.; XLSX-only area: 7 XLSX file(s), no CSV for this period. |
| `corridor-care-urgent-and-emergency-care-daily-situation-reports` | ok | 2026 | 146,726 | 7 | 7 non-CSV duplicate file(s) skipped in favour of CSV. |
| `covid-19-deaths` | ok | 2023-03-30 | 314,898 | 2 | 956 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: COVID-19-total-announced-deaths-21-May-weekly-tables.xlsx; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `covid-19-hospital-activity` | ok | 2026-11-01 | 8,460 | 1 | 32 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `covid-19-post-covid-assessment-service` | ok | 2024-02-01 | 353 | 1 | 33 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `covid-19-vaccinations` | ok | 2026-12-17 | 673 | 1 | 33 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: COVID-19-Vaccinations-of-NHS-Trust-Health-Care-Workers.xlsx, Older-Adult-Care-homes-vaccinating-80-of-staff-and-90-of-residents-1.xlsx; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `covid-19-vaccinations-archive-publications` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `covid-therapeutics-antivirals-and-neutralising-monoclonal-antibodies` | ok | 2023-07 | 3,931 | 1 | 1 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `critical-care-capacity` | ok | 2020-02 | 1,380 | 1 | 46 file(s) from an older period were skipped. |
| `cyped-waiting-times` | ok | 2022-23 Q4 | 3,155 | 3 | 50 file(s) from an older period were skipped.; XLSX-only area: 3 XLSX file(s), no CSV for this period. |
| `delayed-transfers-of-care` | ok | 2020-02 | 41,142 | 2 | 78 file(s) from an older period were skipped.; XLSX files used where no CSV file covers the same table. |
| `dementia` | ok | 2020-02 | 1,146 | 1 | 22 file(s) from an older period were skipped.; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
| `dental-commissioning` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `dental-workforce` | ok | 2024-12 | 20,647 | 2 | 1 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `diagnostic-imaging-dataset` | ok | 2026-12-17 | 9,929 | 2 | 45 file(s) from an older period were skipped.; 5 file(s) have no stated or page period and were skipped: Annex-1-DID_lookup_group.xls, Annex-1-Exam-LookUp-Table-v8.xlsx, Annex-5-DID-Interventional-procedures-version-1.xlsx, Annex-5-DID-Interventional-procedures-version-2-XLSX-438KB-2.xlsx; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `diagnostics-waiting-times-and-activity` | ok | 2026-06-11 | 139 | 1 | 23 file(s) from an older period were skipped.; 17 file(s) have no stated or page period and were skipped: DM01_Revision-Request-Form.xlsx, KH12-CSV1.csv, dh_129322.xls, dh_113804.xls; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `direct-access-audiology` | ok | 2020-02 | 176,997 | 4 | 252 file(s) from an older period were skipped.; 120 file(s) have no stated or page period and were skipped: Download-Completed-Pathways-Provider-View-–-1011-March-XLS-263K.xls, Download-Incomplete-Pathways-Provider-View-–-1011-March-XLS-107K.xls, Download-Completed-Pathways-Commissioner-View-–-1011-March-XLS-357K.xls, Download-Incomplete-Pathways-Commissioner-View-–-1011-March-XLS-116K.xls |
| `discharge-delays` | ok | 2026-11 | 45,177 | 1 | 156 file(s) from an older period were skipped.; 4 file(s) have no stated or page period and were skipped: Daily-discharge-sitrep-monthly-data-webfile-March2026v1.xlsx, Daily-discharge-sitrep-monthly-data-webfile-1-CSV-apr25v2.csv, Daily-discharge-sitrep-monthly-data-CSV-webfile-June2025v3.csv, Daily-discharge-sitrep-monthly-data-webfile-08-CSV-nov26v2.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `discharge-delays-acute-data` | ok | 2024-10 | 25,921 | 1 | 52 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: Daily-discharge-sitrep-monthly-data-webfile-May2024revised.csv, Discharge-Ready-Date-monthly-data.zip; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
| `discharge-delays-community-data` | ok | 2024-07 | 23,843 | 1 | 14 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `eip-waiting-times` | ok | 2019-09 | 6,018 | 3 | 46 file(s) from an older period were skipped. |
| `extended-access-general-practice` | ok | 2018-09 | 38,276 | 2 | 8 file(s) from an older period were skipped. |
| `flu-vaccinations` | ok | 2026-12-17 | 741 | 2 | 127 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `genomic-testing-activity` | ok | 2026-27 Q2 | 559 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `health-visitors` | ok | 2015-09 | 355 | 1 | 2 file(s) from an older period were skipped.; 2 file(s) have no stated or page period and were skipped: Total-established-workforce4.csv, Starters-and-leavers13.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `hospital-activity` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `integrated-performance-measures-monitoring` | ok | 2012-13 Q4 | 2,475 | 3 | 43 file(s) from an older period were skipped. |
| `intermediate-care` | ok | 2026-11 | 346,895 | 4 | kept 4 file(s) for selected period(s) 2026-07, 2026-08, 2026-09, 2026-11; 25 other file(s) were skipped.; XLSX-only area: 4 XLSX file(s), no CSV for this period. |
| `iucadc-new-from-april-2021` | empty | 2026-04-01/2027-03-31 | 0 | 1 | 38 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `marthas-rule` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `maternity-and-breastfeeding` | ok | 2016-17 Q4 | 40,982 | 2 | 9 file(s) from an older period were skipped.; XLSX-only area: 2 XLSX file(s), no CSV for this period. |
| `mental-health-community-teams-activity` | ok | 2019-20 Q3 | 3,321 | 2 | 44 file(s) from an older period were skipped.; 1 non-CSV duplicate file(s) skipped in favour of CSV. |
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
| `rtt-waiting-times` | ok | 2026-10 | 40,656,193 | 3 | kept 3 file(s) for selected period(s) 2026-06, 2026-09, 2026-10; 16 other file(s) were skipped. |
| `screening` | empty |  | 0 | 0 | No CSV, XLSX, XLS, ODS or ZIP file is linked from the area pages. |
| `serious-mental-illness-smi` | ok | 2023-24 Q4 | 2,287 | 1 | 21 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: Physical-Health-Checks-SMI.csv; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `supplementary-information` | ok | 2026-09 | 3,659 | 1 | 108 file(s) from an older period were skipped.; 60 file(s) have no stated or page period and were skipped: 20261016-Median-Waits-for-Breast-and-Surgery.xlsx, 20260512CommunityWaitingListMedianWaits.xlsx, T1-AE-Department-Published-revised-200426.xlsx, 20260410-Recent-change-in-RTT-performance-for-selected-providers.xlsx; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `uec-sitrep` | ok | 2026-27 | 175,705 | 4 | 5 file(s) from an older period were skipped.; XLSX-only area: 4 XLSX file(s), no CSV for this period. |
| `vaccinations-for-mpox` | ok | 2023-09-28 | 8 | 1 | 53 file(s) from an older period were skipped.; 1 file(s) have no stated or page period and were skipped: MVA-vaccinations-by-Region-Dose-and-Year.xlsx; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `vaccinations-menb` | ok | 2026-12-10 | 155 | 1 | 4 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `vaccinations-rsv` | ok | 2026-12-17 | 875 | 1 | 112 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `virtual-ward` | ok | 2026-04-01/2027-03-31 | 32 | 1 | 44 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |
| `vte` | ok | 2026-08-13 | 2,538 | 1 | 3 file(s) from an older period were skipped. |
| `winter-daily-sitreps` | ok | 2020-02-24 | 21,370 | 1 | 29 file(s) from an older period were skipped.; XLSX-only area: 1 XLSX file(s), no CSV for this period. |

## NHS England Digital (Playwright Chromium)

- Access method: playwright-chromium
- Licence: Open Government Licence v3.0 (OGL)
- Update rhythm: varies by series (monthly, quarterly and annual)
- Browser requests: 184
- Series: 19 with rows, 1 empty, 0 failed; blocked files: 0
- No row cap; file-size guard: 1024.0 MB

| Work area | Series | With rows | Datasets/files | Rows |
| --- | ---: | ---: | ---: | ---: |
| `hospital-activity` | 4 | 3 | 38 | 4,390,213 |
| `mental-health` | 3 | 3 | 18 | 2,381,663 |
| `community-primary-care` | 5 | 5 | 35 | 56,663,453 |
| `prescribing-medicines` | 3 | 3 | 6 | 74,850,831 |
| `workforce-earnings` | 2 | 2 | 18 | 7,360,130 |
| `adult-social-care` | 1 | 1 | 5 | 9,852,970 |
| `quality-outcomes` | 2 | 2 | 17 | 11,551,508 |

| Series | Work area | Latest edition | Period | Status | Rows | Files | Notes |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `hospital-admitted-patient-care-activity` | hospital-activity | Hospital Admitted Patient Care Activity, 2025-26 | 2025-26 | ok | 3,013,903 | 14 | selected first edition link outside Upcoming publications |
| `hospital-outpatient-activity` | hospital-activity | Hospital Outpatient Activity 2025-26 | 2025-26 | ok | 237,608 | 15 | selected first edition link outside Upcoming publications |
| `hospital-accident--emergency-activity` | hospital-activity | Hospital Accident & Emergency Activity, 2025-26 | 2025-26 | ok | 1,138,702 | 9 | selected first edition link outside Upcoming publications |
| `nhse-ae-attendances-and-emergency-admissions` | hospital-activity | A&E attendances and emergency admissions for February 2026 | 2026-02 | empty | 0 | 0 | selected first edition link outside Upcoming publications; NHS England publishes this monthly series at https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/ ; it is collected by the nhs-england source as area ae-waiting-times-and-activity. The NHS Digital edition page has no CSV/XLSX/XLS/ODS/ZIP data files. |
| `mental-health-services-monthly-statistics` | mental-health | Mental Health Services Monthly Statistics, Performance October 2026 | 2026-10 | ok | 2,037,539 | 11 | selected first edition link outside Upcoming publications |
| `nhs-talking-therapies-monthly-statistics-including-employment-advisors` | mental-health | NHS Talking Therapies Monthly Statistics Including Employment Advisors, Performance October 2026 | 2026-10 | ok | 210,299 | 5 | selected first edition link outside Upcoming publications |
| `out-of-area-placements-in-mental-health-services` | mental-health | Out of Area Placements in Mental Health Services, March 2024 | 2024-03 | ok | 133,825 | 2 | selected first edition link outside Upcoming publications |
| `general-and-personal-medical-services` | community-primary-care | General Practice Workforce, 30 November 2026 | 2026-11-30 | ok | 2,693,221 | 3 | selected first edition link outside Upcoming publications |
| `appointments-in-general-practice` | community-primary-care | Appointments in General Practice, October 2026 | 2026-10 | ok | 18,878,100 | 11 | selected first edition link outside Upcoming publications |
| `nhs-dental-statistics` | community-primary-care | NHS Dental Statistics for England, 2022-23, Annual Report | 2022-23 | ok | 32,332,907 | 15 | selected first edition link outside Upcoming publications |
| `general-ophthalmic-services-activity-statistics` | community-primary-care | General Ophthalmic Services Activity Statistics England, year ending 31 March 2020 | 2020-03-31 | ok | 696 | 1 | selected first edition link outside Upcoming publications |
| `community-services-statistics-for-children-young-people-and-adults` | community-primary-care | Community Services Statistics, September 2026 | 2026-09 | ok | 2,758,529 | 5 | selected first edition link outside Upcoming publications |
| `prescribing-costs-in-hospitals-and-the-community` | prescribing-medicines | Prescribing Costs in Hospitals and the Community 2019-2020 | 2019-20 | ok | 141 | 1 | selected first edition link outside Upcoming publications |
| `prescriptions-dispensed-in-the-community` | prescribing-medicines | Prescriptions Dispensed in the Community - Statistics for England, 2007-2017 | 2007-2017 | ok | 2,588 | 1 | selected first edition link outside Upcoming publications |
| `practice-level-prescribing-data` | prescribing-medicines | Practice Level Prescribing December 2019 | 2019-12 | ok | 74,848,102 | 4 | selected first edition link outside Upcoming publications |
| `nhs-workforce-statistics` | workforce-earnings | NHS Workforce Statistics - September 2026 | 2026-09 | ok | 6,582,476 | 10 | selected first edition link outside Upcoming publications |
| `nhs-staff-earnings-estimates` | workforce-earnings | NHS Staff Earnings Estimates, September 2026 | 2026-09 | ok | 777,654 | 8 | selected first edition link outside Upcoming publications |
| `adult-social-care-activity-and-finance-report` | adult-social-care | Adult Social Care Activity and Finance Report, England, 2023-24 | 2023-24 | ok | 9,852,970 | 5 | selected first edition link outside Upcoming publications |
| `quality-and-outcomes-framework-achievement-prevalence-and-exceptions-data` | quality-outcomes | Quality and Outcomes Framework, 2025-26 | 2025-26 | ok | 7,302,138 | 14 | selected first edition link outside Upcoming publications |
| `nhs-outcomes-framework` | quality-outcomes | NHS Outcomes Framework Indicators, February 2025 release | 2025-02 | ok | 4,249,370 | 3 | selected first edition link outside Upcoming publications |

## What was empty, skipped or failed

- Empty or skipped datasets: 1,634
- Failed files: 81
- Blocked files: 0
- Files with no numeric values: 7
- Files over the size guard: 0
- Files without a published period: 277
- Reported gaps (cells left out, not zero): 135,876,996

| Gap reason | Count |
| --- | ---: |
| blank cell | 75,848,689 |
| no period for row | 29,406,515 |
| not a number | 8,160,204 |
| marker '*' in the source | 7,681,828 |
| marker 'NaN' in the source | 6,585,454 |
| marker 'UNKNOWN' in the source | 4,071,042 |
| marker '[c]' in the source | 829,779 |
| marker 'NA' in the source | 810,184 |
| marker 'NONE' in the source | 755,585 |
| marker '-' in the source | 473,888 |
| marker '..' in the source | 298,637 |
| marker '[x]' in the source | 295,242 |
| marker '.' in the source | 135,823 |
| marker 'N/A' in the source | 114,968 |
| marker 'c' in the source | 71,843 |

### Area, package and dataset notes

- `nhs-england/iucadc-new-from-april-2021` file IUC-ADC-Glossary-v4.xlsx: ok IUC ADC Glossary: no numeric metric columns
- `ohid-fingertips` file all_indicators_in_profile_group_for_child_areas: empty latest data point per indicator and area
- `ohid-fingertips` file all_indicators_in_profile_group_for_child_areas: empty latest data point per indicator and area
- `ohid-fingertips` file all_indicators_in_profile_group_for_child_areas: empty latest data point per indicator and area
- `nhs-digital` file AE_2526_Metadata.xlsx: empty Front Sheet: no header row found; Version History: no numeric metric columns; Table Descriptions: no numeric metric columns; Technical Descriptions: no numeric metric columns; Column Descriptions-csv: no numeric metric columns; Measure Descriptions-PLA: no numeric metric columns; CQI Descriptions: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file MHSDS_DQ_prov_comms_Oct26.csv: empty csv: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file T201912CHEM%20SUBS.csv: empty csv: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%20-%20Data%20Quality%20Annex%2C%20September%202026.xlsx: empty Title sheet: no header row found; Notes and definitions: no numeric metric columns; DQ Annex - Core NHS: no numeric metric columns; DQ Annex - Wider NHS: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)

## Changes since the previous run

- New datasets: 4665
- Datasets that disappeared: 216
- Superseded datasets (same source and area, same or later period): 21
- Files with a new checksum: 14
- Datasets with a row-count change: 9
- Regressions: 145
  - `fad-england|government-collections-adult-social-care-finance-statistics-england|adult-social-care-finance-report-2024-to-2025-data-tables-13-nov|2024`: disappeared from the output (previously 41457 rows)
  - `fad-england|government-collections-adult-social-care-finance-statistics-england|adult-social-care-finance-report-2025-2026-data-pack|2025-26`: disappeared from the output (previously 1790366 rows)
  - `fad-england|government-collections-adult-social-care-finance-statistics-england|adult-social-care-finance-report-2025-2026-data-tables|2025-26`: disappeared from the output (previously 41685 rows)
  - `fad-england|government-collections-adult-social-care-finance-statistics-england|adult-social-care-finance-report-2025-2026-nce-data-tables|2025-26`: disappeared from the output (previously 21915 rows)
  - `fad-england|government-collections-adult-social-care-finance-statistics-england|adult-social-care-finance-report-nce-data-tables-2024-2025|2024-25`: disappeared from the output (previously 21906 rows)
  - `fad-england|government-collections-adult-social-care-finance-statistics-england|adult-social-care-finance_report-2024-2025-data-pack-24-oct|2024-25`: disappeared from the output (previously 1790452 rows)
  - `fad-england|government-collections-breastfeeding-statistics|data-tables-breastfeeding-at-6-to-8-weeks-2025-to-2026|2025`: disappeared from the output (previously 9306 rows)
  - `fad-england|government-collections-breastfeeding-statistics|quarter-1-to-quarter-2-2026-to-2027-breastfeeding-data-provisional|2026`: disappeared from the output (previously 3697 rows)
  - `fad-england|government-collections-cancer-survival-for-england|adultcancerfinal_ods_update051120|latest`: disappeared from the output (previously 570023 rows)
  - `fad-england|government-collections-cancer-survival-for-england|childhoodcancerfinal_ods|latest`: disappeared from the output (previously 270 rows)
  - `fad-england|government-collections-child-and-maternal-health-statistics|quarter-1-to-quarter-2-2026-to-2027-child-development-data-provisional|2026`: disappeared from the output (previously 26018 rows)
  - `fad-england|government-collections-child-and-maternal-health-statistics|quarter-1-to-quarter-2-2026-to-2027-health-visitor-data-provisional|2026`: disappeared from the output (previously 32506 rows)
  - `fad-england|government-collections-civil-justice-statistics-quarterly|BPC_Main_Table_Q3_2026|2026 Q3`: disappeared from the output (previously 3026 rows)
  - `fad-england|government-collections-civil-justice-statistics-quarterly|accessible-civil-justice-stats-main-tables-Apr-Jun-2026|2026-06`: disappeared from the output (previously 13052 rows)
  - `fad-england|government-collections-civil-justice-statistics-quarterly|accessible-civil-justice-stats-main-tables-Jul-Sep-2026|2026-09`: disappeared from the output (previously 11059 rows)
  - `fad-england|government-collections-civil-justice-statistics-quarterly|accessible_bpc_tables_Q3_2026|2026 Q3`: disappeared from the output (previously 3037 rows)
  - `fad-england|government-collections-civil-justice-statistics-quarterly|civil-justice-stats-main-tables-Apr-Jun-2026|2026-06`: disappeared from the output (previously 17399 rows)
  - `fad-england|government-collections-civil-justice-statistics-quarterly|civil-justice-stats-main-tables-Jul-Sep-2026|2026-09`: disappeared from the output (previously 15336 rows)
  - `fad-england|government-collections-cma-spend-over-25000|CMA_spending_over__25_000__August_2026|2026-08`: disappeared from the output (previously 32 rows)
  - `fad-england|government-collections-cma-spend-over-25000|_Over_25_Transparency_Report_Sep-26_|2026-09`: disappeared from the output (previously 50 rows)
  - `fad-england|government-collections-country-and-regional-analysis|CRA_2025_Chapter_A_tables|2025`: disappeared from the output (previously 8196 rows)
  - `fad-england|government-collections-country-and-regional-analysis|CRA_2025_Chapter_B_tables|2025`: disappeared from the output (previously 4835 rows)
  - `fad-england|government-collections-country-and-regional-analysis|CRA_2026_Chapter_A_tables_|2026`: disappeared from the output (previously 8200 rows)
  - `fad-england|government-collections-country-and-regional-analysis|CRA_2026_Chapter_B_tables_|2026`: disappeared from the output (previously 4835 rows)
  - `fad-england|government-collections-country-and-regional-analysis|CRA_2026_Database_with_population_estimates|2026`: disappeared from the output (previously 104536 rows)
  - `fad-england|government-collections-country-and-regional-analysis|CRA_2026_Interactive_Table_with_population_estimates|2026`: disappeared from the output (previously 162 rows)
  - `fad-england|government-collections-criminal-court-statistics|cc_plea_tool|latest`: disappeared from the output (previously 132 rows)
  - `fad-england|government-collections-criminal-court-statistics|cc_rdos_tool|latest`: disappeared from the output (previously 33 rows)
  - `fad-england|government-collections-criminal-court-statistics|ccsq_publication_tables_2026_Q3|2026 Q3`: disappeared from the output (previously 28039 rows)
  - `fad-england|government-collections-criminal-court-statistics|interpreters_tool|latest`: disappeared from the output (previously 143 rows)
  - `fad-england|government-collections-criminal-court-statistics|mags_rdos_tool|latest`: disappeared from the output (previously 24 rows)
  - `fad-england|government-collections-criminal-court-statistics|trials_tool|latest`: disappeared from the output (previously 112 rows)
  - `fad-england|government-collections-dbt-departmental-spending-over-25000|dbt-spending-over-25000-october-2026|2026-10`: disappeared from the output (previously 528 rows)
  - `fad-england|government-collections-dbt-departmental-spending-over-25000|dbt-spending-over-25000-september-2026|2026-09`: disappeared from the output (previously 300 rows)
  - `fad-england|government-collections-dfe-department-and-executive-agency-spend-over-25-000|Department_for_Education_and_executive_agency_spend_-_April_2026|2026-04`: disappeared from the output (previously 24578 rows)
  - `fad-england|government-collections-dfe-department-and-executive-agency-spend-over-25-000|Department_for_Education_and_executive_agency_spend_-_September_2026|2026-09`: disappeared from the output (previously 19368 rows)
  - `fad-england|government-collections-dfe-department-and-executive-agency-spend-over-25-000|Department_for_Education_and_executive_agency_spend_August_2026|2026-08`: disappeared from the output (previously 23225 rows)
  - `fad-england|government-collections-dfe-department-and-executive-agency-spend-over-25-000|Department_for_Education_and_executive_agency_spend_July_2026|2026-07`: disappeared from the output (previously 34940 rows)
  - `fad-england|government-collections-dfe-department-and-executive-agency-spend-over-25-000|Department_for_Education_and_executive_agency_spend_June_2026|2026-06`: disappeared from the output (previously 21057 rows)
  - `fad-england|government-collections-dfe-department-and-executive-agency-spend-over-25-000|Department_for_Education_and_executive_agency_spend_May_2026|2026-05`: disappeared from the output (previously 24224 rows)
  - `fad-england|government-collections-dft-departmental-spending-over-25000|dft-25k-spending-jul-26|2026-07`: disappeared from the output (previously 2485 rows)
  - `fad-england|government-collections-dft-departmental-spending-over-25000|dft-spending-over-25000-august-2026|2026-08`: disappeared from the output (previously 2114 rows)
  - `fad-england|government-collections-energy-consumption-in-the-uk|ECUK_2026_Consumption_tables|2026`: disappeared from the output (previously 14293 rows)
  - `fad-england|government-collections-energy-consumption-in-the-uk|ECUK_2026_Intensity_tables|2026`: disappeared from the output (previously 14262 rows)
  - `fad-england|government-collections-energy-consumption-in-the-uk|ECUK_2026_Primary_energy_tables|2026`: disappeared from the output (previously 672 rows)
  - `fad-england|government-collections-energy-consumption-in-the-uk|ECUK_2026_Whole_energy_flow_tables|2026`: disappeared from the output (previously 929 rows)
  - `fad-england|government-collections-family-court-statistics-quarterly|Accessible_Court_of_Protection_Tables__Jul-Sep_2026_|2026-09`: disappeared from the output (previously 1911 rows)
  - `fad-england|government-collections-family-court-statistics-quarterly|Accessible_Family_Court_Tables__Jul-Sep_2026_|2026-09`: disappeared from the output (previously 45178 rows)
  - `fad-england|government-collections-family-court-statistics-quarterly|CoP_Q3_2026|2026 Q3`: disappeared from the output (previously 2884 rows)
  - `fad-england|government-collections-family-court-statistics-quarterly|Court_of_Protection_Tables__Jul-Sep_2026_|2026-09`: disappeared from the output (previously 4334 rows)

## NHS Oversight Framework derivation

- Status: ok
- Derived Metric_IDs: OF0001, OF0005
- Derived rows: 488
- Compared rows: 488; matched: 488
- Match rate: 100.0000%
- Published Metric_IDs: 154 total, 2 derived, 152 unverified/not built
- Atlas measures: 86 total, 1 derived, 85 unverified/not built

## NHS Oversight Framework reference

- Metric definitions: `reference/nof_metrics.json` (154 Metric_IDs)
- Methodology manual: https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/

## How another repo reads this

- Raw: `data/raw/` (original files, one folder per source and period, with `.source.json` sidecars).
- Tidy: `data/tidy/` (Parquet zstd parts, partitioned by source and area).
- Index: `data/manifest.json` (`raw_files`, `dataset_files`, rows, periods, source URLs, checksums, run date).
- Raw index: `data/raw/index.json`. State: `data/state.json`. Report: `data/report.json` and `data/report.md`.
- Tidy rows: 921,726,498

## Facts and Dimensions coverage checklist

- Catalogue entries: 8,493
- Active entries: 6,475
- England health-related active entries: 3,359
- Covered England health entries: 2,226
  - Collected now: 288
  - Already held: 1,938
- Still open: 0
- No data found: 874
- Too big: 16
- Cannot collect: 3,359
- Discontinued entries: 2,018

Out-of-scope reasons:
- NHS Data Dictionary entry (definition, not data): 2,909
- NHS Digital terminology/standards release (TRUD), not a statistical dataset: 191
- data files queued for the scheduled big-file workflow; see gap_files: 16
- definition or vendor internal table, no public dataset: 41
- discontinued table: 2,018
- legacy HSCIC URL (now NHS Digital); no live source page: 5
- no source URL: ODS schema internal lookup, not a published statistical table: 1
- no source URL: sheet 3 of the PbR tariff workbook, not a standalone published dataset: 1
- no source URL: sheet 4 of the PbR tariff workbook, not a standalone published dataset: 1
- no source URL: vendor-derived join of NHS Digital ODS SCD tables, no standalone public table: 2
- no source URL: vendor-generated GP practice map built from UKHF and Ordnance Survey tables: 1
- non-England geography: 207
- source page fetch failed: FetchError: HTTP 202: browser challenge (WAF), not the page, for https://improvement.nhs.uk/resources/national-tariff-1719/: 1
- source page fetch failed: FetchError: HTTP 403 for https://commonslibrary.parliament.uk/constituency-data-broadband-coverage-and-speeds/: 3
- source page fetch failed: FetchError: HTTP 403 for https://commonslibrary.parliament.uk/research-briefings/cbp-10530/: 1
- source page fetch failed: FetchError: HTTP 403 for https://datahub.nhsbsa.nhs.uk/data-hub/data-products/public-data/prescription-dashboards-and-reports/3b9efb86-6f88-4e3c-b7e8-02f7184d64c7: 1
- source page fetch failed: FetchError: HTTP 403 for https://datahub.nhsbsa.nhs.uk/data-hub/data-products/public-data/prescription-dashboards-and-reports/43d5ac67-eb78-4e71-a66b-ae37f7473784: 1
- source page fetch failed: FetchError: HTTP 403 for https://edt.gmc-uk.org/question/trainee-question-level: 1
- source page fetch failed: FetchError: HTTP 403 for https://gp-registrations-data.nhs.uk/: 1
- source page fetch failed: FetchError: HTTP 403 for https://ico.org.uk/about-the-ico/what-we-do/register-of-fee-payers/download-the-register/: 3
- source page fetch failed: FetchError: HTTP 403 for https://nhs-gp-catchment.scwcsu.nhs.uk/data-download-hub: 1
- source page fetch failed: FetchError: HTTP 403 for https://openprescribing.net/tariff/: 1
- source page fetch failed: FetchError: HTTP 403 for https://www.gmc-uk.org/about/what-we-do-and-why/data-and-research/national-training-surveys-reports: 1
- source page fetch failed: FetchError: HTTP 404 for http://www.ons.gov.uk/ons/rel/ness/local-enterprise-partnership-profiles/index.html: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/lower-layer-super-output-areas-december-2001-population-weighted-centroids: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/lower-layer-super-output-areas-december-2011-population-weighted-centroids: 2
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/middle-layer-super-output-areas-december-2001-population-weighted-centroids: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/ons::lower-layer-super-output-areas-december-2011-ew-population-weighted-centroids-1/about: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/ons::lower-layer-super-output-areas-december-2021-ew-population-weighted-centroids-3/about: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/ons::middle-layer-super-output-areas-december-2011-ew-population-weighted-centroids/about: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/ons::middle-layer-super-output-areas-december-2021-ew-population-weighted-centroids-v2--1/about: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/output-areas-december-2001-boundaries-ew-bfe: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/output-areas-december-2001-population-weighted-centroids: 1
- source page fetch failed: FetchError: HTTP 404 for https://geoportal.statistics.gov.uk/datasets/output-areas-december-2011-boundaries-ew-bfe: 2
- source page fetch failed: TypeError: '<' not supported between instances of 'datetime.date' and 'int': 1
- source page fetch failed: unknown error: 18
- source page visited; no downloadable data file or numeric table found: 827

Oversized files listed as gaps: 79
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/management_info_dental_imd_patients_seen_population_201920_202627.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_patient_location_dental_clinical_treatment_ward_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_patient_location_dental_clinical_treatment_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_patient_location_dental_activity_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_patient_activity_201920_202425.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_pat_dental_clinical_ward_201920_202425.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_pat_dental_clinical_201920_202425.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_dental_clinical_201920_202324.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_contract_location_dental_clinical_treatment_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/geo_cont_dental_clinical_201920_202425.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_patients_seen_patient_location_201920_202627.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_patients_seen_individual_contracts_201920_202627.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_patients_seen_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_patients_seen_201920_202425.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_pat_seen_pat_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_individual_contract_activity_201920_202526.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_imd_patients_seen_patient_location_201920_202627.zip` (queued for the scheduled big-file workflow)
- `https://nhsbsa-opendata.s3.eu-west-2.amazonaws.com/dental/dental_activity_201920_202425.zip` (queued for the scheduled big-file workflow)
- `https://cms.nhsstaffsurveys.com/app/uploads/2026/03/2025_Local_breakdowns_2of2_v1.zip` (queued for the scheduled big-file workflow)
- `https://cms.nhsstaffsurveys.com/app/uploads/2026/03/2025_Local_breakdowns_1of2_v1.zip` (queued for the scheduled big-file workflow)
- ... and 59 more in the JSON report
