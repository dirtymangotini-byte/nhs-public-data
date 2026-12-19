"""Derive NOF measures from data already in the pipeline.

Derived values are written to ``nof/derived.parquet`` on the shared 18-column
schema with ``source = nhs-oversight-framework-derived``.  Published NOF values
stay in the normal tidy layer under ``source = nhs-oversight-framework``.

Only calculations that can be evidenced against the same trust and period are
built.  Everything else is recorded in the unverified, not built list with a
reason.  No value is filled in or invented.
"""

from __future__ import annotations

import calendar
import csv
import hashlib
import html as html_lib
import io
import json
import re
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path

from .http import FileCache, sha256_file, utc_now
from .normalize import SCHEMA_COLUMNS, clean, format_number, iter_ods_tables, parse_number
from .periods import parse_period

NOF_SOURCE = "nhs-oversight-framework"
DERIVED_SOURCE = "nhs-oversight-framework-derived"
AREA = "nhs-oversight-framework"
METHOD_MANUAL_URL = (
    "https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/"
)

CURRENT_RAW_IDS = (
    "OF0001", "OF0003", "OF0004", "OF0005", "OF0008", "OF0010", "OF0011",
    "OF0013", "OF0014", "OF0015", "OF0016", "OF0017", "OF0020", "OF0023",
    "OF0029", "OF0030", "OF0036", "OF0043", "OF0047", "OF0060", "OF0061",
    "OF0077", "OF0079", "OF0081", "OF0082", "OF0084", "OF0086", "OF0093",
    "OF0094", "OF0095", "OF0096", "OF0101", "OF0102", "OF0113", "OF0116",
    "OF0120",
)

RAW_REASONS = {
    "OF0003": (
        "Derived from original RTT full CSV ZIPs for 2026/27 (Jun-26, Sep-26) and "
        "historical 2025/26 (Jun-25, Sep-25, Dec-25, Mar-26 revised) in "
        "data/reference/nof_original_sources.json, SHA-256 verified. Rows with "
        "Commissioner Org Code == NONC are excluded from numerator and denominator. "
        "RHQ (Sheffield Teaching Hospitals) did not submit Dec-25 RTT data, so the "
        "published Q3 2025/26 trust row has no input row and is counted as a missing input."
    ),
    "OF0004": (
        "Input exists in nhs-england/ambulance-quality-indicators, but the "
        "AmbSYS table uses coded metric rows and the snapshot period is Nov "
        "2026; no verified mapping to the NOF 2026/27-to-September cumulative "
        "999 answer-time definition was evidenced, so it is not built."
    ),
    "OF0008": (
        "NOF needs the main provider diagnostics waiting list; the pipeline's "
        "diagnostics area holds only 139 CDC test-type rows, and the reporting "
        "period is Sep-26. Required input is missing."
    ),
    "OF0010": (
        "Derived from monthly combined/provisional cancer waiting-times originals "
        "for all four 2025/26 quarters and Q1/Q2 2026/27, recorded with URL and "
        "SHA-256 in data/reference/nof_original_sources.json. Published 2025/26 NOF "
        "values match the provisional monthly files, not the later final files."
    ),
    "OF0011": (
        "Derived from monthly combined/provisional cancer waiting-times originals "
        "for all four 2025/26 quarters and Q1/Q2 2026/27, recorded with URL and "
        "SHA-256 in data/reference/nof_original_sources.json. Five Q2 2026/27 "
        "trusts differ by up to 0.096 percentage points; see comparison.csv."
    ),
    "OF0013": (
        "Monthly A&E provider files for Jul-Sep 2026 are now in the snapshot, "
        "but they report raw type 1/2/3 counts while the NOF 4-hour measure uses "
        "apportioned ECDS/type-of-department definitions that are not fully "
        "specified in the public metadata; not rebuilt."
    ),
    "OF0014": (
        "Monthly A&E provider files for Jul-Sep 2026 are now in the snapshot, "
        "but the provider CSV does not publish the trust-level 12-hour DTA "
        "measure (it is in the ECDS/all-type tables) and the NOF apportionment "
        "definition is not evidenced; not rebuilt."
    ),
    "OF0015": (
        "Input exists in nhs-england/ambulance-quality-indicators, but the "
        "AmbSYS table uses coded metric rows and the snapshot period is Nov "
        "2026; no verified mapping to the NOF 2026/27-to-September hear-and-treat "
        "/ see-and-treat definition was evidenced."
    ),
    "OF0016": (
        "Urgent crisis response within 24 hours is not held in the current "
        "snapshot (mental health community teams activity is historical); only "
        "2 trusts publish this NOF metric. Required input is missing."
    ),
    "OF0017": (
        "Input exists in nhs-england/ambulance-quality-indicators, but the "
        "AmbSYS table uses coded metric rows and the snapshot period is Nov "
        "2026; no verified mapping to the NOF 2026/27-to-September category 2 "
        "mean response definition was evidenced."
    ),
    "OF0023": (
        "Derived from original RTT full CSV ZIPs for 2026/27 (Jun-26, Sep-26) and "
        "historical 2025/26 (Jun-25, Sep-25, Dec-25, Mar-26 revised) in "
        "data/reference/nof_original_sources.json, SHA-256 verified. Rows with "
        "Commissioner Org Code == NONC are excluded from numerator and denominator. "
        "RHQ (Sheffield Teaching Hospitals) did not submit Dec-25 RTT data, so the "
        "published Q3 2025/26 trust row has no input row and is counted as a missing input."
    ),
    "OF0029": (
        "MHSDS paired-outcome cohort data are not held in the current local "
        "snapshot (no NHS Digital tidy parts) and the pipeline tables do not "
        "expose the NOF paired-outcome eligible discharge definition."
    ),
    "OF0030": (
        "MHSDS paired-outcome cohort data are not held in the current local "
        "snapshot (no NHS Digital tidy parts) and the pipeline tables do not "
        "expose the NOF paired-outcome eligible discharge definition."
    ),
    "OF0036": (
        "nhs-england/cyped-waiting-times holds only 802 rows and does not "
        "provide the NOF 104-week wait cohort for Sep-26/Q2 2026/27. Required "
        "input/definition mapping is missing."
    ),
    "OF0043": (
        "MHSDS 14-day readmission cohort data are not held in the current local "
        "snapshot and the exact NOF readmission cohort is not exposed in the "
        "pipeline tables."
    ),
    "OF0047": "NHS Staff Survey benchmark workbook is held in nof-inputs; historical 2024 values differ slightly from published NOF values (benchmark v2 revision).",
    "OF0060": "Inpatient tobacco treatment service data are not collected by the pipeline.",
    "OF0061": "NHS Staff Survey benchmark workbook is held in nof-inputs; historical 2024 values differ slightly from published NOF values (benchmark v2 revision).",
    "OF0077": (
        "Monthly intermediate-care tables for Jul-Sep 2026 are now in the "
        "snapshot, but they publish national/regional aggregates with no "
        "trust-level organisation codes, so the trust-level NOF metric cannot "
        "be rebuilt from the held tables."
    ),
    "OF0079": "Finance plan/surplus data are not collected by the pipeline.",
    "OF0081": "Finance plan variance data are not collected by the pipeline.",
    "OF0082": (
        "NHS Sickness Absence monthly rate files held in nof-inputs cover January-July "
        "2026. The Q1 and Q2 2026/27 published quarters are complete (Jan-Feb-Mar and "
        "Apr-May-Jun 2026). The 2025/26 published quarters still lack all three monthly "
        "files: Jan-Feb-Mar 2025, Apr-May-Jun 2025, Jul-Aug-Sep 2025 and Oct-Nov-Dec 2025. "
        "No single-month value is substituted for a quarter."
    ),
    "OF0084": "NHS Staff Survey benchmark workbook is held in nof-inputs; historical 2024 values differ slightly from published NOF values (benchmark v2 revision).",
    "OF0086": (
        "Trust-level National Cost Collection Index (NCCI) ZIPs for 2024/25 and 2025/26 "
        "are held in nof-inputs. The MFF-adjusted NCCI by Mapping Pot workbook gives the "
        "provider overall NCCI Total, which matches all 612 built published rows exactly "
        "(2025/26 Q2-Q4 and 2026/27 Q1/Q2). G6V2S is absent from the 2024/25 NCCI "
        "workbook. No 2023/24 NCCI ZIP was found in the 2023/24 NCC publication (only "
        "organisation source files), so 2025/26 Q1 (reporting date 2023/24) is not built."
    ),
    "OF0093": (
        "MHSDS length-of-stay cohort data are not held in the current local "
        "snapshot and the NOF adult acute/PICU definition is not exposed in the "
        "pipeline tables."
    ),
    "OF0094": "Clinical trials trust-level HTML tables are fetched directly from the public UKCRD report; parsed rows are the input.",
    "OF0095": (
        "MHSDS length-of-stay cohort data are not held in the current local "
        "snapshot and the NOF older adult definition is not exposed in the "
        "pipeline tables."
    ),
    "OF0096": (
        "Data Quality Maturity Index monthly CSVs DQMI-103 (April 2026) and DQMI-106 "
        "(July 2026) are held in nof-inputs with URLs and SHA-256. Provider DQMI is "
        "derived as the mean of standard data item scores multiplied by the provider "
        "coverage factor. All 193 Q1 and 186 Q2 published trust rows are compared."
    ),
    "OF0101": (
        "Input exists in nhs-england/flu-vaccinations, but it is the 10 December "
        "2026 cumulative snapshot while NOF reports 'To 08/11/26'; values "
        "differ (e.g. R0A local 46.88 vs published 39.3). Period mismatch."
    ),
    "OF0102": "National Education and Training Survey data are not collected by the pipeline.",
    "OF0113": (
        "MHSDS 72-hour follow-up cohort data are not held in the current local "
        "snapshot and the NOF definition is not exposed in the pipeline tables."
    ),
    "OF0116": (
        "No current maternity delayed-induction dataset with the NOF Q2 2026/27 "
        "denominator is held in the snapshot (maternity-and-breastfeeding is "
        "historical). Required input/definition mapping is missing."
    ),
    "OF0120": "NHS Staff Survey benchmark workbook is held in nof-inputs; staff standards score uses the six-standard question list and BME responses for tackling racism. The detailed scoring/BME Q16a method is not fully public, so derived values are best-evidence and differences are kept as findings.",
    "OF0048": (
        "Published for earlier quarters (e.g. Jul 24-Jun 25), but the current "
        "UKHSA HCAI monthly tables cover Oct 2025-Oct 2026 and the Q2 2026/27 "
        "raw trust CSV does not include OF0048. No same-period input window."
    ),
    "OF0088": (
        "Published for earlier quarters (e.g. Jul 24-Jun 25), but the current "
        "UKHSA HCAI monthly tables cover Oct 2025-Oct 2026 and the Q2 2026/27 "
        "raw trust CSV does not include OF0088. No same-period input window."
    ),
    "OF0057": (
        "Input exists in nhs-england/2-hour-urgent-community-response (monthly "
        "provider ratios Apr-Oct 2026), but OF0057 is not published in the "
        "2026/27 Q1/Q2 trust CSVs and the last published NOF row is Q1 2025/26; "
        "no same-period published comparison is available."
    ),
}

DERIVED_DEFINITIONS = {
    "OF0001": {
        "formula": (
            "sum(Table 4a..Table 4e counts for all community services) / "
            "Table 4 total waiting list count * 100"
        ),
        "numerator": (
            "Patients waiting less than 18 weeks (bands 0-1, >1-2, >2-4, "
            ">4-12 and >12-18 weeks), summed across services in Table 4a-4e"
        ),
        "denominator": "Total community waiting list count in Table 4, summed across services",
        "unit": "percent",
        "source_dataset": "nhs-england/community-health-services-waiting-lists",
        "source_dataset_name": "Community health services waiting lists",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "NOF Q1 2026/27 reporting date Jun-26 -> community waiting-list "
            "workbook June 2026; NOF Q2 2026/27 reporting date Sep-26 -> "
            "community waiting-list workbook September 2026"
        ),
    },
    "OF0005": {
        "formula": (
            "sum(Table 4g..Table 4h counts for all community services) / "
            "Table 4 total waiting list count * 100"
        ),
        "numerator": (
            "Patients waiting over 52 weeks (bands 52-104 and >104 weeks), "
            "summed across services in Table 4g-4h"
        ),
        "denominator": "Total community waiting list count in Table 4, summed across services",
        "unit": "percent",
        "source_dataset": "nhs-england/community-health-services-waiting-lists",
        "source_dataset_name": "Community health services waiting lists",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "NOF Q1 2026/27 reporting date Jun-26 -> community waiting-list "
            "workbook June 2026; NOF Q2 2026/27 reporting date Sep-26 -> "
            "community waiting-list workbook September 2026"
        ),
    },
    "OF0003": {
        "formula": (
            "sum of incomplete RTT pathways waiting over 52 weeks / total "
            "incomplete RTT pathways * 100"
        ),
        "numerator": "Incomplete pathways in weekly bands starting at 52 weeks or more",
        "denominator": "Total All incomplete pathways for the trust",
        "unit": "percent",
        "source_dataset": "nhs-england/rtt-waiting-times",
        "source_dataset_name": "Referral to treatment waiting times",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "NOF Q1 2026/27 reporting date Jun-26 -> original RTT full CSV ZIP "
            "for 2026-06; NOF Q2 2026/27 reporting date Sep-26 -> original RTT "
            "full CSV ZIP for 2026-09, each verified against raw/index.json SHA-256"
        ),
    },
    "OF0023": {
        "formula": (
            "sum of incomplete RTT pathways waiting 18 weeks or less / total "
            "incomplete RTT pathways * 100"
        ),
        "numerator": "Incomplete pathways in weekly bands below 18 weeks",
        "denominator": "Total All incomplete pathways for the trust",
        "unit": "percent",
        "source_dataset": "nhs-england/rtt-waiting-times",
        "source_dataset_name": "Referral to treatment waiting times",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "NOF Q1 2026/27 reporting date Jun-26 -> original RTT full CSV ZIP "
            "for 2026-06; NOF Q2 2026/27 reporting date Sep-26 -> original RTT "
            "full CSV ZIP for 2026-09, each verified against raw/index.json SHA-256"
        ),
    },
    "OF0010": {
        "formula": (
            "sum of cancer waiting-times 'Within' counts for Standard_or_Item=FDS "
            "over the three months of the NOF quarter / sum of 'Total' counts for "
            "the same months and filter * 100"
        ),
        "numerator": "Sum of monthly FDS 'Within' counts for ALL CANCERS, ALL ROUTES, Basis=Provider",
        "denominator": "Sum of monthly FDS 'Total' counts for the same cohort",
        "unit": "percent",
        "source_dataset": "nhs-england/cancer-waiting-times",
        "source_dataset_name": "Cancer waiting times monthly combined",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "NOF Q1 2026/27 -> monthly combined datasets Apr, May and Jun 2026; "
            "NOF Q2 2026/27 -> Jul, Aug and Sep 2026"
        ),
    },
    "OF0011": {
        "formula": (
            "sum of cancer waiting-times 'Within' counts for Standard_or_Item=62D "
            "over the three months of the NOF quarter / sum of 'Total' counts for "
            "the same months and filter * 100"
        ),
        "numerator": "Sum of monthly 62-day 'Within' counts for ALL CANCERS, ALL ROUTES, Basis=Provider",
        "denominator": "Sum of monthly 62-day 'Total' counts for the same cohort",
        "unit": "percent",
        "source_dataset": "nhs-england/cancer-waiting-times",
        "source_dataset_name": "Cancer waiting times monthly combined",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "NOF Q1 2026/27 -> monthly combined datasets Apr, May and Jun 2026; "
            "NOF Q2 2026/27 -> Jul, Aug and Sep 2026"
        ),
    },
    "OF0020": {
        "formula": (
            "sum over 12 months of UKHSA MRSA bacteraemia counts with healthcare "
            "association: 'Hospital-onset, healthcare-associated' + "
            "'Community-onset, healthcare-associated'"
        ),
        "numerator": (
            "MRSA bacteraemia cases with healthcare association by trust and "
            "month, summed across the 12 months ending with the NOF reporting month"
        ),
        "denominator": "Not applicable (count)",
        "unit": "count",
        "source_dataset": "ukhsa/healthcare-associated-infections",
        "source_dataset_name": "UKHSA HCAI monthly tables (ukhsa-hcai-monthly)",
        "tolerance": 0.000001,
        "tolerance_note": "Counts are compared exactly (tolerance 1e-6).",
        "period_mapping": (
            "NOF reporting date '12 months to September 2026' -> UKHSA monthly "
            "Year/Month rows October 2025 through September 2026"
        ),
    },
    "OF0047": {
        "formula": (
            "NHS Staff Survey benchmark advocacy sub-score E_3 for the reporting year "
            "(E_3_2025 for 2025 data; E_3_2024 for 2024 data)"
        ),
        "numerator": "Survey response mean score on 0-10 scale (NHS Staff Survey benchmark E_3)",
        "denominator": "Not applicable (published survey score)",
        "unit": "score",
        "source_dataset": "nof-inputs/nhs-staff-survey-benchmark-2021-2025",
        "source_dataset_name": "NHS Staff Survey benchmark report Excel data 2021-2025",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 score points. 2024 benchmark v2 values differ from some published 2024 NOF values; differences are reported, not tuned.",
        "period_mapping": (
            "Published reporting date 2025 or Dec-25 -> benchmark E_3_2025; "
            "reporting date 2024 -> benchmark E_3_2024"
        ),
    },
    "OF0061": {
        "formula": (
            "NHS Staff Survey benchmark raising-concerns sub-score PP3_2 for the reporting "
            "year (PP3_2_2025 for 2025 data; PP3_2_2024 for 2024 data)"
        ),
        "numerator": "Survey response mean score on 0-10 scale (NHS Staff Survey benchmark PP3_2)",
        "denominator": "Not applicable (published survey score)",
        "unit": "score",
        "source_dataset": "nof-inputs/nhs-staff-survey-benchmark-2021-2025",
        "source_dataset_name": "NHS Staff Survey benchmark report Excel data 2021-2025",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 score points. 2024 benchmark v2 values differ from some published 2024 NOF values; differences are reported, not tuned.",
        "period_mapping": (
            "Published reporting date 2025 or Dec-25 -> benchmark PP3_2_2025; "
            "reporting date 2024 -> benchmark PP3_2_2024"
        ),
    },
    "OF0084": {
        "formula": (
            "NHS Staff Survey benchmark staff engagement theme score theme_engagement for "
            "the reporting year (theme_engagement_2025 or theme_engagement_2024)"
        ),
        "numerator": "Survey response mean score on 0-10 scale (NHS Staff Survey benchmark theme_engagement)",
        "denominator": "Not applicable (published survey score)",
        "unit": "score",
        "source_dataset": "nof-inputs/nhs-staff-survey-benchmark-2021-2025",
        "source_dataset_name": "NHS Staff Survey benchmark report Excel data 2021-2025",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 score points. 2024 benchmark v2 values differ from some published 2024 NOF values; differences are reported, not tuned.",
        "period_mapping": (
            "Published reporting date 2025 or Dec-25 -> benchmark theme_engagement_2025; "
            "reporting date 2024 -> benchmark theme_engagement_2024"
        ),
    },
    "OF0120": {
        "formula": (
            "Mean of six equal NHS staff standards standard sub-scores (0-10): "
            "line management (q9d,q9f,q9i,q7a,q7h,q23a,q23c,q23d,q24d,q24e), health and "
            "wellbeing (q11a,q11c,q12b), violence (q13a,q13b,q13c,q13d), sexual safety "
            "(q17b), tackling racism (BME responses: q15, q14a, q14b/c combined, q16a, "
            "q16b) and flexible working (q4d,q6b,q6d). Each question is scored as "
            "favourable proportion * 10 (negative questions inverted)."
        ),
        "numerator": "Average of six equal standard sub-scores; each sub-score is the mean of its listed question favourable-proportion scores (0-10)",
        "denominator": "6 standards (equal weighting); questions equal weighted within each standard; q14b/c treated as one combined question",
        "unit": "score",
        "source_dataset": "nof-inputs/nhs-staff-survey-benchmark-2021-2025",
        "source_dataset_name": "NHS Staff Survey benchmark report Excel data 2021-2025",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 score points. The detailed staff-standards scoring method and BME Q16a value are not fully public; Q16a uses the all-staff benchmark value as a documented proxy and differences are kept as findings.",
        "period_mapping": (
            "Published OF0120 reporting date 2025 -> NSS 2025 benchmark question and "
            "BME summary columns"
        ),
    },
    "OF0082": {
        "formula": (
            "Sum of monthly FTE_DAYS_LOST over the three months of the NOF quarter / "
            "sum of monthly FTE_DAYS_AVAILABLE over the same months * 100"
        ),
        "numerator": "FTE days sick (including non-working days) summed over the quarter",
        "denominator": "FTE days available summed over the quarter",
        "unit": "percent",
        "source_dataset": "nof-inputs/nhs-sickness-absence-rates",
        "source_dataset_name": "NHS Sickness Absence Rates monthly CSV files",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "Published reporting date Mar-26 -> Jan-Feb-Mar 2026; Q1 26/27 -> Apr-May-Jun 2026; "
            "Q4 2024-25 -> Jan-Feb-Mar 2025; Q1 2025/26 -> Apr-May-Jun 2025; "
            "Q2 2025/26 -> Jul-Aug-Sep 2025; Q3 2025/26 -> Oct-Nov-Dec 2025"
        ),
    },
    "OF0086": {
        "formula": (
            "Provider overall National Cost Collection Index (NCCI): MFF-adjusted "
            "Actual Cost / MFF-adjusted Expected Cost * 100 across the provider's cost "
            "lines. For 2024/25 and 2025/26 this is the provider NCCI Total from the "
            "MFF-adjusted NCCI by Mapping Pot workbook; for 2023/24 it is summed from "
            "the published MFF-adjusted organisation-level source data (no 2023/24 "
            "NCCI workbook was published)."
        ),
        "numerator": "MFF-adjusted actual cost for the provider (workbook Total or source data sum)",
        "denominator": "MFF-adjusted expected cost for the provider (workbook Total or source data sum)",
        "unit": "percent",
        "source_dataset": "nof-inputs/national-cost-collection-ncci",
        "source_dataset_name": "National Cost Collection trust-level NCCI and organisation-level source files",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF values are rounded to 2 decimal places; match tolerance is 0.01 percentage points.",
        "period_mapping": (
            "Reporting date 2023/24 -> 2023/24 organisation-level source data part 2 "
            "(MFF-adjusted; the 2023/24 NCCI was published as Power BI only); "
            "2024/25 and 2025 -> 2024/25 NCCI ZIP; 2025/26 -> 2025/26 NCCI ZIP. "
            "G6V2S (North London NHS Foundation Trust) maps to official predecessor "
            "RRP in 2023/24 and TAF in 2024/25; it is present directly in 2025/26."
        ),
    },
    "OF0096": {
        "formula": (
            "Provider DQMI = mean of standard data item scores * coverage factor. "
            "Mean data item score = weighted mean of dataset scores using the number "
            "of Standard Item=1 rows in each dataset; coverage factor = row-weighted "
            "mean of Coverage per dataset across all provider rows in the DQMI extract"
        ),
        "numerator": "Mean of standard data item scores across expected datasets (coverage 0 datasets contribute dataset score 0)",
        "denominator": "Provider coverage factor (row-weighted mean of Coverage per dataset)",
        "unit": "index",
        "source_dataset": "nof-inputs/data-quality-maturity-index",
        "source_dataset_name": "Data Quality Maturity Index monthly CSV files (DQMI-103, DQMI-106)",
        "tolerance": 0.1,
        "tolerance_note": (
            "Published NOF values are rounded to 1 decimal place; tolerance 0.1 index "
            "points covers dataset score 1dp rounding. The Q1 RMY row (published 96.5 "
            "vs derived 59.6) is kept as a real coverage/source finding, not tuned."
        ),
        "period_mapping": (
            "Published reporting date Apr-26 -> DQMI-103 (April 2026); Jul-26 -> "
            "DQMI-106 (July 2026)"
        ),
    },
    "OF0094": {
        "formula": (
            "Parsed trust-level public HTML row: inferred count within 90 days / "
            "reported studies count * 100, where inferred count = round_half_up(" 
            "displayed whole percent / 100 * reported studies count); rows with 0 "
            "studies and displayed '-' are taken as 0% (NOF convention for an empty cohort)"
        ),
        "numerator": "Inferred count of studies within 90 days of approval/selection from parsed HTML row",
        "denominator": "Reported studies count ('Studies that recruited the first participant' / 'Number of studies')",
        "unit": "percent",
        "source_dataset": "ukcrd/clinical-trials-setup-html",
        "source_dataset_name": "UKCRD trust-level study set-up report HTML tables",
        "tolerance": 0.5,
        "tolerance_note": "The public HTML table publishes whole-percent values only; tolerance 0.5 percentage points covers display rounding. Differences above 0.5 are kept as real source/definition differences.",
        "period_mapping": (
            "Published OF0094 Q1/Q2 2026/27 compared with the parsed public UKCRD "
            "trust-level HTML tables fetched on the derivation run (report date 03 Dec 2026)"
        ),
    },
}

# The 86 metrics in the NOF annex B registry, copied from nhs-provider-atlas
# (atlas/stats/nof.py) as a read-only reference.  key, label, domain,
# applies_to, axis.
ATLAS_NOF_METRICS: tuple[tuple[str, str, str, str, str], ...] = (
    ("under75_cancer_mortality", "Under-75 cancer mortality rate", "population", "ICB", "contextual"),
    ("under75_cvd_mortality", "Under-75 cardiovascular disease mortality rate", "population", "ICB", "contextual"),
    ("cervical_screening", "Cervical screening rate", "population", "ICB", "scoring"),
    ("bowel_screening", "Bowel screening rate", "population", "ICB", "scoring"),
    ("breast_screening", "Breast screening rate", "population", "ICB", "scoring"),
    ("mmrv_uptake", "MMRV uptake rate", "population", "ICB", "scoring"),
    ("obesity_prevention", "People supported by obesity prevention programmes", "population", "ICB", "scoring"),
    ("inpatient_smoking_quit", "Inpatients making a supported quit attempt", "population", "Trusts", "scoring"),
    ("pregnant_smoking_quit", "Pregnant women who quit smoking", "population", "ICB", "scoring"),
    ("cancer_deprivation_gap", "Deprivation gap in early cancer diagnosis", "population", "ICB", "scoring"),
    ("preterm_birth_gap", "Deprivation and ethnicity gap in pre-term births", "population", "ICB", "scoring"),
    ("lipid_management_gap", "Deprivation gap in lipid management", "population", "ICB", "scoring"),
    ("hypertension_management_gap", "Deprivation gap in hypertension management", "population", "ICB", "scoring"),
    ("waiting_list_change", "Change in overall waiting list size", "access", "ICB", "scoring"),
    ("community_contacts_growth", "Growth in community care contacts", "access", "ICB", "scoring"),
    ("cancer_stage_12", "Cancers diagnosed at stage 1 or 2", "access", "ICB", "scoring"),
    ("mh_admission_no_community", "Acute adult mental health admissions with no community contact", "access", "ICB", "scoring"),
    ("occupied_bed_days_100k", "Occupied bed days per 100,000 people", "access", "ICB", "scoring"),
    ("same_day_urgent", "Clinically urgent appointments on the same day", "access", "ICB", "scoring"),
    ("dental_uda", "Units of dental activity delivered", "access", "ICB", "contextual"),
    ("ld_autism_longest_stay", "People with a learning disability and autistic people in mental health hospital", "access", "ICB", "contextual"),
    ("rtt_18_weeks", "Patients waiting up to 18 weeks for care", "access", "Trusts", "scoring"),
    ("rtt_18_target", "Cases waiting up to 18 weeks versus target", "access", "Trusts", "contextual"),
    ("rtt_52_weeks", "Patients waiting over 52 weeks for care", "access", "Trusts", "scoring"),
    ("community_18_weeks", "Patients waiting less than 18 weeks for community care", "access", "Trusts", "scoring"),
    ("diagnostics_6_weeks", "Diagnostic referrals waiting over 6 weeks", "access", "Trusts", "scoring"),
    ("cancer_28_days", "Cases meeting the 28-day faster diagnosis standard", "access", "Trusts", "scoring"),
    ("cancer_62_days", "Cases treated within 62 days of referral", "access", "Trusts", "scoring"),
    ("ae_4_hours", "Patients admitted, discharged or transferred within 4 hours", "access", "Trusts", "scoring"),
    ("ae_12_hours", "Patients spending over 12 hours in the department", "access", "Trusts", "scoring"),
    ("ambulance_cat2", "Mean response time to category 2 calls", "access", "Trusts", "scoring"),
    ("ambulance_999", "Mean 999 call response time", "access", "Trusts", "scoring"),
    ("cyp_mh_104_weeks", "Children and young people's mental health waits over 104 weeks", "access", "Trusts", "scoring"),
    ("mh_paired_outcome", "People discharged from community mental health services with a paired outcome score", "access", "Trusts", "scoring"),
    ("cqc_inpatient_survey", "CQC inpatient survey satisfaction rate", "experience", "Trusts", "scoring"),
    ("cqc_community_mh_survey", "CQC community mental health survey satisfaction rate", "experience", "Trusts", "scoring"),
    ("gp_access_easy", "Patients rating GP access as easy", "experience", "ICB", "scoring"),
    ("preferred_gp", "Patients able to see their preferred GP professional", "experience", "ICB", "scoring"),
    ("staff_advocacy", "NHS staff survey advocacy rate", "experience", "All trusts", "scoring"),
    ("complaints_6_months", "Complaints open beyond 6 months", "experience", "ICB", "scoring"),
    ("ld_autism_admission_rate", "12-month adult admission rate for people with a learning disability and autistic people", "experience", "ICB", "contextual"),
    ("corridor_care", "Patients cared for in corridors", "experience", "Trusts", "contextual"),
    ("ooa_placement", "Adult inappropriate out-of-area placement bed days", "experience", "ICB", "scoring"),
    ("mh_los_adult", "Mean length of stay for adult acute mental health patients", "experience", "Trusts", "scoring"),
    ("mh_los_older", "Mean length of stay for older adult acute mental health patients", "experience", "Trusts", "scoring"),
    ("intermediate_care_no_criteria", "Intermediate care beds occupied by patients without criteria to reside", "experience", "Trusts", "scoring"),
    ("discharge_ready_days", "Days between discharge ready and actual discharge", "experience", "ICB", "scoring"),
    ("shmi", "Summary Hospital-level Mortality Indicator", "effectiveness", "Trusts", "scoring"),
    ("delayed_induction", "Delayed planned induction per 1,000 deliveries", "effectiveness", "Trusts", "scoring"),
    ("talking_therapies", "NHS Talking Therapies reliable recovery", "effectiveness", "ICBs and Trusts", "scoring"),
    ("hear_and_treat", "Incidents managed via hear and treat or see and treat", "effectiveness", "Trusts", "scoring"),
    ("emergency_admissions_eol", "People with 3 or more emergency admissions in the last 90 days of life", "effectiveness", "ICB", "scoring"),
    ("discharge_followup_72h", "Adult discharges followed up within 72 hours", "effectiveness", "Trusts", "scoring"),
    ("older_bed_days_100k", "Over-65 bed days per 100,000 people", "effectiveness", "ICB", "scoring"),
    ("readmission_30_days", "30-day readmission rate band", "effectiveness", "Trusts", "scoring"),
    ("mh_readmission_14_days", "Mental health 14-day readmission rate", "effectiveness", "Trusts", "scoring"),
    ("diabetes_8_processes", "Patients receiving all 8 diabetes care processes", "effectiveness", "ICB", "scoring"),
    ("cvd_cholesterol", "Cardiovascular disease patients with cholesterol managed", "effectiveness", "ICB", "scoring"),
    ("hypertension_bp", "Hypertension patients with blood pressure managed", "effectiveness", "ICB", "scoring"),
    ("smi_physical_check", "Severe mental illness patients with a full physical health check", "effectiveness", "ICB", "scoring"),
    ("ld_health_check", "Learning disability patients with a full health check and action plan", "effectiveness", "ICB", "scoring"),
    ("clinical_audit_outliers", "Breadth and depth of clinical audit outliers", "safety", "Trusts", "scoring"),
    ("urgent_crisis_24h", "Urgent crisis response within 24 hours", "safety", "Trusts", "scoring"),
    ("child_antibiotics", "Children aged 9 and under prescribed antibiotics", "safety", "ICB", "scoring"),
    ("restrictive_interventions", "Restrictive interventions per 100,000 bed days", "safety", "Trusts", "contextual"),
    ("mrsa", "Cases of MRSA in the last 12 months", "safety", "Trusts", "scoring"),
    ("ecoli", "Rate of E. coli", "safety", "Trusts", "scoring"),
    ("cdiff", "Rate of C. difficile", "safety", "Trusts", "scoring"),
    ("neonatal_deaths", "Neonatal deaths and stillbirths per 1,000 births", "safety", "ICB", "scoring"),
    ("inpatient_falls", "Inpatient falls that cause harm", "safety", "Trusts", "contextual"),
    ("pressure_ulcers", "Patients with a new grade 3 or 4 pressure ulcer", "safety", "Trusts", "contextual"),
    ("incidents_harm", "Safety incidents resulting in harm", "safety", "All trusts", "contextual"),
    ("staff_raise_concerns", "NHS staff survey raising concerns sub-score", "safety", "All trusts", "scoring"),
    ("planned_surplus_deficit", "Planned surplus or deficit", "finance", "All organisations", "scoring"),
    ("variance_to_plan", "Variance to plan year-to-date", "finance", "All organisations", "scoring"),
    ("relative_cost", "Relative cost difference (National Cost Collection Index)", "finance", "All trusts", "scoring"),
    ("productivity_growth", "Implied productivity growth", "finance", "All organisations", "contextual"),
    ("clinical_trials_90d", "Clinical trials set up within 90 days", "finance", "All organisations", "scoring"),
    ("dqmi", "Data Quality Maturity Index", "finance", "All trusts", "scoring"),
    ("sickness_absence", "Sickness absence rate", "people", "All organisations", "scoring"),
    ("staff_engagement", "NHS staff survey engagement theme score", "people", "All trusts", "scoring"),
    ("nets", "National education and training survey satisfaction rate", "people", "All trusts", "scoring"),
    ("staff_standards", "NHS staff standards score", "people", "All trusts", "scoring"),
    ("flu_vaccination", "Healthcare worker flu vaccination rate", "people", "All trusts", "scoring"),
    ("gp_headcount", "GP headcount per capita", "people", "ICB", "scoring"),
    ("temp_staffing_cost", "Temporary staffing cost relative band", "people", "All trusts", "scoring"),
)

ATLAS_METRIC_MAP = {
    "inpatient_smoking_quit": ["OF0060"],
    "rtt_18_weeks": ["OF0023"],
    "rtt_18_target": ["OF0023"],
    "rtt_52_weeks": ["OF0003"],
    "community_18_weeks": ["OF0001"],
    "diagnostics_6_weeks": ["OF0008"],
    "cancer_28_days": ["OF0010"],
    "cancer_62_days": ["OF0011"],
    "ae_4_hours": ["OF0013"],
    "ae_12_hours": ["OF0014"],
    "ambulance_cat2": ["OF0017"],
    "ambulance_999": ["OF0004"],
    "cyp_mh_104_weeks": ["OF0036"],
    "mh_paired_outcome": ["OF0029", "OF0030"],
    "cqc_inpatient_survey": ["OF1069"],
    "cqc_community_mh_survey": ["OF1035"],
    "staff_advocacy": ["OF0047"],
    "mh_los_adult": ["OF0093"],
    "mh_los_older": ["OF0095"],
    "intermediate_care_no_criteria": ["OF0077"],
    "shmi": ["OF1046"],
    "delayed_induction": ["OF0116"],
    "hear_and_treat": ["OF0015"],
    "discharge_followup_72h": ["OF0113"],
    "mh_readmission_14_days": ["OF0043"],
    "clinical_audit_outliers": ["OF2097"],
    "urgent_crisis_24h": ["OF0016"],
    "mrsa": ["OF0020"],
    "ecoli": ["OF0048"],
    "cdiff": ["OF0088"],
    "staff_raise_concerns": ["OF0061"],
    "planned_surplus_deficit": ["OF0079"],
    "variance_to_plan": ["OF0081"],
    "relative_cost": ["OF0086"],
    "productivity_growth": ["OF0085"],
    "clinical_trials_90d": ["OF0094"],
    "dqmi": ["OF0096"],
    "sickness_absence": ["OF0082"],
    "staff_engagement": ["OF0084"],
    "nets": ["OF0102"],
    "staff_standards": ["OF0120"],
    "flu_vaccination": ["OF0101"],
    "temp_staffing_cost": ["OF2108"],
}

ATLAS_NO_METRIC_REASONS = {
    "corridor_care": "No published trust-level NOF Metric_ID in the downloaded quarters, and the pipeline's corridor-care area does not reproduce the NOF definition/period.",
    "talking_therapies": "No published trust-level NOF Metric_ID in the downloaded quarters; NHS Talking Therapies data are not in the current local snapshot and the NOF ICB/trust allocation is not held.",
    "readmission_30_days": "No published trust-level NOF Metric_ID in the downloaded quarters; the input dataset/definition is not held by the pipeline.",
    "restrictive_interventions": "No published trust-level NOF Metric_ID in the downloaded quarters; the input dataset/definition is not held by the pipeline.",
    "inpatient_falls": "No published trust-level NOF Metric_ID in the downloaded quarters; the input dataset/definition is not held by the pipeline.",
    "pressure_ulcers": "No published trust-level NOF Metric_ID in the downloaded quarters; the input dataset/definition is not held by the pipeline.",
    "incidents_harm": "No published trust-level NOF Metric_ID in the downloaded quarters; patient-safety incident data are local context and not the NOF definition.",
}

ICB_REASON = (
    "ICB allocating/contextual measure: the NOF trust CSV files do not publish "
    "ICB values, and the pipeline does not hold the NOF ICB cohort/attribution "
    "needed to build this measure."
)


def _tidy_files(tidy_dir: Path, source: str, area: str) -> list[str]:
    paths = []
    source_dir = tidy_dir / f"source={source}"
    if not source_dir.exists():
        return paths
    for area_dir in sorted(source_dir.glob("area=*")):
        if area_dir.name != f"area={area}":
            continue
        paths.extend(str(path) for path in sorted(area_dir.glob("part-*.parquet")))
    return paths


def _load_published_nof(tidy_dir: Path, metric_ids: list[str]) -> list[dict[str, object]]:
    import pyarrow.dataset as ds

    files = _tidy_files(tidy_dir, NOF_SOURCE, AREA)
    if not files:
        return []
    dataset = ds.dataset(files, format="parquet")
    table = dataset.to_table(
        columns=[
            "period", "period_start", "period_end", "period_type", "org_code",
            "org_name", "metric", "dimensions", "value", "unit", "source_url",
            "source_file_sha256", "fetched_at",
        ],
        filter=ds.field("metric").isin(metric_ids),
    )
    rows: list[dict[str, object]] = []
    for row in table.to_pylist():
        if row.get("value") is None:
            continue
        try:
            row["dims"] = json.loads(row.get("dimensions") or "{}")
        except (TypeError, ValueError):
            row["dims"] = {}
        rows.append(row)
    return rows


def _load_definitions(out_dir: Path, tidy_dir: Path) -> dict[str, dict[str, object]]:
    ref_path = out_dir / "reference" / "nof_metrics.json"
    definitions: dict[str, dict[str, object]] = {}
    if ref_path.exists():
        try:
            payload = json.loads(ref_path.read_text(encoding="utf-8"))
            for item in payload.get("metrics") or []:
                mid = str(item.get("Metric_ID") or "")
                if mid:
                    definitions[mid] = {
                        "Metric_ID": mid,
                        "Domain": item.get("Domain", ""),
                        "Sub-domain": item.get("Sub-domain", ""),
                        "Description": item.get("Description", ""),
                        "Units": item.get("Units", ""),
                        "Reporting_dates": item.get("Reporting_dates") or [],
                        "Trust_types": item.get("Trust_types") or [],
                        "Quarters": item.get("Quarters") or [],
                        "Source_urls": item.get("Source_urls") or [],
                    }
        except (OSError, ValueError):
            definitions = {}
    if definitions:
        return definitions
    # Fallback: read one definition per Metric_ID from the NOF tidy rows.
    import pyarrow.dataset as ds

    files = _tidy_files(tidy_dir, NOF_SOURCE, AREA)
    if not files:
        return definitions
    table = ds.dataset(files, format="parquet").to_table(columns=["metric", "dimensions"])
    for row in table.to_pylist():
        try:
            dims = json.loads(row.get("dimensions") or "{}")
        except (TypeError, ValueError):
            continue
        mid = str(dims.get("Metric_ID") or row.get("metric") or "")
        if not mid.startswith("OF") or mid in definitions:
            continue
        definitions[mid] = {
            "Metric_ID": mid,
            "Domain": dims.get("Domain", ""),
            "Sub-domain": dims.get("Sub-domain", ""),
            "Description": dims.get("Metric_description", ""),
            "Units": dims.get("Units", ""),
            "Reporting_dates": [dims.get("Reporting_date", "")] if dims.get("Reporting_date") else [],
            "Trust_types": [dims.get("Trust_type", "")] if dims.get("Trust_type") else [],
            "Quarters": [],
            "Source_urls": [],
        }
    return definitions


def _month_from_text(text: str) -> str | None:
    lower = text.lower()
    match = re.search(
        r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b",
        lower,
    )
    if not match:
        return None
    month = list(calendar.month_name).index(match.group(1).capitalize())
    year_match = re.search(r"\b(20\d{2})\b", text)
    if not year_match:
        return None
    start_year = int(year_match.group(1))
    calendar_year = start_year if month >= 4 else start_year + 1
    return f"{calendar_year:04d}-{month:02d}"


def _month_range(end_month: str, count: int = 12) -> list[str]:
    parsed = parse_period(end_month)
    if parsed is None or parsed.kind != "month" or parsed.start is None:
        return []
    year, month = parsed.start.year, parsed.start.month
    months: list[str] = []
    for _ in range(count):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))


def _reporting_month(reporting_date: str) -> str | None:
    parsed = parse_period(reporting_date)
    if parsed is not None and parsed.kind == "month":
        return parsed.label
    return None


def _nof_derived_row(
    *,
    metric_id: str,
    definition: dict[str, object],
    quarter: dict[str, object] | None,
    org_code: str,
    org_name: str,
    value: float,
    dimensions: dict[str, object],
    source_url: str,
    sha256: str,
    fetched_at: str,
) -> dict[str, object]:
    period = parse_period(str(quarter.get("period") if quarter else ""))
    dims = {
        "derived": True,
        "metric_id": metric_id,
        "metric_description": definition.get("Description", ""),
        "formula": definition.get("formula", ""),
        "numerator": definition.get("numerator", ""),
        "denominator": definition.get("denominator", ""),
        "period_mapping": definition.get("period_mapping", ""),
        "source_dataset": definition.get("source_dataset", ""),
        "source_dataset_name": definition.get("source_dataset_name", ""),
        "tolerance": definition.get("tolerance"),
        "tolerance_note": definition.get("tolerance_note", ""),
        "derived_definition": (
            "Derived from pipeline input rows only; kept separate from the "
            "published NOF value in source nhs-oversight-framework."
        ),
    }
    dims.update(dimensions)
    return {
        "source": DERIVED_SOURCE,
        "area": AREA,
        "dataset": "nof-derived",
        "period": period.label if period else str(quarter.get("period") if quarter else ""),
        "period_start": period.start.isoformat() if period and period.start else "",
        "period_end": period.end.isoformat() if period and period.end else "",
        "period_type": period.kind if period else "",
        "org_code": org_code,
        "org_name": org_name,
        "geography_level": "trust",
        "metric": metric_id,
        "dimensions": json.dumps(dims, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        "value": format_number(value),
        "value_text": "",
        "unit": definition.get("unit", ""),
        "source_url": source_url,
        "source_file_sha256": sha256,
        "fetched_at": fetched_at,
    }


def _comparison_row(
    *,
    metric_id: str,
    description: str,
    quarter_label: str,
    reporting_date: str,
    org_code: str,
    org_name: str,
    published_value: float,
    derived_value: float,
    tolerance: float,
    source_dataset: str,
    round_dp: int = 2,
) -> dict[str, object]:
    diff = abs(derived_value - published_value)
    quant = Decimal(1).scaleb(-round_dp)
    exact = (
        Decimal(str(derived_value)).quantize(quant, rounding=ROUND_HALF_UP)
        == Decimal(str(published_value)).quantize(quant, rounding=ROUND_HALF_UP)
    )
    matched = bool(exact) or diff <= tolerance
    return {
        "metric_id": metric_id,
        "metric_description": description,
        "quarter": quarter_label,
        "reporting_date": reporting_date,
        "trust_code": org_code,
        "trust_name": org_name,
        "published_value": format_number(published_value),
        "derived_value": format_number(round(derived_value, 6)),
        "abs_diff": f"{diff:.6f}",
        "tolerance": format_number(tolerance),
        "matched": matched,
        "exact_match": exact,
        "status": "exact" if exact else ("within_tolerance" if matched else "mismatch"),
        "source_dataset": source_dataset,
    }


def _derive_community(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    """Derive OF0001 and OF0005 from community health services waiting lists."""
    import pyarrow.dataset as ds

    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    files = _tidy_files(tidy_dir, "nhs-england", "community-health-services-waiting-lists")
    if not files:
        gaps.append(
            {
                "metric_ids": ["OF0001", "OF0005"],
                "reason": "nhs-england/community-health-services-waiting-lists is not present in this snapshot",
            }
        )
        return derived_rows, comparisons, metric_periods, gaps
    table = ds.dataset(files, format="parquet").to_table(
        columns=[
            "dataset", "org_code", "org_name", "metric", "dimensions", "value",
            "source_url", "source_file_sha256", "fetched_at",
        ]
    )
    by_month: dict[str, dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(float))
    )
    org_names: dict[str, str] = {}
    month_meta: dict[str, dict[str, object]] = {}
    for row in table.to_pylist():
        value = row.get("value")
        code = str(row.get("org_code") or "")
        if not code or value is None:
            continue
        dataset_name = str(row.get("dataset") or "")
        month = _month_from_text(dataset_name) or _month_from_text(
            str(row.get("source_url") or "")
        )
        if month is None:
            continue
        try:
            dims = json.loads(row.get("dimensions") or "{}")
        except (TypeError, ValueError):
            dims = {}
        sheet = str(dims.get("sheet") or "")
        if sheet not in {
            "Table 4", "Table 4a", "Table 4b", "Table 4c", "Table 4d",
            "Table 4e", "Table 4f", "Table 4g", "Table 4h",
        }:
            continue
        by_month[month][code][sheet] += float(value)
        if code not in org_names and row.get("org_name"):
            org_names[code] = str(row["org_name"])
        meta = month_meta.setdefault(
            month,
            {"dataset_names": set(), "source_urls": set(), "sha256s": set(), "fetched_at": ""},
        )
        meta["dataset_names"].add(dataset_name)  # type: ignore[union-attr]
        if row.get("source_url"):
            meta["source_urls"].add(str(row["source_url"]))  # type: ignore[union-attr]
        if row.get("source_file_sha256"):
            meta["sha256s"].add(str(row["source_file_sha256"]))  # type: ignore[union-attr]
        if row.get("fetched_at") and not meta["fetched_at"]:
            meta["fetched_at"] = str(row["fetched_at"])

    # Group published rows for the two community measures by quarter and reporting date.
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in ("OF0001", "OF0005"):
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(mid, str(row.get("period") or ""), reporting_date)].append(row)

    for (mid, quarter_label, reporting_date), pub_group in sorted(groups.items()):
        definition = DERIVED_DEFINITIONS[mid]
        description = str(
            definitions.get(mid, {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        month = _reporting_month(reporting_date)
        stats = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_month": month,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        if month is None or month not in by_month:
            stats["gap"] = (
                f"no community waiting-list workbook for reporting month {reporting_date} in the snapshot"
            )
            gaps.append({"metric_id": mid, **stats})
            metric_periods.setdefault(mid, {})[quarter_label] = stats
            continue
        computed: dict[str, float] = {}
        for code, sheets in by_month[month].items():
            total = sheets.get("Table 4", 0.0)
            if total <= 0:
                continue
            if mid == "OF0001":
                numerator = sum(sheets.get(f"Table 4{letter}", 0.0) for letter in "abcde")
            else:
                numerator = sum(sheets.get(f"Table 4{letter}", 0.0) for letter in ("g", "h"))
            computed[code] = numerator / total * 100.0
        meta = month_meta.get(month, {})
        source_urls = sorted(meta.get("source_urls") or [])
        shas = sorted(meta.get("sha256s") or [])
        source_url = source_urls[0] if source_urls else ""
        sha = shas[0] if shas else ""
        fetched_at = str(meta.get("fetched_at") or "")
        dataset_names = sorted(meta.get("dataset_names") or [])
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            if code not in computed or pub_value is None:
                missing += 1
                continue
            derived = computed[code]
            org_name = str(pub.get("org_name") or org_names.get(code) or "")
            dims = {
                "input_month": month,
                "input_dataset_name": dataset_names[0] if dataset_names else "",
                "nof_reporting_date": reporting_date,
                "source_urls": source_urls,
                "source_file_sha256s": shas,
            }
            derived_rows.append(
                _nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=derived,
                    dimensions=dims,
                    source_url=source_url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = _comparison_row(
                metric_id=mid,
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=derived,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault(mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


def _derive_rtt(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    """Derive OF0003 and OF0023 from the RTT full CSV tidy rows."""
    import pyarrow.parquet as pq

    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    files = _tidy_files(tidy_dir, "nhs-england", "rtt-waiting-times")
    if not files:
        gaps.append(
            {
                "metric_ids": ["OF0003", "OF0023"],
                "reason": "nhs-england/rtt-waiting-times is not present in this snapshot",
            }
        )
        return derived_rows, comparisons, metric_periods, gaps

    # Only the reporting months used by the published NOF rows are needed.
    wanted_months = {
        month
        for row in published_rows
        if str(row.get("metric") or "") in {"OF0003", "OF0023"}
        for month in [_reporting_month(str((row.get("dims") or {}).get("Reporting_date") or ""))]
        if month
    }
    by_month: dict[str, dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(float))
    )
    org_names: dict[str, str] = {}
    month_meta: dict[str, dict[str, object]] = {}
    band_re = re.compile(r"^Gt (\d+) .*Weeks SUM 1$")
    for path in files:
        table = pq.read_table(
            path,
            columns=[
                "period", "org_code", "org_name", "metric", "dimensions", "value",
                "source_url", "source_file_sha256", "fetched_at",
            ],
        )
        for row in table.to_pylist():
            month = str(row.get("period") or "")
            if month not in wanted_months:
                continue
            code = str(row.get("org_code") or "")
            value = row.get("value")
            if not code or value is None:
                continue
            metric = str(row.get("metric") or "")
            if metric != "Total All" and not band_re.match(metric):
                continue
            try:
                dims = json.loads(row.get("dimensions") or "{}")
            except (TypeError, ValueError):
                dims = {}
            if str(dims.get("RTT Part Description") or "") != "Incomplete Pathways":
                continue
            if str(dims.get("Treatment Function Name") or "") != "Total":
                continue
            bucket = by_month[month][code]
            if metric == "Total All":
                bucket["total"] += float(value)
            else:
                match = band_re.match(metric)
                if match:
                    start = int(match.group(1))
                    if start >= 52:
                        bucket["over52"] += float(value)
                    if start < 18:
                        bucket["under18"] += float(value)
            if code not in org_names and row.get("org_name"):
                org_names[code] = str(row["org_name"])
            meta = month_meta.setdefault(
                month,
                {"dataset_names": set(), "source_urls": set(), "sha256s": set(), "fetched_at": ""},
            )
            if row.get("source_url"):
                meta["source_urls"].add(str(row["source_url"]))  # type: ignore[union-attr]
            if row.get("source_file_sha256"):
                meta["sha256s"].add(str(row["source_file_sha256"]))  # type: ignore[union-attr]
            if row.get("fetched_at") and not meta["fetched_at"]:
                meta["fetched_at"] = str(row["fetched_at"])

    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in {"OF0003", "OF0023"}:
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(mid, str(row.get("period") or ""), reporting_date)].append(row)

    for (mid, quarter_label, reporting_date), pub_group in sorted(groups.items()):
        definition = DERIVED_DEFINITIONS[mid]
        description = str(
            definitions.get(mid, {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        month = _reporting_month(reporting_date)
        stats = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_month": month,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        if month is None or month not in by_month:
            stats["gap"] = f"no RTT full CSV rows for reporting month {reporting_date} in the snapshot"
            gaps.append({"metric_id": mid, **stats})
            metric_periods.setdefault(mid, {})[quarter_label] = stats
            continue
        computed: dict[str, float] = {}
        for code, bucket in by_month[month].items():
            total = bucket.get("total", 0.0)
            if total <= 0:
                continue
            numerator = bucket.get("over52", 0.0) if mid == "OF0003" else bucket.get("under18", 0.0)
            computed[code] = numerator / total * 100.0
        meta = month_meta.get(month, {})
        source_urls = sorted(meta.get("source_urls") or [])
        shas = sorted(meta.get("sha256s") or [])
        source_url = source_urls[0] if source_urls else ""
        sha = shas[0] if shas else ""
        fetched_at = str(meta.get("fetched_at") or "")
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            if code not in computed or pub_value is None:
                missing += 1
                continue
            derived = computed[code]
            org_name = str(pub.get("org_name") or org_names.get(code) or "")
            dims = {
                "input_month": month,
                "nof_reporting_date": reporting_date,
                "source_urls": source_urls,
                "source_file_sha256s": shas,
            }
            derived_rows.append(
                _nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=derived,
                    dimensions=dims,
                    source_url=source_url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = _comparison_row(
                metric_id=mid,
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=derived,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault(mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


def _resolve_raw_path(out_dir: Path, raw_path: str, filename: str) -> Path | None:
    candidates = [
        Path(raw_path),
        out_dir.parent / raw_path,
        out_dir / raw_path,
        out_dir / "raw" / filename,
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    matches = list((out_dir / "raw").rglob(filename)) if (out_dir / "raw").exists() else []
    return matches[0] if matches else None


def _cached_full_file(entry: dict[str, object], cache_dirs: list[Path]) -> Path | None:
    url = str(entry.get("url") or "")
    if not url:
        return None
    expected = str(entry.get("sha256") or "")
    for cache_dir in cache_dirs:
        candidate = FileCache(cache_dir).path_for("ukhsa", url)
        if not candidate.exists() or not candidate.is_file():
            continue
        if expected and sha256_file(candidate) != expected:
            continue
        return candidate
    # No verified full original in cache: fetch it from the original publisher
    # into the cache and verify the SHA-256 recorded in raw/index.json.
    target = FileCache(cache_dirs[0]).path_for("ukhsa", url)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 (compatible; nhs-public-data/1.0)"}
        )
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            payload = response.read()
        target.write_bytes(payload)
    except Exception:  # noqa: BLE001 - report the gap instead of failing the run
        target.unlink(missing_ok=True)
        return None
    if expected and sha256_file(target) != expected:
        target.unlink(missing_ok=True)
        return None
    return target


def _find_mrsa_raw(
    out_dir: Path, cache_dir: Path | str | None = None
) -> tuple[Path | None, dict[str, object]]:
    cache_dirs: list[Path] = []
    for candidate in (
        Path(cache_dir) if cache_dir else None,
        out_dir.parent / ".cache" / "downloads",
        Path(".cache/downloads"),
    ):
        if candidate is not None and candidate not in cache_dirs:
            cache_dirs.append(candidate)
    raw_index = out_dir / "raw" / "index.json"
    if raw_index.exists():
        try:
            payload = json.loads(raw_index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        entries = [
            entry
            for entry in payload.get("files") or []
            if str(entry.get("source")) == "ukhsa"
            and str(entry.get("area")) == "healthcare-associated-infections"
            and "mrsa-monthly-table" in str(entry.get("url", "")).lower()
            and str(entry.get("url", "")).lower().split("?")[0].endswith(".ods")
        ]
        entries.sort(key=lambda entry: str(entry.get("period") or ""), reverse=True)
        for entry in entries:
            raw_path = _resolve_raw_path(
                out_dir, str(entry.get("raw_path") or ""), str(entry.get("filename") or "")
            )
            is_sample = (
                str(entry.get("kind") or "") == "sample"
                or str(entry.get("raw_path") or "").endswith(".sample")
                or (raw_path is not None and raw_path.name.endswith(".sample"))
            )
            if is_sample:
                cached = _cached_full_file(entry, cache_dirs)
                if cached is not None:
                    return cached, entry
                continue
            if raw_path is not None:
                return raw_path, entry
    # Fallback: look for an MRSA ODS in the raw folder even without index resolution.
    raw_dir = out_dir / "raw"
    if raw_dir.exists():
        for candidate in sorted(raw_dir.rglob("*MRSA*ods")) + sorted(raw_dir.rglob("*mrsa*ods")):
            if candidate.is_file():
                return candidate, {"url": "", "sha256": "", "fetched_at": "", "filename": candidate.name}
    return None, {}


def _parse_mrsa_ods(path: Path) -> tuple[dict[tuple[str, str], float], set[str], dict[str, str]]:
    """Return healthcare-associated MRSA counts by (org_code, month), available months, names."""
    totals: dict[tuple[str, str], float] = defaultdict(float)
    months: set[str] = set()
    names: dict[str, str] = {}
    ha_metrics = {
        "Hospital-onset, healthcare-associated",
        "Community-onset, healthcare-associated",
    }
    for sheet, rows_iter in iter_ods_tables(path):
        if clean(sheet) != "Table_2_raw_data":
            continue
        header: list[str] | None = None
        index: dict[str, int] = {}
        for raw_row in rows_iter:
            row = [clean(cell) for cell in raw_row]
            if header is None:
                if "Collection" in row and "Metric" in row and "Figure" in row:
                    header = row
                    index = {name: idx for idx, name in enumerate(header)}
                continue
            def cell(name: str) -> str:
                pos = index.get(name)
                return row[pos] if pos is not None and pos < len(row) else ""
            collection = cell("Collection")
            if collection != "MRSA":
                continue
            code = cell("Organisation code")
            if not code:
                continue
            year = parse_number(cell("Year"))
            month = parse_number(cell("Month"))
            if year is None or month is None:
                continue
            month_label = f"{int(year):04d}-{int(month):02d}"
            months.add(month_label)
            if cell("Metric") not in ha_metrics:
                continue
            figure = parse_number(cell("Figure"))
            if figure is None:
                continue
            totals[(code, month_label)] += figure
            if code not in names and cell("Organisation name"):
                names[code] = cell("Organisation name")
        break
    return dict(totals), months, names


def _derive_mrsa(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    raw_path, entry = _find_mrsa_raw(out_dir, cache_dir)
    if raw_path is None:
        gaps.append(
            {
                "metric_ids": ["OF0020"],
                "reason": "full original UKHSA MRSA monthly ODS is not available in the raw layer or download cache; tidy HCAI rows do not retain the Month column",
            }
        )
        return derived_rows, comparisons, metric_periods, gaps
    try:
        totals, available_months, raw_names = _parse_mrsa_ods(raw_path)
    except Exception as error:  # noqa: BLE001 - keep derivation failure honest
        gaps.append(
            {
                "metric_ids": ["OF0020"],
                "reason": f"could not read UKHSA MRSA ODS {raw_path.name}: {type(error).__name__}: {error}",
            }
        )
        return derived_rows, comparisons, metric_periods, gaps
    if not totals:
        gaps.append(
            {
                "metric_ids": ["OF0020"],
                "reason": f"UKHSA MRSA ODS {raw_path.name} did not contain parsable Table_2_raw_data rows",
            }
        )
        return derived_rows, comparisons, metric_periods, gaps

    definition = DERIVED_DEFINITIONS["OF0020"]
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") != "OF0020":
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(str(row.get("period") or ""), reporting_date)].append(row)
    source_url = str(entry.get("url") or "")
    sha = str(entry.get("sha256") or "")
    fetched_at = str(entry.get("fetched_at") or "")
    source_filename = str(entry.get("filename") or raw_path.name)
    for (quarter_label, reporting_date), pub_group in sorted(groups.items()):
        description = str(
            definitions.get("OF0020", {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        end_match = re.search(r"12 months to (?:end of )?([A-Za-z]+ \d{4})", reporting_date)
        end_month = _month_from_text(end_match.group(1)) if end_match else None
        window = _month_range(end_month, 12) if end_month else []
        stats = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_window": f"{window[0]} to {window[-1]}" if window else "",
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        missing_months = [month for month in window if month not in available_months]
        if not window or missing_months:
            stats["gap"] = (
                "UKHSA monthly ODS covers "
                + (f"{min(available_months)} to {max(available_months)}" if available_months else "no months")
                + (
                    f"; missing {', '.join(missing_months)} for the NOF 12-month window"
                    if missing_months
                    else "; could not map the reporting date to a 12-month window"
                )
            )
            gaps.append({"metric_id": "OF0020", **stats})
            metric_periods.setdefault("OF0020", {})[quarter_label] = stats
            continue
        computed: dict[str, float] = {}
        for code in {code for code, _ in totals}:
            computed[code] = sum(totals.get((code, month), 0.0) for month in window)
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            if code not in computed or pub_value is None:
                missing += 1
                continue
            derived = computed[code]
            org_name = str(pub.get("org_name") or raw_names.get(code) or "")
            dims = {
                "input_period_start": window[0],
                "input_period_end": window[-1],
                "nof_reporting_date": reporting_date,
                "source_raw_file": source_filename,
                "source_raw_kind": str(entry.get("kind") or "original"),
                "source_urls": [source_url] if source_url else [],
                "source_file_sha256s": [sha] if sha else [],
            }
            derived_rows.append(
                _nof_derived_row(
                    metric_id="OF0020",
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=derived,
                    dimensions=dims,
                    source_url=source_url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = _comparison_row(
                metric_id="OF0020",
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=derived,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault("OF0020", {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


NSS_BENCHMARK_URL = (
    "https://nhsstaffsurveys.com/static/be505cf2e70c080aa35d34279f68e3f2/"
    "NSS-Benchmark-report-excel-data-for-2021-2025-v2.xlsx"
)
NSS_BENCHMARK_FILENAME = "NSS-Benchmark-report-excel-data-for-2021-2025-v2.xlsx"
NSS_DIRECT_COLUMNS = {
    "OF0047": "E_3",
    "OF0061": "PP3_2",
    "OF0084": "theme_engagement",
}
NSS_QUESTION_COLUMNS = (
    "q9d", "q9f", "q9i", "q7a", "q7h", "q23a", "q23c", "q23d", "q24d", "q24e",
    "q11a", "q11c", "q12b", "q13a", "q13b", "q13c", "q13d", "q17b",
    "q4d", "q6b", "q6d", "q16a",
)
NSS_ETH_COLUMNS = (
    "equal_eth_summary_2", "har_from_pat_eth_summary_2",
    "har_from_staff_eth_summary_2", "q16b_eth_summary_2",
)
NSS_NEGATIVE_QUESTIONS = frozenset(
    {"q11c", "q12b", "q13a", "q13b", "q13c", "q14a", "q14b", "q14c", "q16a", "q16b", "q17b"}
)
CLINICAL_TRIALS_URL = (
    "https://ukcrd.org/ukcrd-projects/ukcrd-projects/study-set-up/"
    "study-set-up-trust-level-set-up-report"
)


def _nof_cache_dirs(out_dir: Path, cache_dir: Path | str | None) -> list[Path]:
    dirs: list[Path] = []
    for candidate in (
        Path(cache_dir) if cache_dir else None,
        out_dir.parent / ".cache" / "downloads",
        Path(".cache/downloads"),
    ):
        if candidate is not None and candidate not in dirs:
            dirs.append(candidate)
    return dirs


def _find_nof_input(
    out_dir: Path, cache_dir: Path | str | None, url: str, filename: str
) -> Path | None:
    dirs = _nof_cache_dirs(out_dir, cache_dir)
    for directory in dirs:
        candidate = FileCache(directory).path_for("nof-inputs", url)
        if candidate.exists() and candidate.is_file():
            return candidate
    for directory in dirs:
        root = directory / "nof-inputs"
        if root.exists():
            matches = sorted(root.rglob(filename))
            if matches:
                return matches[0]
    return None


def _cached_fetched_at(path: Path) -> str:
    meta_path = Path(str(path) + ".meta.json")
    if meta_path.exists():
        try:
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
            return str(payload.get("fetched_at") or "")
        except (OSError, ValueError):
            return ""
    return ""


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _load_nss_benchmark(path: Path) -> dict[str, dict[str, object]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    records: dict[str, dict[str, object]] = {}
    wanted_direct = [f"{col}_{year}" for col in NSS_DIRECT_COLUMNS.values() for year in ("2024", "2025")]
    wanted_questions = [f"{q}_2025" for q in NSS_QUESTION_COLUMNS]
    wanted_eth = [f"{col}_2025" for col in NSS_ETH_COLUMNS]
    wanted = wanted_direct + wanted_questions + wanted_eth
    for sheet in workbook.sheetnames:
        if sheet in ("Notes", "Organisation Benchmark groups"):
            continue
        ws = workbook[sheet]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header = [str(cell) if cell is not None else "" for cell in next(rows_iter)]
        except StopIteration:
            continue
        if "org_id" not in header:
            continue
        index = {name: pos for pos, name in enumerate(header) if name}
        for row in rows_iter:
            org_pos = index.get("org_id")
            if org_pos is None or org_pos >= len(row):
                continue
            code = str(row[org_pos] or "").strip()
            if not code:
                continue
            record = records.setdefault(code, {})
            for name in wanted:
                pos = index.get(name)
                if pos is not None and pos < len(row):
                    record[name] = row[pos]
    workbook.close()
    return records


def _nss_question_score(record: dict[str, object], qid: str, *, invert: bool = False) -> float | None:
    value = _as_float(record.get(f"{qid}_2025"))
    if value is None:
        return None
    if invert or qid in NSS_NEGATIVE_QUESTIONS:
        value = 1.0 - value
    return value * 10.0


def _nss_mean(values: list[float | None]) -> float | None:
    if not values or any(value is None for value in values):
        return None
    return sum(float(value) for value in values if value is not None) / len(values)


def _nss_staff_standards_score(record: dict[str, object]) -> float | None:
    line = _nss_mean([
        _nss_question_score(record, q)
        for q in ("q9d", "q9f", "q9i", "q7a", "q7h", "q23a", "q23c", "q23d", "q24d", "q24e")
    ])
    health = _nss_mean([
        _nss_question_score(record, q) for q in ("q11a", "q11c", "q12b")
    ])
    violence = _nss_mean([
        _nss_question_score(record, q) for q in ("q13a", "q13b", "q13c", "q13d")
    ])
    sexual = _nss_mean([_nss_question_score(record, "q17b")])
    q15 = _as_float(record.get("equal_eth_summary_2_2025"))
    q14a = _as_float(record.get("har_from_pat_eth_summary_2_2025"))
    q14bc = _as_float(record.get("har_from_staff_eth_summary_2_2025"))
    q16b = _as_float(record.get("q16b_eth_summary_2_2025"))
    q16a = _nss_question_score(record, "q16a")  # BME Q16a not published; all-staff proxy documented.
    racism = _nss_mean([
        None if q15 is None else q15 * 10.0,
        None if q14a is None else (1.0 - q14a) * 10.0,
        None if q14bc is None else (1.0 - q14bc) * 10.0,
        q16a,
        None if q16b is None else (1.0 - q16b) * 10.0,
    ])
    flex = _nss_mean([
        _nss_question_score(record, q) for q in ("q4d", "q6b", "q6d")
    ])
    return _nss_mean([line, health, violence, sexual, racism, flex])


def _nss_year(reporting_date: str, quarter_label: str) -> str:
    text = str(reporting_date or "")
    if "2025" in text or "Dec-25" in text:
        return "2025"
    if "2024" in text:
        return "2024"
    if quarter_label.startswith("2025-26") and quarter_label[-1:] in {"1", "2", "3"}:
        return "2024"
    return "2025"


def _derive_nss(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    nss_mids = {"OF0047", "OF0061", "OF0084", "OF0120"}
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in nss_mids:
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(mid, str(row.get("period") or ""), reporting_date)].append(row)
    if not groups:
        return derived_rows, comparisons, metric_periods, gaps
    path = _find_nof_input(out_dir, cache_dir, NSS_BENCHMARK_URL, NSS_BENCHMARK_FILENAME)
    if path is None:
        gaps.append({
            "metric_ids": sorted(nss_mids),
            "reason": "NHS Staff Survey benchmark workbook is not available in the cache/no-f-inputs or download cache",
        })
        return derived_rows, comparisons, metric_periods, gaps
    try:
        records = _load_nss_benchmark(path)
    except Exception as error:  # noqa: BLE001
        gaps.append({
            "metric_ids": sorted(nss_mids),
            "reason": f"could not read NHS Staff Survey benchmark workbook {path.name}: {type(error).__name__}: {error}",
        })
        return derived_rows, comparisons, metric_periods, gaps
    sha = sha256_file(path)
    fetched_at = _cached_fetched_at(path)
    for (mid, quarter_label, reporting_date), pub_group in sorted(groups.items()):
        definition = DERIVED_DEFINITIONS[mid]
        description = str(
            definitions.get(mid, {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        year = _nss_year(reporting_date, quarter_label)
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_year": year,
            "input_source_file": path.name,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            record = records.get(code)
            if record is None or pub_value is None:
                missing += 1
                continue
            value: float | None = None
            input_columns: list[str] = []
            if mid in NSS_DIRECT_COLUMNS:
                column = f"{NSS_DIRECT_COLUMNS[mid]}_{year}"
                value = _as_float(record.get(column))
                input_columns = [column]
            elif mid == "OF0120" and year == "2025":
                value = _nss_staff_standards_score(record)
                input_columns = [
                    "NSS 2025 question columns and BME eth_summary_2 columns",
                ]
            if value is None:
                missing += 1
                continue
            org_name = str(pub.get("org_name") or "")
            dims: dict[str, object] = {
                "input_year": year,
                "input_columns": input_columns,
                "nof_reporting_date": reporting_date,
                "source_file": path.name,
                "source_urls": [NSS_BENCHMARK_URL],
                "source_file_sha256s": [sha],
            }
            if mid == "OF0120":
                dims["definitional_note"] = (
                    "Six equal standards from the published question list; BME responses used for "
                    "tackling racism; BME Q16a is not published in the benchmark so all-staff Q16a "
                    "is used as a documented proxy; scoring uses benchmark favourable proportions * 10."
                )
            derived_rows.append(
                _nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=value,
                    dimensions=dims,
                    source_url=NSS_BENCHMARK_URL,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = _comparison_row(
                metric_id=mid,
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
                round_dp=2,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault(mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


def _sickness_quarter_months(reporting_date: str) -> list[str]:
    text = str(reporting_date or "").strip()
    month_match = re.match(r"^([A-Za-z]{3})-(\d{2})$", text)
    if month_match:
        month = list(calendar.month_abbr).index(month_match.group(1).capitalize())
        year = 2000 + int(month_match.group(2))
        months = []
        for offset in (2, 1, 0):
            m = month - offset
            y = year
            if m <= 0:
                m += 12
                y -= 1
            months.append(f"{y:04d}-{m:02d}")
        return months
    quarter_match = re.match(r"^Q([1-4])\s+(\d{4})", text)
    if not quarter_match:
        quarter_match = re.match(r"^Q([1-4])\s+(\d{2})[/-](\d{2})$", text)
    if not quarter_match:
        return []
    q = int(quarter_match.group(1))
    raw_year = quarter_match.group(2)
    year = int(raw_year) if len(raw_year) == 4 else 2000 + int(raw_year)
    start_month = {1: 4, 2: 7, 3: 10, 4: 1}[q]
    if q == 4:
        year += 1
    return [f"{year:04d}-{start_month + offset:02d}" for offset in (0, 1, 2)]


def _derive_sickness(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    groups: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") != "OF0082":
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(str(row.get("period") or ""), reporting_date)].append(row)
    if not groups:
        return derived_rows, comparisons, metric_periods, gaps
    from .sources.nof_inputs import CURATED_FILES

    monthly: dict[str, dict[str, tuple[float, float]]] = {}
    month_meta: dict[str, dict[str, object]] = {}
    for item in CURATED_FILES:
        if "OF0082" not in str(item.get("nof_metrics") or "") or "rates" not in str(item.get("url") or ""):
            continue
        url = str(item["url"])
        filename = str(item.get("dataset") or "")
        path = _find_nof_input(out_dir, cache_dir, url, filename)
        if path is None:
            continue
        period = str(item.get("period") or "")
        if not re.match(r"^\d{4}-\d{2}$", period):
            continue
        try:
            with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
                reader = csv.DictReader(handle)
                bucket: dict[str, tuple[float, float]] = {}
                for row in reader:
                    code = str(row.get("ORG_CODE") or "").strip()
                    lost = parse_number(row.get("FTE_DAYS_LOST"))
                    available = parse_number(row.get("FTE_DAYS_AVAILABLE"))
                    if not code or lost is None or available is None:
                        continue
                    bucket[code] = (bucket.get(code, (0.0, 0.0))[0] + float(lost),
                                    bucket.get(code, (0.0, 0.0))[1] + float(available))
            if bucket:
                monthly[period] = bucket
                month_meta[period] = {
                    "url": url,
                    "sha256": sha256_file(path),
                    "fetched_at": _cached_fetched_at(path),
                }
        except Exception:  # noqa: BLE001 - leave missing month as a gap
            continue
    held_months = sorted(monthly)
    for (quarter_label, reporting_date), pub_group in sorted(groups.items()):
        definition = DERIVED_DEFINITIONS["OF0082"]
        description = str(
            definitions.get("OF0082", {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        months = _sickness_quarter_months(reporting_date)
        missing_months = [month for month in months if month not in monthly]
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_months": months,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        if not months or missing_months:
            stats["gap"] = (
                "No complete quarter: reporting date " + (reporting_date or "unknown")
                + " needs monthly sickness rate files " + ", ".join(months or ["unknown"])
                + "; missing " + ", ".join(missing_months or ["unknown"])
                + " (held months: " + (", ".join(held_months) or "none") + ")."
            )
            gaps.append({"metric_id": "OF0082", **stats})
            metric_periods.setdefault("OF0082", {})[quarter_label] = stats
            continue
        computed: dict[str, float] = {}
        for code in set.intersection(*(set(monthly[m]) for m in months)):
            lost = sum(monthly[m][code][0] for m in months)
            available = sum(monthly[m][code][1] for m in months)
            if available > 0:
                computed[code] = lost / available * 100.0
        source_urls = sorted({str(month_meta[m]["url"]) for m in months})
        shas = sorted({str(month_meta[m]["sha256"]) for m in months})
        fetched_at = str(month_meta[months[0]]["fetched_at"])
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            if code not in computed or pub_value is None:
                missing += 1
                continue
            value = computed[code]
            org_name = str(pub.get("org_name") or "")
            dims = {
                "input_months": months,
                "nof_reporting_date": reporting_date,
                "source_urls": source_urls,
                "source_file_sha256s": shas,
                "numerator": sum(monthly[m][code][0] for m in months),
                "denominator": sum(monthly[m][code][1] for m in months),
            }
            derived_rows.append(_nof_derived_row(
                metric_id="OF0082", definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code, org_name=org_name, value=value, dimensions=dims,
                source_url=source_urls[0] if source_urls else "",
                sha256=shas[0] if shas else "", fetched_at=fetched_at,
            ))
            comparison = _comparison_row(
                metric_id="OF0082", description=description, quarter_label=quarter_label,
                reporting_date=reporting_date, org_code=code, org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value, tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault("OF0082", {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


def _dqmi_number(value: object) -> float | None:
    text = str(value or "").strip().replace(",", "")
    if text in ("", "*", "-", "N/A", "n/a", "None"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _dqmi_provider_score(
    rows: list[dict[str, str]],
) -> tuple[float, float, float, int] | None:
    """Return (DQMI, mean data item score, coverage factor, standard item count).

    Dataset Score is the published mean of the standard data item scores for a
    dataset.  Weighting each dataset score by its number of Standard Item=1 rows
    gives the mean of all standard data item scores.  The coverage factor is the
    row-weighted mean of Coverage per dataset across all provider rows, which
    reproduces the published provider DQMI column (coverage 0 datasets have a
    zero dataset score and zero coverage).
    """
    if not rows:
        return None
    standard_counts: dict[str, int] = defaultdict(int)
    row_counts: dict[str, int] = defaultdict(int)
    dataset_scores: dict[str, float] = {}
    dataset_coverage: dict[str, float] = {}
    for row in rows:
        dataset = str(row.get("Dataset") or "").strip()
        if not dataset:
            continue
        row_counts[dataset] += 1
        if str(row.get("Standard Item") or "").strip() == "1":
            standard_counts[dataset] += 1
        if dataset not in dataset_scores:
            dataset_scores[dataset] = _dqmi_number(row.get("Dataset Score")) or 0.0
            dataset_coverage[dataset] = _dqmi_number(row.get("Coverage per dataset")) or 0.0
    total_standard = sum(standard_counts.values())
    total_rows = sum(row_counts.values())
    if total_standard <= 0 or total_rows <= 0:
        return None
    mean_item_score = sum(
        dataset_scores.get(dataset, 0.0) * count
        for dataset, count in standard_counts.items()
    ) / total_standard
    coverage_factor = sum(
        dataset_coverage.get(dataset, 0.0) * count
        for dataset, count in row_counts.items()
    ) / total_rows
    return mean_item_score * coverage_factor, mean_item_score, coverage_factor, total_standard


def _derive_dqmi(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    groups: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") != "OF0096":
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(str(row.get("period") or ""), reporting_date)].append(row)
    if not groups:
        return derived_rows, comparisons, metric_periods, gaps
    from .sources.nof_inputs import CURATED_FILES

    entries = {
        str(item.get("period") or ""): item
        for item in CURATED_FILES
        if "OF0096" in str(item.get("nof_metrics") or "")
    }
    loaded: dict[str, tuple[dict[str, list[dict[str, str]]], dict[str, object]]] = {}
    definition = DERIVED_DEFINITIONS["OF0096"]
    for (quarter_label, reporting_date), pub_group in sorted(groups.items()):
        description = str(
            definitions.get("OF0096", {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        month = _reporting_month(reporting_date)
        item = entries.get(month or "")
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_month": month,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        path = None
        url = ""
        if item is not None:
            url = str(item["url"])
            path = _find_nof_input(out_dir, cache_dir, url, Path(url).name)
        if item is None or path is None:
            stats["gap"] = (
                "No DQMI monthly CSV held for reporting date "
                + (reporting_date or "unknown")
                + " (" + (month or "unknown") + ")."
            )
            gaps.append({"metric_id": "OF0096", **stats})
            metric_periods.setdefault("OF0096", {})[quarter_label] = stats
            continue
        if month not in loaded:
            by_provider: dict[str, list[dict[str, str]]] = defaultdict(list)
            reporting_period = ""
            with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
                for row in csv.DictReader(handle):
                    code = str(row.get("Data Provider Code") or "").strip()
                    if not code:
                        continue
                    by_provider[code].append(row)
                    if not reporting_period:
                        reporting_period = str(row.get("Reporting Period") or "").strip()
            loaded[month] = (
                by_provider,
                {
                    "url": url,
                    "sha256": sha256_file(path),
                    "fetched_at": _cached_fetched_at(path),
                    "reporting_period": reporting_period,
                },
            )
        by_provider, meta = loaded[month]
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            provider_rows = by_provider.get(code)
            if not provider_rows or pub_value is None:
                missing += 1
                continue
            result = _dqmi_provider_score(provider_rows)
            if result is None:
                missing += 1
                continue
            value, mean_item_score, coverage_factor, standard_count = result
            org_name = str(pub.get("org_name") or "")
            dims = {
                "input_month": month,
                "dqmi_reporting_period": meta.get("reporting_period", ""),
                "mean_data_item_score": round(mean_item_score, 6),
                "coverage_factor": round(coverage_factor, 6),
                "standard_item_count": standard_count,
                "source_urls": [url],
                "source_file_sha256s": [meta["sha256"]],
            }
            derived_rows.append(_nof_derived_row(
                metric_id="OF0096", definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code, org_name=org_name, value=value, dimensions=dims,
                source_url=url, sha256=str(meta["sha256"]),
                fetched_at=str(meta["fetched_at"] or ""),
            ))
            comparison = _comparison_row(
                metric_id="OF0096", description=description, quarter_label=quarter_label,
                reporting_date=reporting_date, org_code=code, org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value, tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]), round_dp=1,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault("OF0096", {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


def _parse_ncci_cost(value: object) -> float:
    text = str(value or "").strip()
    if text in ("", "*", "-", "N/A", "n/a", "None"):
        return 0.0
    cleaned = re.sub(r"[^0-9.\-]", "", text)
    if cleaned in ("", "-", ".", "-."):
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


NCCI_CODE_ALIASES = {
    "2023-24": {
        "G6V2S": (
            "RRP",
            "G6V2S North London NHS Foundation Trust; 2023/24 source data uses predecessor "
            "RRP (Barnet, Enfield and Haringey Mental Health NHS Trust)",
        )
    },
    "2024-25": {
        "G6V2S": (
            "TAF",
            "G6V2S North London NHS Foundation Trust; 2024/25 NCCI workbook uses predecessor "
            "TAF (Camden and Islington NHS Foundation Trust)",
        )
    },
}


def _ncci_reporting_period(reporting_date: str) -> str | None:
    text = str(reporting_date or "").strip()
    if text in ("2023/24", "2023/2024"):
        return "2023-24"
    if text in ("2024/25", "2025"):
        return "2024-25"
    if text in ("2025/26", "2025/2026"):
        return "2025-26"
    return None


def _load_ncci_totals(path: Path) -> dict[str, dict[str, object]]:
    """Read provider overall NCCI Totals from the MFF-adjusted mapping-pot workbook.

    Fallback: sum the MFF-adjusted Actual Cost and Expected Cost rows in the
    department/service CSV if the workbook is not present.
    """
    with zipfile.ZipFile(path) as archive:
        workbooks = [
            name for name in archive.namelist()
            if name.lower().endswith(".xlsx")
            and "adjusted" in name.lower()
            and "unadjusted" not in name.lower()
        ]
        if workbooks:
            try:
                from openpyxl import load_workbook

                member = workbooks[0]
                workbook = load_workbook(
                    io.BytesIO(archive.read(member)), read_only=True, data_only=True
                )
                sheet = workbook[workbook.sheetnames[0]]
                rows_iter = sheet.iter_rows(values_only=True)
                next(rows_iter, None)  # mapping pot header
                next(rows_iter, None)  # Provider / NCCI header
                totals: dict[str, dict[str, object]] = {}
                for row in rows_iter:
                    if not row or not row[0]:
                        continue
                    provider = str(row[0]).strip()
                    if not provider or provider == "Provider":
                        continue
                    code = provider.split(" - ", 1)[0].strip()
                    if not code:
                        continue
                    total = row[-1]
                    if isinstance(total, (int, float)):
                        totals[code] = {
                            "ncci": float(total),
                            "rows": 1,
                            "source": member,
                        }
                workbook.close()
                if totals:
                    return totals
            except Exception:  # noqa: BLE001 - fall back to the CSV cost rows
                pass
        names = [
            name for name in archive.namelist()
            if name.lower().endswith(".csv")
            and "adjusted" in name.lower()
            and "unadjusted" not in name.lower()
        ]
        if not names:
            names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not names:
            return {}
        member = names[0]
        totals = {}

        def _is_numeric_cost(value: object) -> bool:
            text = str(value if value is not None else "").strip()
            if text in ("", "*", "-", "N/A", "n/a", "None"):
                return False
            cleaned = re.sub(r"[^0-9.\-]", "", text)
            if cleaned in ("", "-", ".", "-."):
                return False
            try:
                float(cleaned)
                return True
            except ValueError:
                return False

        with archive.open(member) as handle:
            reader = csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8-sig", errors="replace"))
            fields = set(reader.fieldnames or [])
            provider_key = "Provider" if "Provider" in fields else "Provider Code"
            actual_key = "Actual Cost" if "Actual Cost" in fields else "MFFd Actual Cost"
            expected_key = "Expected Cost" if "Expected Cost" in fields else "MFFd Expected Cost"
            for row in reader:
                provider = str(row.get(provider_key) or "").strip()
                if not provider:
                    continue
                code = provider.split(" - ", 1)[0].strip()
                if not code:
                    continue
                actual_raw = row.get(actual_key)
                expected_raw = row.get(expected_key)
                if not (_is_numeric_cost(actual_raw) or _is_numeric_cost(expected_raw)):
                    continue
                bucket = totals.setdefault(code, {"actual": 0.0, "expected": 0.0, "rows": 0, "source": member})
                bucket["actual"] = float(bucket["actual"]) + _parse_ncci_cost(actual_raw)
                bucket["expected"] = float(bucket["expected"]) + _parse_ncci_cost(expected_raw)
                bucket["rows"] = int(bucket["rows"]) + 1
        for bucket in totals.values():
            expected = float(bucket["expected"])
            if expected > 0:
                bucket["ncci"] = float(bucket["actual"]) / expected * 100.0
        return totals


def _derive_ncc(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    groups: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") != "OF0086":
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(str(row.get("period") or ""), reporting_date)].append(row)
    if not groups:
        return derived_rows, comparisons, metric_periods, gaps
    from .sources.nof_inputs import CURATED_FILES

    entries = {
        str(item.get("period") or ""): item
        for item in CURATED_FILES
        if "OF0086" in str(item.get("nof_metrics") or "")
        and (
            "ncci" in str(item.get("url") or "").lower()
            or "organisation_level_source_data_2" in str(item.get("url") or "").lower()
        )
    }
    loaded: dict[str, tuple[dict[str, dict[str, float | int]], dict[str, object]]] = {}
    definition = DERIVED_DEFINITIONS["OF0086"]
    for (quarter_label, reporting_date), pub_group in sorted(groups.items()):
        description = str(
            definitions.get("OF0086", {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        ncci_period = _ncci_reporting_period(reporting_date)
        item = entries.get(ncci_period or "")
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "ncci_year": ncci_period,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        path = None
        url = ""
        if item is not None:
            url = str(item["url"])
            path = _find_nof_input(out_dir, cache_dir, url, Path(url).name)
        if item is None or path is None:
            stats["gap"] = (
                "No trust-level NCCI ZIP held for published reporting date "
                + (reporting_date or "unknown")
                + "."
            )
            gaps.append({"metric_id": "OF0086", **stats})
            metric_periods.setdefault("OF0086", {})[quarter_label] = stats
            continue
        if ncci_period not in loaded:
            loaded[ncci_period] = (
                _load_ncci_totals(path),
                {
                    "url": url,
                    "sha256": sha256_file(path),
                    "fetched_at": _cached_fetched_at(path),
                },
            )
        totals, meta = loaded[ncci_period]
        diffs: list[float] = []
        missing: list[str] = []
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            lookup_code = code
            alias_note = ""
            alias = NCCI_CODE_ALIASES.get(ncci_period or "", {}).get(code)
            if alias:
                lookup_code, alias_note = alias
            bucket = totals.get(lookup_code)
            if not bucket or "ncci" not in bucket or pub_value is None:
                missing.append(code)
                continue
            value = float(bucket["ncci"])
            org_name = str(pub.get("org_name") or "")
            dims = {
                "ncci_year": ncci_period,
                "ncci_reporting_date": reporting_date,
                "ncci_total": round(value, 6),
                "ncci_source_sheet": str(bucket.get("source") or ""),
                "ncci_code_used": lookup_code,
                "source_urls": [url],
                "source_file_sha256s": [meta["sha256"]],
            }
            if alias_note:
                dims["ncci_code_mapping_note"] = alias_note
            derived_rows.append(_nof_derived_row(
                metric_id="OF0086", definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code, org_name=org_name, value=value, dimensions=dims,
                source_url=url, sha256=str(meta["sha256"]),
                fetched_at=str(meta["fetched_at"] or ""),
            ))
            comparison = _comparison_row(
                metric_id="OF0086", description=description, quarter_label=quarter_label,
                reporting_date=reporting_date, org_code=code, org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value, tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]), round_dp=2,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = len(missing)
            stats["missing_input_codes"] = sorted(missing)
        metric_periods.setdefault("OF0086", {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


class _SimpleTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag == "table" and self._table is None:
            self._table = []
        elif self._table is not None and tag == "tr":
            self._row = []
        elif self._table is not None and tag in ("td", "th"):
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None
        elif self._table is not None and tag == "tr" and self._row is not None:
            self._table.append(self._row)
            self._row = None
        elif self._table is not None and tag in ("td", "th") and self._cell is not None:
            if self._row is not None:
                self._row.append(" ".join(html_lib.unescape("".join(self._cell)).split()))
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _parse_clinical_trials_html(text: str) -> tuple[dict[str, dict[str, object]], str]:
    parser = _SimpleTableParser()
    parser.feed(text)
    rows: dict[str, dict[str, object]] = {}
    for table in parser.tables:
        if not table:
            continue
        header_index = None
        for pos, row in enumerate(table):
            if any(cell.strip().lower() == "trust code" for cell in row):
                header_index = pos
                break
        if header_index is None:
            continue
        header = [cell.strip().lower() for cell in table[header_index]]
        try:
            code_col = header.index("trust code")
        except ValueError:
            continue
        count_col = next((j for j, h in enumerate(header) if "studies that recruited" in h or "number of studies" in h), None)
        pct_col = next((j for j, h in enumerate(header) if "within 90" in h or "% studies completing set-up" in h), None)
        if count_col is None or pct_col is None:
            continue
        for row in table[header_index + 1:]:
            if len(row) <= max(code_col, count_col, pct_col):
                continue
            code = row[code_col].strip()
            if not re.match(r"^[A-Z0-9]{3,6}$", code) or code in rows:
                continue
            count = parse_number(row[count_col])
            pct_text = row[pct_col].strip().replace("%", "").replace(",", "")
            n = int(round(float(count))) if count is not None else None
            if pct_text in ("", "-", "–"):
                if n == 0:
                    rows[code] = {
                        "org_name": row[0].strip() if row else "",
                        "studies_count": 0,
                        "displayed_percent": None,
                        "inferred_numerator": 0,
                        "derived_percent": 0.0,
                        "zero_studies_dash": True,
                    }
                continue
            try:
                pct = float(pct_text)
            except ValueError:
                continue
            if n is None or n <= 0:
                continue
            numerator = int((Decimal(str(n)) * Decimal(str(pct)) / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            rows[code] = {
                "org_name": row[0].strip() if row else "",
                "studies_count": n,
                "displayed_percent": pct,
                "inferred_numerator": numerator,
                "derived_percent": numerator / n * 100.0 if n else None,
                "zero_studies_dash": False,
            }
    plain = html_lib.unescape(re.sub(r"<[^>]+>", " ", text))
    plain = re.sub(r"\s+", " ", plain)
    match = re.search(r"Report date\s*:\s*([0-9]{1,2}\s+[A-Za-z]+\s+20\d\d)", plain)
    report_date = match.group(1) if match else ""
    return rows, report_date


def _fetch_clinical_trials_html(
    out_dir: Path, cache_dir: Path | str | None = None
) -> tuple[bytes, str, str]:
    dirs = _nof_cache_dirs(out_dir, cache_dir)
    for directory in dirs:
        path = FileCache(directory).path_for("nof-inputs", CLINICAL_TRIALS_URL)
        if path.exists() and path.is_file():
            payload = path.read_bytes()
            return payload, hashlib.sha256(payload).hexdigest(), _cached_fetched_at(path)
    target = FileCache(dirs[0]).path_for("nof-inputs", CLINICAL_TRIALS_URL)
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        CLINICAL_TRIALS_URL,
        headers={"User-Agent": "Mozilla/5.0 (compatible; nhs-public-data/1.0)"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        payload = response.read()
    target.write_bytes(payload)
    fetched_at = utc_now()
    sha = hashlib.sha256(payload).hexdigest()
    Path(str(target) + ".meta.json").write_text(
        json.dumps({"url": CLINICAL_TRIALS_URL, "sha256": sha, "bytes": len(payload), "fetched_at": fetched_at}, indent=2),
        encoding="utf-8",
    )
    return payload, sha, fetched_at


def _derive_clinical_trials(
    out_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    groups: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        if str(row.get("metric") or "") != "OF0094":
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(str(row.get("period") or ""), reporting_date)].append(row)
    if not groups:
        return derived_rows, comparisons, metric_periods, gaps
    try:
        payload, sha, fetched_at = _fetch_clinical_trials_html(out_dir, cache_dir)
        text = payload.decode("utf-8", errors="replace")
        parsed_rows, report_date = _parse_clinical_trials_html(text)
    except Exception as error:  # noqa: BLE001
        gaps.append({
            "metric_id": "OF0094",
            "reason": f"could not fetch/parse public UKCRD trust-level HTML tables: {type(error).__name__}: {error}",
        })
        return derived_rows, comparisons, metric_periods, gaps
    if not parsed_rows:
        gaps.append({"metric_id": "OF0094", "reason": "public UKCRD trust-level HTML tables contained no parsable trust rows"})
        return derived_rows, comparisons, metric_periods, gaps
    definition = DERIVED_DEFINITIONS["OF0094"]
    description = str(
        definitions.get("OF0094", {}).get("Description")
        or (next(iter(groups.values()))[0].get("dims") or {}).get("Metric_description")
        or ""
    )
    for (quarter_label, reporting_date), pub_group in sorted(groups.items()):
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_source_url": CLINICAL_TRIALS_URL,
            "input_source_sha256": sha,
            "html_report_date": report_date,
            "parsed_trust_rows": len(parsed_rows),
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        diffs: list[float] = []
        missing = 0
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            parsed = parsed_rows.get(code)
            if parsed is None or parsed.get("derived_percent") is None or pub_value is None:
                missing += 1
                continue
            value = float(parsed["derived_percent"])
            org_name = str(pub.get("org_name") or parsed.get("org_name") or "")
            dims: dict[str, object] = {
                "input_page_url": CLINICAL_TRIALS_URL,
                "input_page_sha256": sha,
                "html_report_date": report_date,
                "parsed_studies_count": parsed["studies_count"],
                "parsed_displayed_percent": parsed["displayed_percent"],
                "zero_studies_dash": parsed.get("zero_studies_dash", False),
                "inferred_numerator": parsed["inferred_numerator"],
                "inferred_denominator": parsed["studies_count"],
                "nof_reporting_date": reporting_date,
            }
            derived_rows.append(_nof_derived_row(
                metric_id="OF0094", definition={**definition, "Description": description},
                quarter={"period": quarter_label, "reporting_date": reporting_date},
                org_code=code, org_name=org_name, value=value, dimensions=dims,
                source_url=CLINICAL_TRIALS_URL, sha256=sha, fetched_at=fetched_at,
            ))
            comparison = _comparison_row(
                metric_id="OF0094", description=description, quarter_label=quarter_label,
                reporting_date=reporting_date, org_code=code, org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=value, tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]), round_dp=2,
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault("OF0094", {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


def _write_derived_parquet(rows: list[dict[str, object]], path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    fields = []
    for column in SCHEMA_COLUMNS:
        fields.append((column, pa.float64() if column == "value" else pa.string()))
    schema = pa.schema(fields)
    columns: dict[str, list[object]] = {column: [] for column in SCHEMA_COLUMNS}
    for row in rows:
        for column in SCHEMA_COLUMNS:
            value = row.get(column, "")
            if column == "value":
                columns[column].append(float(value) if value not in ("", None) else None)
            else:
                columns[column].append(None if value in ("", None) else str(value))
    arrays = [pa.array(columns[column], type=schema.field(column).type) for column in SCHEMA_COLUMNS]
    table = pa.Table.from_arrays(arrays, schema=schema)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, str(path), compression="zstd", compression_level=3)


def _write_comparison_csv(rows: list[dict[str, object]], path: Path) -> None:
    fieldnames = [
        "metric_id", "metric_description", "quarter", "reporting_date",
        "trust_code", "trust_name", "published_value", "derived_value",
        "abs_diff", "tolerance", "matched", "exact_match", "status",
        "source_dataset",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(
            rows,
            key=lambda item: (
                str(item.get("metric_id")),
                str(item.get("quarter")),
                str(item.get("trust_code")),
            ),
        ):
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _metric_reason(mid: str) -> str:
    if mid in RAW_REASONS:
        return RAW_REASONS[mid]
    if re.match(r"^OF1\d{3}$", mid):
        return (
            "Legacy 2025/26 NOF score/summary not rebuilt: either CQC or combined "
            "finance proprietary scoring is not reproducible from public raw "
            "values, or the technical annex rule/threshold could not be evidenced "
            "or did not reconstruct the published score."
        )
    if re.match(r"^OF(?:2\d{3})$", mid):
        return (
            "2026/27 NOF score not rebuilt: the 2026/27 methodology manual does not "
            "publish this metric's scoring model/threshold (the linked technical "
            "annex is 2025/26), or the input raw measure is not available for the "
            "NOF period; independent derivation cannot be evidenced."
        )
    if re.match(r"^OF(?:4\d{3}|5\d{3})$", mid):
        return (
            "UNVERIFIED MEAN-BASED CALCULATION ONLY (not a match): official component "
            "membership/weights are not public, so no verified derivation is claimed. "
            "An unweighted mean of the available derived individual metric scores is "
            "written separately to nof/unverified_summary_derivations.json."
        )
    if re.match(r"^OF0\d{3}$", mid):
        return (
            "Historical/withdrawn NOF raw measure not part of the current 2026/27 "
            "trust metrics; no same-period input or derivation was evidenced."
        )
    return (
        "No documented same-period derivation from the current pipeline data; "
        "the required definition/input combination was not evidenced."
    )


def _derive_unverified_summaries(
    all_derived: list[dict[str, object]],
    definitions: dict[str, dict[str, object]],
) -> dict[str, object]:
    """Mean of available derived individual metric scores, clearly unverified.

    This is deliberately NOT added to comparison.csv or counted as matched.
    Published component membership and weights are not public, so this is only
    a transparent mean-based proxy over independently derived score rows.
    """
    domain_aliases = {
        "Finance, productivity and innovation": "Finance and productivity",
        "People": "People and workforce",
        "Experience of care": "Effectiveness and experience",
        "Effectiveness of care and population health": "Effectiveness and experience",
    }
    score_rows = [
        row for row in all_derived
        if re.match(r"^OF[12]\d{3}$", str(row.get("metric") or ""))
        and row.get("value") is not None
    ]
    by_period: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in score_rows:
        by_period[str(row.get("period") or "")].append(row)
    metrics: list[dict[str, object]] = []
    summary_ids = sorted(
        mid for mid in definitions
        if re.match(r"^OF(?:4|5)\d{3}$", str(mid))
    )
    for mid in summary_ids:
        defn = definitions.get(mid) or {}
        domain = str(defn.get("Domain") or "")
        expected = "2026-27" if mid.startswith(("OF42", "OF43", "OF52")) else "2025-26"
        periods: dict[str, object] = {}
        for period, period_rows in sorted(by_period.items()):
            if not period.startswith(expected):
                continue
            if domain and domain != "Summary":
                targets = {domain, domain_aliases.get(domain, domain)}
                rows = [
                    row for row in period_rows
                    if str((definitions.get(str(row.get("metric"))) or {}).get("Domain") or "") in targets
                ]
            else:
                rows = period_rows
            fallback = False
            if domain and domain != "Summary" and not rows:
                rows = period_rows
                fallback = True
            components = sorted({str(row.get("metric") or "") for row in rows if row.get("metric")})
            grouped: dict[str, list[float]] = defaultdict(list)
            for row in rows:
                code = str(row.get("org_code") or "")
                if code:
                    grouped[code].append(float(row["value"]))  # type: ignore[arg-type]
            organisations: dict[str, float] = {}
            for code, values in sorted(grouped.items()):
                mean = Decimal(str(sum(values) / len(values))).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                organisations[code] = float(mean)
            periods[period] = {
                "organisations": organisations,
                "organisation_count": len(organisations),
                "component_metrics": components,
                "component_count": len(components),
                "proxy_basis": (
                    "fallback unweighted mean across all available derived individual metric scores "
                    "(no derived metric in this domain); 2dp half-up"
                    if fallback else
                    "unweighted mean of available derived individual metric scores, 2dp half-up"
                ),
                "domain_component_fallback": fallback,
            }
        metrics.append(
            {
                "metric_id": mid,
                "description": str(defn.get("Description") or ""),
                "domain": domain,
                "sub_domain": str(defn.get("Sub-domain") or ""),
                "verified": False,
                "label": "UNVERIFIED MEAN-BASED CALCULATION - NOT A NOF MATCH",
                "periods": periods,
            }
        )
    return {
        "generated_at": utc_now(),
        "label": "UNVERIFIED MEAN-BASED SUMMARY CALCULATIONS - OUR CALCULATION, NOT A MATCH",
        "method_manual_url": METHOD_MANUAL_URL,
        "caveat": (
            "Official component metric membership and weights for domain, segment and "
            "average summaries are not public. Each value is the unweighted mean of "
            "available independently derived individual metric scores for that trust "
            "and period. It is not compared with published aggregates and is not "
            "counted as verified or matched."
        ),
        "metric_count": len(metrics),
        "metrics": metrics,
    }


def derive_nof(out_dir: Path, cache_dir: Path | str | None = None) -> dict[str, object]:
    """Run the manual-only NOF derivation/comparison and write nof/ outputs."""
    from . import (
        nof_batch_final,
        nof_batch_finance,
        nof_batch_hist,
        nof_batch_mh,
        nof_batch_mh_annual,
        nof_batch_other,
        nof_batch_remaining,
        nof_batch_shmi_hcai,
        nof_batch_summary,
        nof_batch_urgent,
    )
    from .nof_extended import (
        SCORE_RULES,
        derive_cancer,
        derive_rtt_from_originals,
        derive_scores,
        score_definition,
    )

    out_dir = Path(out_dir)
    tidy_dir = out_dir / "tidy"
    nof_dir = out_dir / "nof"
    nof_dir.mkdir(parents=True, exist_ok=True)
    definitions = _load_definitions(out_dir, tidy_dir)
    batch_defs: dict[str, dict[str, object]] = {}
    for batch_module in (
        nof_batch_urgent,
        nof_batch_mh,
        nof_batch_other,
        nof_batch_hist,
        nof_batch_mh_annual,
        nof_batch_shmi_hcai,
        nof_batch_summary,
        nof_batch_final,
        nof_batch_finance,
        nof_batch_remaining,
    ):
        batch_defs.update(batch_module.BATCH_DEFINITIONS)
    all_defs: dict[str, dict[str, object]] = {
        **DERIVED_DEFINITIONS,
        **batch_defs,
        **{mid: score_definition(rule) for mid, rule in SCORE_RULES.items()},
    }
    derived_ids = list(all_defs)
    published_rows = _load_published_nof(tidy_dir, list(definitions))

    all_derived: list[dict[str, object]] = []
    all_comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    derivation_gaps: list[dict[str, object]] = []
    def _safe_batch(module: object, raw_name: str):
        if not (out_dir / "raw" / "nof-inputs" / raw_name).exists():
            return [], [], {}, []
        return module.derive_batch(  # type: ignore[attr-defined]
            out_dir, tidy_dir, definitions, published_rows, cache_dir
        )

    derive_calls = [
        (lambda: _derive_community(out_dir, tidy_dir, definitions, published_rows), ["OF0001", "OF0005"]),
        (
            lambda: derive_rtt_from_originals(out_dir, tidy_dir, definitions, published_rows, cache_dir),
            ["OF0003", "OF0023"],
        ),
        (
            lambda: _safe_batch(nof_batch_urgent, "batch-urgent"),
            sorted(nof_batch_urgent.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_mh, "batch-mh"),
            sorted(nof_batch_mh.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_other, "batch-other"),
            sorted(nof_batch_other.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_hist, "batch-hist"),
            sorted(nof_batch_hist.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_mh_annual, "batch-mh-annual"),
            sorted(nof_batch_mh_annual.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_remaining, "batch-remaining"),
            sorted(nof_batch_remaining.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_finance, "batch-finance"),
            sorted(nof_batch_finance.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_shmi_hcai, "batch-shmi-hcai"),
            sorted(nof_batch_shmi_hcai.BATCH_DEFINITIONS),
        ),
        (
            lambda: derive_cancer(out_dir, tidy_dir, definitions, published_rows, cache_dir),
            ["OF0010", "OF0011"],
        ),
        (
            lambda: _derive_nss(out_dir, definitions, published_rows, cache_dir),
            ["OF0047", "OF0061", "OF0084", "OF0120"],
        ),
        (
            lambda: _derive_sickness(out_dir, definitions, published_rows, cache_dir),
            ["OF0082"],
        ),
        (
            lambda: _derive_ncc(out_dir, definitions, published_rows, cache_dir),
            ["OF0086"],
        ),
        (
            lambda: _derive_dqmi(out_dir, definitions, published_rows, cache_dir),
            ["OF0096"],
        ),
        (
            lambda: _derive_clinical_trials(out_dir, definitions, published_rows, cache_dir),
            ["OF0094"],
        ),
        (
            lambda: derive_scores(out_dir, tidy_dir, definitions, all_derived),
            list(SCORE_RULES),
        ),
        (
            lambda: _safe_batch(nof_batch_summary, "batch-summary"),
            sorted(nof_batch_summary.BATCH_DEFINITIONS),
        ),
        (
            lambda: _safe_batch(nof_batch_final, "batch-final"),
            sorted(nof_batch_final.BATCH_DEFINITIONS),
        ),
    ]
    if not (out_dir / "raw" / "nof-inputs" / "batch-other").exists():
        derive_calls.insert(1, (lambda: _derive_mrsa(out_dir, definitions, published_rows, cache_dir), ["OF0020"]))
    for fn, ids in derive_calls:
        rows, comps, periods, gaps = fn()
        all_derived.extend(rows)
        all_comparisons.extend(comps)
        for mid, stats in periods.items():
            metric_periods.setdefault(mid, {}).update(stats)
        derivation_gaps.extend(gaps)

    # Unresolved metrics from the remaining/finance batches are not in
    # BATCH_DEFINITIONS; keep their checked pages and missing item in the
    # registry/unverified JSON.
    for mid, item in getattr(nof_batch_remaining, "UNRESOLVED_METRICS", {}).items():
        derivation_gaps.append(
            {
                "metric_id": mid,
                "reason": str(item.get("missing") or ""),
                "missing": str(item.get("missing") or ""),
                "publisher_pages_checked": list(item.get("publisher_pages_checked") or []),
                "date_checked": str(item.get("date_checked") or ""),
            }
        )
    for mid, item in getattr(nof_batch_finance, "BATCH_UNRESOLVED", {}).items():
        derivation_gaps.append(
            {
                "metric_id": mid,
                "reason": str(item.get("missing") or ""),
                "missing": str(item.get("missing") or ""),
                "publisher_pages_checked": list(item.get("publisher_pages") or []),
                "date_checked": str(item.get("date_checked") or ""),
            }
        )

    derived_ids_success = sorted(
        mid for mid in derived_ids if any(
            int(stats.get("derived_rows") or 0) > 0
            for stats in metric_periods.get(mid, {}).values()
        )
    )
    unverified_summaries = _derive_unverified_summaries(all_derived, definitions)

    PUBLISHED_FLAGS_NO_BASE_DATA: dict[str, str] = {
        "OF5004": (
            "Published flag, no base data: the published NOF dataset carries OF5004 as a "
            "supplied financial override flag (1 when the trust is in financial deficit). "
            "NHS England does not publish the trust-level base finance plan/deficit "
            "determination; no public source for the underlying finance data was found."
        ),
        "OF5007": (
            "Published flag, no base data: the published NOF dataset carries OF5007 as a "
            "supplied Recovery Support Programme flag. No public dated trust-level RSP "
            "flag or underlying base file was found for the published quarters."
        ),
        "OF5204": (
            "Published flag, no base data: the published NOF dataset carries OF5204 as a "
            "supplied 2026/27 financial override flag (1 for financial deficit). The "
            "2026/27 technical annex and trust-level base finance returns are not published."
        ),
    }

    # Build per-metric derivation stats, including published periods not attempted.
    published_by_metric: dict[str, set[str]] = defaultdict(set)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid:
            published_by_metric[mid].add(str(row.get("period") or ""))
    metric_stats: dict[str, dict[str, object]] = {}
    comparisons_by_metric: dict[str, list[dict[str, object]]] = defaultdict(list)
    for comparison in all_comparisons:
        comparisons_by_metric[str(comparison.get("metric_id") or "")].append(comparison)
    for mid in derived_ids:
        definition = all_defs[mid]
        periods = metric_periods.get(mid, {})
        compared = sum(int(stats.get("compared") or 0) for stats in periods.values())
        matched = sum(int(stats.get("matched") or 0) for stats in periods.values())
        metric_comparisons = comparisons_by_metric.get(mid, [])
        exact_count = sum(1 for item in metric_comparisons if item.get("exact_match") is True)
        mismatch_count = sum(1 for item in metric_comparisons if item.get("matched") is False)
        rule_rows = sum(1 for item in metric_comparisons if item.get("status") == "rule not published")
        within_only = sum(
            1 for item in metric_comparisons
            if item.get("matched") is True and item.get("exact_match") is not True
        )
        diffs = [
            float(stats["max_abs_diff"])
            for stats in periods.values()
            if stats.get("max_abs_diff") is not None
        ]
        untried = sorted(published_by_metric.get(mid, set()) - set(periods))
        notes: list[str] = []
        for gap in derivation_gaps:
            if gap.get("metric_id") == mid or mid in (gap.get("metric_ids") or []):
                notes.append(str(gap.get("reason") or gap.get("gap") or ""))
        if untried:
            notes.append(
                "Published NOF quarter(s) not compared because the input snapshot "
                "does not cover that reporting period: " + ", ".join(untried)
            )
        if mid not in derived_ids_success:
            verification = (
                "published_flag_no_base_data"
                if mid in PUBLISHED_FLAGS_NO_BASE_DATA
                else "not_built"
            )
        elif mismatch_count > 0:
            verification = "mismatch"
        elif compared and exact_count == compared:
            verification = "exact"
        elif compared:
            verification = "within_tolerance"
        elif rule_rows > 0:
            verification = "rule not published"
        else:
            verification = "derived_no_comparison"
        metric_stats[mid] = {
            "metric_id": mid,
            "description": str(definitions.get(mid, {}).get("Description", "")),
            "status": (
                "derived"
                if mid in derived_ids_success
                else (
                    "published_flag_no_base_data"
                    if mid in PUBLISHED_FLAGS_NO_BASE_DATA
                    else "unverified_not_built"
                )
            ),
            "verification": verification,
            "formula": definition["formula"],
            "numerator": definition["numerator"],
            "denominator": definition["denominator"],
            "period_mapping": definition["period_mapping"],
            "rule_source_url": definition.get("rule_source_url", ""),
            "units": definition["unit"],
            "source_dataset": definition["source_dataset"],
            "source_dataset_name": definition["source_dataset_name"],
            "tolerance": definition["tolerance"],
            "tolerance_note": definition["tolerance_note"],
            "periods": periods,
            "published_quarters_available": sorted(published_by_metric.get(mid, set())),
            "not_compared_quarters": untried,
            "published_rows": sum(int(stats.get("published_rows") or 0) for stats in periods.values()),
            "derived_rows": sum(int(stats.get("derived_rows") or 0) for stats in periods.values()),
            "compared": compared,
            "matched": matched,
            "exact_matches": exact_count,
            "within_tolerance_only": within_only,
            "mismatches": mismatch_count,
            "rule_not_published_rows": rule_rows,
            "legacy_rule_unverified": bool(rule_rows),
            "match_rate": (matched / compared) if compared else None,
            "max_abs_diff": max(diffs) if diffs else None,
            "mismatch_details": [
                {
                    "quarter": item.get("quarter"),
                    "trust_code": item.get("trust_code"),
                    "published_value": item.get("published_value"),
                    "derived_value": item.get("derived_value"),
                    "abs_diff": item.get("abs_diff"),
                    "tolerance": item.get("tolerance"),
                }
                for item in metric_comparisons
                if item.get("matched") is False
            ],
            "definitional_gaps": notes,
        }
        if metric_stats[mid]["status"] == "unverified_not_built" and not metric_stats[mid]["definitional_gaps"]:
            metric_stats[mid]["definitional_gaps"] = [_metric_reason(mid)]
        if mid == "OF0102" and mid in derived_ids_success:
            notes.append(
                "OF0102 uses the trust-level 2025 Overall Experience export from the public "
                "NETS Power BI report (report refreshed 2026-04-23; exported 2026-12-19; "
                f"CSV SHA-256 recorded). Comparisons: {compared} compared, {exact_count} exact."
            )
        elif mid in ("OF1035", "OF1069") and mid in derived_ids_success:
            label = "Community Mental Health Survey" if mid == "OF1035" else "Adult Inpatient Survey"
            alias_note = (
                " OF1035 uses the published North London merger alias G6V2S -> TAF/RRP "
                "(both predecessor bands 4 -> score 2) for the 2024 survey."
                if mid == "OF1035" else ""
            )
            notes.append(
                f"{mid} uses CQC {label} trust benchmark ODS files and the published CQC "
                "band -> NOF 1-4 mapping." + alias_note
                + f" Comparisons: {compared} compared, {exact_count} exact."
            )
        elif mid == "OF1080" and mid in derived_ids_success:
            notes.append(
                "OF1080 uses the published individual NOF scores OF1079 and OF1081 with "
                "the public 2025/26 4x4 combined finance grid (scoring code and technical "
                f"specification image). Comparisons: {compared} compared, {exact_count} exact."
            )
        elif mid in ("OF5000", "OF5005", "OF5200") and mid in derived_ids_success:
            notes.append(
                f"{mid} uses the published unadjusted segment "
                + ("OF5003" if mid != "OF5200" else "OF5203")
                + " and published supplied flag rows from the NOF trust CSV ("
                + ("OF5004" if mid == "OF5000" else "OF5007" if mid == "OF5005" else "OF5204")
                + f"). Comparisons: {compared} compared, {exact_count} exact."
            )
        if rule_rows > 0 and mid.startswith("OF2"):
            notes.append(
                "2026/27 per-metric scoring rule is not published. The legacy 2025/26 "
                "technical annex rule was applied; the derived value is labelled "
                "UNVERIFIED and comparisons are marked 'rule not published', not counted "
                "as mismatches. 2025/26 comparisons are unchanged."
            )
        elif rule_rows > 0:
            notes.append(
                "Comparison rows for a 2026/27 scoring rule that is not published are "
                "marked 'rule not published' and the legacy-rule values are unverified."
            )
        if mid == "OF0096" and mid in derived_ids_success:
            notes.append(
                "DQMI is derived from the monthly DQMI-103 (April 2026) and DQMI-106 "
                "(July 2026) CSVs downloaded through a real browser navigation because "
                "plain HTTP gets HTTP 403 from Cloudflare. Provider DQMI = mean of "
                "standard data item scores (dataset score weighted by Standard Item=1 "
                "row count) * row-weighted coverage factor. Q1/Q2 2026/27 published rows "
                "match except Q1 RMY: published 96.5 vs derived 59.6. The official DQMI "
                "methodology keeps zero-coverage providers (score = mean data item scores "
                "* coverage; DQMI-103 gives RMY 59.6), while published NOF 96.5 equals the "
                "weighted mean of covered IAPT/MHSDS items only, omitting RMY's "
                "zero-coverage OP dataset. Kept as a real coverage/methodology finding."
            )
        elif mid == "OF0086" and mid in derived_ids_success:
            notes.append(
                "OF0086 uses the provider overall NCCI Total from the MFF-adjusted NCCI "
                "by Mapping Pot workbooks (2024/25, 2025/26) and, because no 2023/24 NCCI "
                "ZIP was published, the 2023/24 MFF-adjusted organisation-level source "
                "data part 2 CSV summed by provider. G6V2S maps to predecessor RRP in "
                "2023/24, TAF in 2024/25 and direct G6V2S in 2025/26. All six quarters "
                "are built; remaining mismatches are kept as findings, including "
                "2026/27 Q1 G6V2S (published 88.0 vs TAF-derived 87.5182) and the "
                "2026/27 Q1 source-vintage differences."
            )
        if mid == "OF0082" and mid in derived_ids_success:
            notes.append(
                "Monthly sickness absence rate CSVs for all 12 months of 2025 are "
                "held from the published NHS England monthly releases, so all four "
                "2025/26 quarters and both 2026/27 quarters build. Differences from "
                "published NOF values (up to about 0.05 percentage points in some "
                "2025/26 quarters) are kept as source/vintage findings, not tuned; "
                "2025/26 Q1 and Q4 match all published rows, while Q2/Q3 have partial "
                "mismatches."
            )
        if mid == "OF0041" and mid in derived_ids_success:
            notes.append(
                "OF0041 is derived from the published MHSDS annual/quarterly provider "
                "files using the NOF definition; residual differences (about 207 rows) "
                "are kept as real MHSDS rounding/source-vintage findings, not tuned."
            )
        if mid in ("OF0077", "OF0081") and mid in derived_ids_success:
            notes.append(
                "OF0077 uses Table 10 provider rows from the revised monthly "
                "Intermediate Care workbooks; OF0081 uses the YTD variance-to-plan "
                "percentage from the 2026/27 Q1/Q2 financial performance workbooks. "
                "Residual mismatches in each (about 55 rows per quarter for OF0077, "
                "and the 2025/26 quarters not built for OF0081) are kept as findings; "
                "2025/26 finance reports are HTML-only with one-decimal variance "
                "percentages and no downloadable workbook."
            )
        if re.match(r"^OF(?:4|5)\d{3}$", mid) and mid in derived_ids_success:
            notes.append(
                "Summary values use the published individual NOF metric scores as "
                "inputs with the published 2025/26 scoring-code formulas or 2026/27 "
                "methodology-manual formulas; the published summary value is never an "
                "input. 2026/27 component membership/exclusions were validated against "
                "the published component rows because the 2026/27 technical annex is "
                "unpublished. Residual segment-boundary mismatches (about 40 rows) are "
                "kept as findings."
            )
        if mid == "OF0094" and mid in derived_ids_success:
            notes.append(
                "Public UKCRD trust-level HTML tables report whole-percent values for "
                "studies completing set-up within 90 days (report date "
                + next((str(s.get("html_report_date") or "") for s in periods.values() if s.get("html_report_date")), "")
                + "); rows with 0 studies and displayed '-' are taken as 0%. Parsed "
                "trust rows cover all 168 Q1 and 176 Q2 published trusts. NOF published "
                "values use NIHR portfolio studies recruiting the first participant within "
                "90 days (different data cut/definition), so differences above the 0.5 "
                "whole-percent display tolerance are kept as real source/definition "
                "differences, not forced to match."
            )
        elif mid == "OF0120" and mid in derived_ids_success:
            notes.append(
                "Staff standards score uses the published six-standard question list and "
                "BME responses for tackling racism. BME Q16a is not published in the "
                "benchmark (all-staff Q16a used as proxy) and the detailed scoring method "
                "is not fully public, so small differences are kept as findings, not tuned."
            )
        if mid in ("OF0047", "OF0061", "OF0084") and mid in derived_ids_success:
            notes.append(
                "2025 benchmark values match the published NOF rows exactly; 2024 benchmark "
                "v2 values differ for some trusts (up to about 0.03) from the published 2024 "
                "NOF values, likely a benchmark revision/vintage difference. Differences are "
                "reported as mismatches, not tuned."
            )
        if mid in ("OF0047", "OF0061", "OF0084", "OF0120") and mid in derived_ids_success:
            nss_missing = sum(int(s.get("missing_input_trusts") or 0) for s in periods.values())
            if nss_missing:
                notes.append(
                    f"{nss_missing} published trust rows were not built because the trust "
                    "is absent from the benchmark workbook (R1F in 2025; 10 published trusts "
                    "in the 2024 benchmark v2, including new trust G6V2S). They are counted "
                    "as missing input rows, not mismatches."
                )
        if metric_stats[mid]["verification"] == "mismatch":
            if mid in SCORE_RULES:
                if mid.startswith("OF2"):
                    notes.append(
                        "Mismatch is a real finding: the 2025/26 technical annex rule was "
                        "applied because the 2026/27 per-metric scoring model/threshold is "
                        "not published in the 2026/27 manual; published 2026/27 scores differ "
                        "for this metric (or the unrounded source values/ties differ)."
                    )
                else:
                    notes.append(
                        "Mismatch is a real finding: the score was derived from published 2dp "
                        "raw measure values; most differences are 0.02-0.08 with a few "
                        "threshold-boundary differences of 1.0, consistent with published "
                        "scores using unrounded source values, tie handling or a changed threshold."
                    )
            elif mid in ("OF0003", "OF0023"):
                notes.append(
                    "RL1 Q1 2026/27 mismatch was fixed by excluding the NONC commissioner "
                    "row: published 65.05% vs derived 65.045% for OF0023 and 1.46% for OF0003. "
                    "Residual rows are reported in comparison.csv; RHQ Dec-25 has no public "
                    "submission and is counted as a missing input rather than a mismatch."
                )
            elif mid == "OF0011":
                notes.append(
                    "Mismatch is a real finding: Q1 2026/27 matches for every compared trust; "
                    "five Q2 2026/27 trusts differ by up to 0.096 percentage points (RFF "
                    "published 73.94 vs derived 74.04), likely a published source revision "
                    "difference; kept in comparison.csv."
                )

    gap_reason_by_metric: dict[str, str] = {}
    for gap in derivation_gaps:
        gmid = str(gap.get("metric_id") or "")
        greason = str(gap.get("missing") or gap.get("reason") or gap.get("gap") or "")
        if gmid and greason:
            gap_reason_by_metric.setdefault(gmid, greason)


    # Published Metric_ID registry (all definitions observed in the NOF CSVs).
    published_registry: list[dict[str, object]] = []
    for mid in sorted(definitions):
        defn = definitions[mid]
        if mid in metric_stats and metric_stats[mid]["status"] == "derived":
            stats = metric_stats[mid]
            published_registry.append(
                {
                    "metric_id": mid,
                    "description": defn.get("Description", ""),
                    "domain": defn.get("Domain", ""),
                    "sub_domain": defn.get("Sub-domain", ""),
                    "units": defn.get("Units", ""),
                    "status": "derived",
                    "verification": stats["verification"],
                    "formula": stats["formula"],
                    "numerator": stats["numerator"],
                    "denominator": stats["denominator"],
                    "period_mapping": stats["period_mapping"],
                    "rule_source_url": stats.get("rule_source_url", ""),
                    "source_dataset": stats["source_dataset"],
                    "periods": stats["periods"],
                    "compared": stats["compared"],
                    "matched": stats["matched"],
                    "exact_matches": stats["exact_matches"],
                    "within_tolerance_only": stats["within_tolerance_only"],
                    "mismatches": stats["mismatches"],
                    "rule_not_published_rows": stats.get("rule_not_published_rows", 0),
                    "legacy_rule_unverified": stats.get("legacy_rule_unverified", False),
                    "match_rate": stats["match_rate"],
                    "max_abs_diff": stats["max_abs_diff"],
                    "mismatch_details": stats["mismatch_details"][:50],
                    "definitional_gaps": stats["definitional_gaps"],
                }
            )
            continue
        reason = (
            metric_stats[mid]["definitional_gaps"][0]
            if mid in metric_stats and metric_stats[mid]["definitional_gaps"]
            else gap_reason_by_metric.get(mid) or _metric_reason(mid)
        )
        item_status = (
            metric_stats[mid]["status"]
            if mid in metric_stats
            else (
                "published_flag_no_base_data"
                if mid in PUBLISHED_FLAGS_NO_BASE_DATA
                else "unverified_not_built"
            )
        )
        if item_status == "published_flag_no_base_data":
            reason = PUBLISHED_FLAGS_NO_BASE_DATA[mid]
        published_registry.append(
            {
                "metric_id": mid,
                "description": defn.get("Description", ""),
                "domain": defn.get("Domain", ""),
                "sub_domain": defn.get("Sub-domain", ""),
                "units": defn.get("Units", ""),
                "status": item_status,
                "status_label": (
                    "Published flag, no base data"
                    if item_status == "published_flag_no_base_data"
                    else ""
                ),
                "reason": reason,
            }
        )
    registry_by_id = {item["metric_id"]: item for item in published_registry}

    # Atlas 86 measure registry.
    atlas_measures: list[dict[str, object]] = []
    for key, label, domain, applies_to, axis in ATLAS_NOF_METRICS:
        metric_ids = ATLAS_METRIC_MAP.get(key, [])
        derived_any = any(
            registry_by_id.get(mid, {}).get("status") == "derived" for mid in metric_ids
        )
        if derived_any:
            stats = next(
                metric_stats[mid] for mid in metric_ids if metric_stats.get(mid, {}).get("status") == "derived"
            )
            atlas_measures.append(
                {
                    "key": key,
                    "id": f"nof.{key}",
                    "label": label,
                    "domain": domain,
                    "applies_to": applies_to,
                    "axis": axis,
                    "metric_ids": metric_ids,
                    "status": "derived",
                    "formula": stats["formula"],
                    "period_mapping": stats["period_mapping"],
                    "match_rate": stats["match_rate"],
                }
            )
            continue
        if not metric_ids:
            if applies_to == "ICB":
                reason = ICB_REASON
            else:
                reason = ATLAS_NO_METRIC_REASONS.get(
                    key,
                    "No published trust-level NOF CSV Metric_ID in the downloaded "
                    "quarters, and the required input dataset/definition is not "
                    "held by the pipeline.",
                )
        else:
            reason = str(registry_by_id.get(metric_ids[0], {}).get("reason") or _metric_reason(metric_ids[0]))
        atlas_measures.append(
            {
                "key": key,
                "id": f"nof.{key}",
                "label": label,
                "domain": domain,
                "applies_to": applies_to,
                "axis": axis,
                "metric_ids": metric_ids,
                "status": "unverified_not_built",
                "reason": reason,
            }
        )

    unverified_published = [
        {
            "metric_id": item["metric_id"],
            "description": item.get("description", ""),
            "domain": item.get("domain", ""),
            "sub_domain": item.get("sub_domain", ""),
            "units": item.get("units", ""),
            "reason": item.get("reason", ""),
        }
        for item in published_registry
        if item["status"] == "unverified_not_built"
    ]
    published_flags_no_base_data = [
        {
            "metric_id": item["metric_id"],
            "description": item.get("description", ""),
            "domain": item.get("domain", ""),
            "sub_domain": item.get("sub_domain", ""),
            "units": item.get("units", ""),
            "status": "published_flag_no_base_data",
            "status_label": "Published flag, no base data",
            "reason": item.get("reason", ""),
        }
        for item in published_registry
        if item["status"] == "published_flag_no_base_data"
    ]
    unverified_atlas = [
        {
            "key": item["key"],
            "id": item["id"],
            "label": item["label"],
            "domain": item["domain"],
            "applies_to": item["applies_to"],
            "metric_ids": item["metric_ids"],
            "reason": item["reason"],
        }
        for item in atlas_measures
        if item["status"] != "derived"
    ]
    legacy_rule_unverified = [
        {
            "metric_id": item["metric_id"],
            "description": item.get("description", ""),
            "domain": item.get("domain", ""),
            "sub_domain": item.get("sub_domain", ""),
            "units": item.get("units", ""),
            "status": "unverified_legacy_rule",
            "legacy_rule_value": "unverified",
            "rule_status": "rule not published",
            "rule_not_published_rows": item.get("rule_not_published_rows", 0),
            "reason": (
                "2026/27 per-metric scoring rule is not published; the derived value "
                "uses the legacy 2025/26 technical annex rule and is unverified."
            ),
        }
        for item in published_registry
        if item.get("status") == "derived" and item.get("verification") == "rule not published"
    ]

    derived_path = nof_dir / "derived.parquet"
    comparison_path = nof_dir / "comparison.csv"
    registry_path = nof_dir / "derivation_registry.json"
    unverified_path = nof_dir / "unverified_metrics.json"
    unverified_summary_path = nof_dir / "unverified_summary_derivations.json"
    unverified_summary_path.write_text(
        json.dumps(unverified_summaries, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    _write_derived_parquet(all_derived, derived_path)
    _write_comparison_csv(all_comparisons, comparison_path)

    compared_total = sum(1 for row in all_comparisons if row.get("matched") in (True, False))
    matched_total = sum(1 for row in all_comparisons if row.get("matched") is True)
    exact_total = sum(1 for row in all_comparisons if row.get("exact_match") is True)
    mismatch_total = sum(1 for row in all_comparisons if row.get("matched") is False)
    rule_total = sum(1 for row in all_comparisons if row.get("status") == "rule not published")
    max_diff_values = [
        float(row["abs_diff"])
        for row in all_comparisons
        if row.get("status") != "rule not published" and row.get("abs_diff") not in ("", None)
    ]
    mismatch_metric_ids = sorted({
        str(row.get("metric_id") or "")
        for row in all_comparisons
        if row.get("matched") is False
    })
    rule_metric_ids = sorted({
        str(row.get("metric_id") or "")
        for row in all_comparisons
        if row.get("status") == "rule not published"
    })
    summary = {
        "status": "ok" if all_derived else "unverified_not_built",
        "derived_metrics": derived_ids_success,
        "derived_metric_count": len(derived_ids_success),
        "verified_metric_count": sum(
            1 for item in metric_stats.values()
            if item["status"] == "derived" and item["verification"] in ("exact", "within_tolerance")
        ),
        "mismatch_metric_count": sum(
            1 for item in metric_stats.values()
            if item["status"] == "derived" and item["verification"] == "mismatch"
        ),
        "derived_rows": len(all_derived),
        "derivation_attempted_metrics": derived_ids,
        "comparison_rows": len(all_comparisons),
        "compared": compared_total,
        "matched": matched_total,
        "exact_matches": exact_total,
        "within_tolerance_only": matched_total - exact_total,
        "mismatches": mismatch_total,
        "mismatch_metric_ids": mismatch_metric_ids,
        "rule_not_published_rows": rule_total,
        "rule_not_published_metric_ids": rule_metric_ids,
        "rule_not_published_metric_count": len(rule_metric_ids),
        "legacy_rule_unverified_metric_count": len(legacy_rule_unverified),
        "match_rate": (matched_total / compared_total) if compared_total else None,
        "exact_match_rate": (exact_total / compared_total) if compared_total else None,
        "max_abs_diff": max(max_diff_values) if max_diff_values else None,
        "published_metric_ids_total": len(publication_metric := published_registry),
        "published_metric_ids_derived": sum(1 for item in publication_metric if item["status"] == "derived"),
        "published_metric_ids_verified": sum(
            1 for item in publication_metric
            if item["status"] == "derived" and item.get("verification") in ("exact", "within_tolerance")
        ),
        "published_metric_ids_mismatch": sum(
            1 for item in publication_metric
            if item["status"] == "derived" and item.get("verification") == "mismatch"
        ),
        "published_metric_ids_rule_not_published": sum(
            1 for item in publication_metric
            if item["status"] == "derived" and item.get("verification") == "rule not published"
        ),
        "published_metric_ids_unverified": len(unverified_published),
        "published_metric_ids_published_flag_no_base_data": len(published_flags_no_base_data),
        "published_metric_ids_published_flag_no_base_data_ids": [
            item["metric_id"] for item in published_flags_no_base_data
        ],
        "atlas_measures_total": len(atlas_measures),
        "atlas_measures_derived": sum(1 for item in atlas_measures if item["status"] == "derived"),
        "atlas_measures_unverified": len(unverified_atlas),
        "unverified_mean_summary_metrics": unverified_summaries["metric_count"],
        "unverified_mean_summary_label": unverified_summaries["label"],
        "method_manual_url": METHOD_MANUAL_URL,
        "derived_source": DERIVED_SOURCE,
        "published_source": NOF_SOURCE,
        "files": {
            "derived": "nof/derived.parquet",
            "comparison": "nof/comparison.csv",
            "registry": "nof/derivation_registry.json",
            "unverified": "nof/unverified_metrics.json",
            "unverified_summaries": "nof/unverified_summary_derivations.json",
        },
        "notes": [
            "Derived rows use source='nhs-oversight-framework-derived' and are kept separate from published NOF tidy rows under source='nhs-oversight-framework'.",
            "Only same-trust, same-period comparisons are counted; no value is invented, fitted or calibrated.",
            "exact_matches means derived rounded to the published precision equals published; within_tolerance_only means abs diff <= tolerance but not exact; mismatches are kept as real findings. rule_not_published rows are 2026/27 score metrics whose per-metric scoring rule is not published; legacy-rule values are unverified and excluded from mismatches.",
            "NOF derivation is manual-only (derive_nof) and is not run by scheduled workflows. RTT originals are downloaded to the cache with SHA-256 verified against raw/index.json; cancer waits use monthly combined tidy rows for the three months of each quarter.",
        ],
    }
    registry = {
        "generated_at": utc_now(),
        "method_manual_url": METHOD_MANUAL_URL,
        "published_source": NOF_SOURCE,
        "derived_source": DERIVED_SOURCE,
        "summary": summary,
        "derived_metrics": metric_stats,
        "published_metric_ids": published_registry,
        "atlas_measures": atlas_measures,
        "unverified_not_built": {
            "published_metric_ids": unverified_published,
            "atlas_measures": unverified_atlas,
        },
        "published_flags_no_base_data": {
            "label": "Published flag, no base data",
            "metrics": published_flags_no_base_data,
        },
        "derivation_gaps": derivation_gaps,
        "rule_not_published": {
            "label": "UNVERIFIED LEGACY-RULE VALUES - 2026/27 SCORING RULE NOT PUBLISHED",
            "metrics": legacy_rule_unverified,
        },
        "unverified_summary_derivations": {
            "label": unverified_summaries["label"],
            "caveat": unverified_summaries["caveat"],
            "file": "nof/unverified_summary_derivations.json",
            "metric_count": unverified_summaries["metric_count"],
        },
    }
    registry_path.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")
    unverified_path.write_text(
        json.dumps(
            {
                "generated_at": registry["generated_at"],
                "method_manual_url": METHOD_MANUAL_URL,
                "published_metric_ids": unverified_published,
                "atlas_measures": unverified_atlas,
                "published_flags_no_base_data": published_flags_no_base_data,
                "published_flags_no_base_data_note": (
                    "These three metrics are published supplied flag columns in the NOF "
                    "trust CSV with no public trust-level base finance data. They are "
                    "recorded as 'Published flag, no base data', not as not built."
                ),
                "rule_not_published_metrics": legacy_rule_unverified,
                "rule_not_published_note": (
                    "These derived score values use the legacy 2025/26 technical annex "
                    "scoring rule because the 2026/27 per-metric scoring rule is not "
                    "published. They are labelled unverified and their comparison rows "
                    "have status 'rule not published', not mismatch."
                ),
                "unverified_mean_summary_derivations": {
                    "label": unverified_summaries["label"],
                    "caveat": unverified_summaries["caveat"],
                    "file": "nof/unverified_summary_derivations.json",
                    "metric_count": unverified_summaries["metric_count"],
                },
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return {"summary": summary, "registry": registry}
