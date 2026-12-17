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
import json
import re
from collections import defaultdict
from datetime import date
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
        "Input exists in nhs-england/rtt-waiting-times, but the snapshot holds "
        "only October 2026 while NOF Q2 2026/27 reports Sep-26 (and Q1 reports "
        "Jun-26), so no same-period comparison can be verified."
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
        "Input exists in nhs-england/cancer-waiting-times, but the snapshot "
        "holds September 2026 monthly rows while NOF reports Q2 26/27; values "
        "differ (e.g. R0A local Sep 80.22 vs published 80.43), so period and "
        "definition alignment are not verified."
    ),
    "OF0011": (
        "Input exists in nhs-england/cancer-waiting-times, but the snapshot "
        "holds September 2026 monthly rows while NOF reports Q2 26/27; the "
        "quarterly cohort/definition was not verified against published values."
    ),
    "OF0013": (
        "Input exists in nhs-england/ae-waiting-times-and-activity, but the "
        "provider activity snapshot is November 2026 while NOF Q2 2026/27 is "
        "Jul-Sep 2026. Period mismatch."
    ),
    "OF0014": (
        "Input exists in nhs-england/ae-waiting-times-and-activity, but the "
        "provider activity snapshot is November 2026 while NOF Q2 2026/27 is "
        "Jul-Sep 2026. Period mismatch."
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
        "Input exists in nhs-england/rtt-waiting-times, but the snapshot holds "
        "only October 2026 while NOF Q2 2026/27 reports Sep-26 (and Q1 reports "
        "Jun-26), so no same-period comparison can be verified."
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
    "OF0047": "NHS Staff Survey data are not collected by the pipeline.",
    "OF0060": "Inpatient tobacco treatment service data are not collected by the pipeline.",
    "OF0061": "NHS Staff Survey data are not collected by the pipeline.",
    "OF0077": (
        "Input exists in nhs-england/intermediate-care, but the snapshot is "
        "November 2026 monthly while NOF reports Q2 2026/27; the tidy table "
        "also lacks trust-level codes for the required numerator/denominator. "
        "Period and structure do not align."
    ),
    "OF0079": "Finance plan/surplus data are not collected by the pipeline.",
    "OF0081": "Finance plan variance data are not collected by the pipeline.",
    "OF0082": (
        "The NHS staff sickness absence publication is not collected; the NHS "
        "Workforce Statistics snapshot (September 2026) contains no sickness "
        "absence measures."
    ),
    "OF0084": "NHS Staff Survey data are not collected by the pipeline.",
    "OF0086": "National Cost Collection / relative cost data are not collected by the pipeline.",
    "OF0093": (
        "MHSDS length-of-stay cohort data are not held in the current local "
        "snapshot and the NOF adult acute/PICU definition is not exposed in the "
        "pipeline tables."
    ),
    "OF0094": "Clinical trials setup data are not collected by the pipeline.",
    "OF0095": (
        "MHSDS length-of-stay cohort data are not held in the current local "
        "snapshot and the NOF older adult definition is not exposed in the "
        "pipeline tables."
    ),
    "OF0096": "Data Quality Maturity Index data are not collected by the pipeline.",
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
    "OF0120": "NHS Staff Survey data are not collected by the pipeline.",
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
            "NOF Q1 2026/27 reporting date Jun-26 -> RTT June 2026; "
            "NOF Q2 2026/27 reporting date Sep-26 -> RTT September 2026"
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
            "NOF Q1 2026/27 reporting date Jun-26 -> RTT June 2026; "
            "NOF Q2 2026/27 reporting date Sep-26 -> RTT September 2026"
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
) -> dict[str, object]:
    diff = abs(derived_value - published_value)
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
        "matched": diff <= tolerance,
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
    return None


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
        "abs_diff", "tolerance", "matched", "source_dataset",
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
            "Legacy 2025/26 NOF score field, not a raw measure. Scores are NOF "
            "methodology outputs and are not rebuilt from pipeline inputs here."
        )
    if re.match(r"^OF(?:2\d{3}|4\d{3}|5\d{3})$", mid):
        return (
            "Published NOF score, segment or domain summary, not a raw measure. "
            "It is a methodology transform of published NOF values and is not "
            "derived from pipeline inputs here."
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


def derive_nof(out_dir: Path, cache_dir: Path | str | None = None) -> dict[str, object]:
    """Run the NOF derivation/comparison and write nof/ outputs."""
    out_dir = Path(out_dir)
    tidy_dir = out_dir / "tidy"
    nof_dir = out_dir / "nof"
    nof_dir.mkdir(parents=True, exist_ok=True)
    definitions = _load_definitions(out_dir, tidy_dir)
    derived_ids = list(DERIVED_DEFINITIONS)
    published_rows = _load_published_nof(tidy_dir, derived_ids)

    all_derived: list[dict[str, object]] = []
    all_comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    derivation_gaps: list[dict[str, object]] = []
    for fn, ids in (
        (lambda: _derive_community(out_dir, tidy_dir, definitions, published_rows), ["OF0001", "OF0005"]),
        (lambda: _derive_rtt(out_dir, tidy_dir, definitions, published_rows), ["OF0003", "OF0023"]),
        (lambda: _derive_mrsa(out_dir, definitions, published_rows, cache_dir), ["OF0020"]),
    ):
        rows, comps, periods, gaps = fn()
        all_derived.extend(rows)
        all_comparisons.extend(comps)
        for mid, stats in periods.items():
            metric_periods.setdefault(mid, {}).update(stats)
        derivation_gaps.extend(gaps)

    derived_ids_success = sorted(
        mid for mid in derived_ids if any(
            int(stats.get("derived_rows") or 0) > 0
            for stats in metric_periods.get(mid, {}).values()
        )
    )

    # Build per-metric derivation stats, including published periods not attempted.
    published_by_metric: dict[str, set[str]] = defaultdict(set)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid:
            published_by_metric[mid].add(str(row.get("period") or ""))
    metric_stats: dict[str, dict[str, object]] = {}
    for mid in derived_ids:
        definition = DERIVED_DEFINITIONS[mid]
        periods = metric_periods.get(mid, {})
        compared = sum(int(stats.get("compared") or 0) for stats in periods.values())
        matched = sum(int(stats.get("matched") or 0) for stats in periods.values())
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
        metric_stats[mid] = {
            "metric_id": mid,
            "description": str(definitions.get(mid, {}).get("Description", "")),
            "status": "derived" if mid in derived_ids_success else "unverified_not_built",
            "formula": definition["formula"],
            "numerator": definition["numerator"],
            "denominator": definition["denominator"],
            "period_mapping": definition["period_mapping"],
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
            "match_rate": (matched / compared) if compared else None,
            "max_abs_diff": max(diffs) if diffs else None,
            "definitional_gaps": notes,
        }
        if metric_stats[mid]["status"] == "unverified_not_built" and not metric_stats[mid]["definitional_gaps"]:
            metric_stats[mid]["definitional_gaps"] = [
                "Required input rows for the NOF reporting period were not available in this snapshot."
            ]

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
                    "formula": stats["formula"],
                    "numerator": stats["numerator"],
                    "denominator": stats["denominator"],
                    "period_mapping": stats["period_mapping"],
                    "source_dataset": stats["source_dataset"],
                    "periods": stats["periods"],
                    "compared": stats["compared"],
                    "matched": stats["matched"],
                    "match_rate": stats["match_rate"],
                    "definitional_gaps": stats["definitional_gaps"],
                }
            )
            continue
        reason = (
            metric_stats[mid]["definitional_gaps"][0]
            if mid in metric_stats and metric_stats[mid]["definitional_gaps"]
            else _metric_reason(mid)
        )
        published_registry.append(
            {
                "metric_id": mid,
                "description": defn.get("Description", ""),
                "domain": defn.get("Domain", ""),
                "sub_domain": defn.get("Sub-domain", ""),
                "units": defn.get("Units", ""),
                "status": "unverified_not_built",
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
        if item["status"] != "derived"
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

    derived_path = nof_dir / "derived.parquet"
    comparison_path = nof_dir / "comparison.csv"
    registry_path = nof_dir / "derivation_registry.json"
    unverified_path = nof_dir / "unverified_metrics.json"
    _write_derived_parquet(all_derived, derived_path)
    _write_comparison_csv(all_comparisons, comparison_path)

    compared_total = sum(1 for row in all_comparisons if row.get("matched") in (True, False))
    matched_total = sum(1 for row in all_comparisons if row.get("matched") is True)
    max_diff_values = [
        float(row["abs_diff"])
        for row in all_comparisons
        if row.get("abs_diff") not in ("", None)
    ]
    summary = {
        "status": "ok" if all_derived else "unverified_not_built",
        "derived_metrics": derived_ids_success,
        "derived_metric_count": len(derived_ids_success),
        "derived_rows": len(all_derived),
        "derivation_attempted_metrics": derived_ids,
        "comparison_rows": len(all_comparisons),
        "compared": compared_total,
        "matched": matched_total,
        "match_rate": (matched_total / compared_total) if compared_total else None,
        "max_abs_diff": max(max_diff_values) if max_diff_values else None,
        "published_metric_ids_total": len(publication_metric := published_registry),
        "published_metric_ids_derived": sum(1 for item in publication_metric if item["status"] == "derived"),
        "published_metric_ids_unverified": len(unverified_published),
        "atlas_measures_total": len(atlas_measures),
        "atlas_measures_derived": sum(1 for item in atlas_measures if item["status"] == "derived"),
        "atlas_measures_unverified": len(unverified_atlas),
        "method_manual_url": METHOD_MANUAL_URL,
        "derived_source": DERIVED_SOURCE,
        "published_source": NOF_SOURCE,
        "files": {
            "derived": "nof/derived.parquet",
            "comparison": "nof/comparison.csv",
            "registry": "nof/derivation_registry.json",
            "unverified": "nof/unverified_metrics.json",
        },
        "notes": [
            "Derived rows use source='nhs-oversight-framework-derived' and are kept separate from published NOF tidy rows under source='nhs-oversight-framework'.",
            "Only same-trust, same-period comparisons are counted in the match rate; no value is invented.",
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
        "derivation_gaps": derivation_gaps,
    }
    registry_path.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")
    unverified_path.write_text(
        json.dumps(
            {
                "generated_at": registry["generated_at"],
                "method_manual_url": METHOD_MANUAL_URL,
                "published_metric_ids": unverified_published,
                "atlas_measures": unverified_atlas,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return {"summary": summary, "registry": registry}
