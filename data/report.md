# NHS public data run report

- Run started: 2026-12-18T09:08:49Z
- Run finished: 2026-12-18T11:48:52Z
- Duration: 9602.8 seconds
- Mode: collection
- Rows in tidy dataset: 265,672,525
- Raw files recorded: 1,010 (351 full, 384 samples, 275 metadata only)
- Raw committed bytes: 37,697,576

## Sources

| Source | Status | Datasets | Files | Rows | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| nhs-england | ok | 143 | 0 | 51,464,616 | cap 60,000,000; capped rows 0.  |
| cqc | ok | 2 | 0 | 396,190 | cap 1,000,000; capped rows 0.  |
| nhsbsa | ok | 63 | 0 | 15,000,000 | cap 15,000,000; capped rows 669,861.  |
| ons | ok | 17 | 0 | 767,448 | cap 1,000,000; capped rows 0.  |
| ukhsa | ok | 10 | 23 | 260,000 | cap 1,500,000; capped rows 0.  |
| ohid-fingertips | ok | 376 | 0 | 215,656 | cap 5,000,000; capped rows 0.  |
| nhs-digital | ok | 137 | 0 | 167,050,768 | Discovery and downloads use one headless Chromium session (Playwright); other sources keep the plain HTTP fetcher.; Data is published under the Open Government Licence v3.0 (OGL). |
| nhs-oversight-framework | ok | 34 | 36 | 178,804 | 14 older file(s) repeated a quarter already covered by a newer CSV vintage |
| nof-inputs | ok | 4 | 0 | 339,043 | Curated high-priority NOF gap inputs from original public publishers. This is not a full collection of the Facts and Dimensions catalogue. |
| fad-england | ok | 483 | 0 | 30,000,000 | cap 30,000,000; capped rows 168,893.  |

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
| `acute-provider-table` | ok | 2026-12 | 13,644 | 1 | 1 file(s) from an older period were skipped. |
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
- Browser requests: 183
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

- Empty or skipped datasets: 233
- Failed files: 8
- Blocked files: 0
- Files with no numeric values: 7
- Files over the size guard: 46
- Files without a published period: 277
- Reported gaps (cells left out, not zero): 42,202,240

| Gap reason | Count |
| --- | ---: |
| blank cell | 24,825,343 |
| marker '*' in the source | 7,260,092 |
| not a number | 3,982,701 |
| no period for row | 3,105,057 |
| row cap reached | 838,754 |
| marker 'NONE' in the source | 755,585 |
| marker '[c]' in the source | 701,692 |
| marker '[x]' in the source | 132,656 |
| marker 'N/A' in the source | 113,913 |
| marker '-' in the source | 111,642 |
| marker '.' in the source | 107,209 |
| Median_value blank or placeholder | 44,980 |
| Lower_quartile blank or placeholder | 44,980 |
| Upper_quartile blank or placeholder | 44,980 |
| marker 'c' in the source | 30,235 |

### Area, package and dataset notes

- `nhs-england/iucadc-new-from-april-2021` file IUC-ADC-Glossary-v4.xlsx: ok IUC ADC Glossary: no numeric metric columns
- `nhsbsa/prescription-cost-analysis-pca-monthly-data`: empty 
- `ohid-fingertips` file all_indicators_in_profile_group_for_child_areas: empty latest data point per indicator and area
- `ohid-fingertips` file all_indicators_in_profile_group_for_child_areas: empty latest data point per indicator and area
- `ohid-fingertips` file all_indicators_in_profile_group_for_child_areas: empty latest data point per indicator and area
- `nhs-digital` file AE_2526_Metadata.xlsx: empty Front Sheet: no header row found; Version History: no numeric metric columns; Table Descriptions: no numeric metric columns; Technical Descriptions: no numeric metric columns; Column Descriptions-csv: no numeric metric columns; Measure Descriptions-PLA: no numeric metric columns; CQI Descriptions: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file MHSDS_DQ_prov_comms_Oct26.csv: empty csv: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file T201912CHEM%20SUBS.csv: empty csv: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)
- `nhs-digital` file NHS%20HCHS%20Workforce%20Statistics%20-%20Data%20Quality%20Annex%2C%20September%202026.xlsx: empty Title sheet: no header row found; Notes and definitions: no numeric metric columns; DQ Annex - Core NHS: no numeric metric columns; DQ Annex - Wider NHS: no numeric metric columns; downloaded and parsed; no numeric metric columns (metadata or reference file, not a fetch failure)

## Changes since the previous run

- New datasets: 237
- Datasets that disappeared: 3
- Superseded datasets (same source and area, same or later period): 3
- Files with a new checksum: 0
- Datasets with a row-count change: 2
- Regressions: 0

## NHS Oversight Framework derivation

- Status: ok
- Derived Metric_IDs: OF0001, OF0005, OF0020
- Derived rows: 621
- Compared rows: 621; matched: 621
- Match rate: 100.0000%
- Published Metric_IDs: 154 total, 3 derived, 151 unverified/not built
- Atlas measures: 86 total, 2 derived, 84 unverified/not built

## NHS Oversight Framework reference

- Metric definitions: `reference/nof_metrics.json` (154 Metric_IDs)
- Methodology manual: https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/

## How another repo reads this

- Raw: `data/raw/` (original files, one folder per source and period, with `.source.json` sidecars).
- Tidy: `data/tidy/` (Parquet zstd parts, partitioned by source and area).
- Index: `data/manifest.json` (`raw_files`, `dataset_files`, rows, periods, source URLs, checksums, run date).
- Raw index: `data/raw/index.json`. State: `data/state.json`. Report: `data/report.json` and `data/report.md`.
- Tidy rows: 265,672,525

## Facts and Dimensions coverage checklist

- Catalogue entries: 8,493
- Active entries: 6,475
- England health-related active entries: 3,359
- Covered England health entries: 1,940
  - Collected now: 849
  - Already held: 1,091
- Still open: 452
- No data found: 700
- Too big: 24
- Cannot collect: 3,359
- Discontinued entries: 2,018

Out-of-scope reasons:
- NHS Data Dictionary entry (definition, not data): 2,909
- NHS Digital terminology/standards release (TRUD), not a statistical dataset: 191
- active England/UK public table not yet collected: 452
- all reachable data files on this page are over the file guard; see gap_files: 24
- definition or vendor internal table, no public dataset: 41
- discontinued table: 2,018
- legacy HSCIC URL (now NHS Digital); no live source page: 5
- no source URL: ODS schema internal lookup, not a published statistical table: 1
- no source URL: sheet 3 of the PbR tariff workbook, not a standalone published dataset: 1
- no source URL: sheet 4 of the PbR tariff workbook, not a standalone published dataset: 1
- no source URL: vendor-derived join of NHS Digital ODS SCD tables, no standalone public table: 2
- no source URL: vendor-generated GP practice map built from UKHF and Ordnance Survey tables: 1
- non-England geography: 207
- source page fetch failed: FetchError: HTTP 404 for http://www.ons.gov.uk/ons/rel/ness/local-enterprise-partnership-profiles/index.html: 1
- source page fetch failed: unknown error: 2
- source page visited; no downloadable data file or numeric table found: 697

Oversized files listed as gaps: 46
- `https://opendata.nhsbsa.net/dataset/b892adea-e113-4169-b189-055e7663b1db/resource/6dbf06c4-95ee-4bdb-8c06-8b8be6eb568b/download/sdc_geo_dental_imd_patients_seen_patient_location_201920_202627.csv` (size 438009921 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/b892adea-e113-4169-b189-055e7663b1db/resource/6ee29a99-14a2-435b-aef4-a31dd173dece/download/geo_patient_location_dental_clinical_treatment_ward_201920_202526.csv` (size 7489032449 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/b892adea-e113-4169-b189-055e7663b1db/resource/c7600e52-7bf5-4aa6-aec1-9fe24ddc6b5e/download/geo_patient_location_dental_clinical_201920_202526.csv` (size 511349430 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/b892adea-e113-4169-b189-055e7663b1db/resource/85e6339e-0a83-47b1-8f60-7c64a74b014e/download/geo_contract_location_dental_clinical_201920_202526.csv` (size 502665580 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/b892adea-e113-4169-b189-055e7663b1db/resource/10acba59-17ae-4d52-95f4-7b69909356b5/download/sdc_dental_patients_seen_individual_contracts_201920_202627.csv` (size 1030814431 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/b892adea-e113-4169-b189-055e7663b1db/resource/626c970d-5016-437f-b02b-311645eca03a/download/sdc_geo_dental_patients_seen_patient_location_201920_202627.csv` (size 844611860 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/c0861d07-b0c7-440b-9657-e25b2a9fb769/download/pca_stp_snomed_2021_2022.csv` (size 319563875 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/ea753e03-3631-4ab0-99c7-10aad13e4f74/download/pca_stp_snomed_2020_2021.csv` (size 322955758 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/23e8a5b3-da96-47bb-9153-354cf09b2f58/download/pca_stp_snomed_2020.csv` (size 321274015 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/859b5124-7166-4197-9a08-d706e93905c8/download/pca_stp_snomed_2019_2020.csv` (size 337289879 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/5dcd7321-8258-4668-82de-23ced7f6bbbc/download/pca_stp_snomed_2019.csv` (size 335610272 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/30a0d47d-17c9-421c-adbf-7917ca1b911c/download/pca_stp_snomed_2018_2019.csv` (size 358649590 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/b61375e5-ff50-4619-9d3f-b0daf9e2ce3d/download/pca_stp_snomed_2018.csv` (size 355398192 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/772eb4fd-fdfb-42fd-84b8-da18bc762412/download/pca_stp_snomed_2017_2018.csv` (size 357836621 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/ed3df1d5-3225-48d1-a030-3b8402da84de/download/pca_stp_snomed_2017.csv` (size 355860020 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/82e7bc60-8a4a-434b-9720-a46135ca34a8/download/pca_stp_snomed_2016_2017.csv` (size 363699474 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/83b95097-3845-46d8-b58d-f53b45cb9b85/download/pca_stp_snomed_2016.csv` (size 359371775 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/2473fd72-465b-411f-817b-dcf766421c83/download/pca_stp_snomed_2015_2016.csv` (size 357195185 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/e1345538-d934-4448-a3cf-e1832daaf14b/download/pca_stp_snomed_2015.csv` (size 350373382 bytes is over the file guard)
- `https://opendata.nhsbsa.net/dataset/52423b6a-9605-4620-a425-2d4f9c323873/resource/38bd586a-da64-44cf-b218-e22307c79827/download/pca_stp_snomed_2014_2015.csv` (size 345696556 bytes is over the file guard)
- ... and 26 more in the JSON report
