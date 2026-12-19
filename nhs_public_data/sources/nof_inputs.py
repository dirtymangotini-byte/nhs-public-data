"""Curated public inputs for NOF measures that were missing from the pipeline.

Each entry points at the original public publisher, not a vendor copy.  The
source is deliberately small and explicit: it adds the high-priority NOF gap
inputs without pretending to cover every table in the Facts and Dimensions
catalogue.
"""

from __future__ import annotations

from ..core import Collector
from ..periods import parse_period

SOURCE = "nof-inputs"
AREA = "nof-inputs"

_SICKNESS_2025_MONTHS: tuple[tuple[str, str, str], ...] = (
    ("01", "January", "https://files.digital.nhs.uk/1D/A53C43/NHS%20Sickness%20Absence%20rates%20CSV%2C%20January%202025.csv"),
    ("02", "February", "https://files.digital.nhs.uk/29/DECFCE/NHS%20Sickness%20Absence%20rates%20CSV%2C%20February%202025.csv"),
    ("03", "March", "https://files.digital.nhs.uk/77/67AF66/NHS%20Sickness%20Absence%20rates%20CSV%2C%20March%202025.csv"),
    ("04", "April", "https://files.digital.nhs.uk/01/5A3555/NHS%20Sickness%20Absence%20rates%20CSV%2C%20April%202025.csv"),
    ("05", "May", "https://files.digital.nhs.uk/06/ED35F9/NHS%20Sickness%20Absence%20rates%20CSV%2C%20May%202025.csv"),
    ("06", "June", "https://files.digital.nhs.uk/93/EBC202/NHS%20Sickness%20Absence%20rates%20CSV%2C%20June%202025.csv"),
    ("07", "July", "https://files.digital.nhs.uk/0F/F6470F/NHS%20Sickness%20Absence%20rates%20CSV%2C%20July%202025.csv"),
    ("08", "August", "https://files.digital.nhs.uk/00/1A4A1F/NHS%20Sickness%20Absence%20rates%20CSV%2C%20August%202025.csv"),
    ("09", "September", "https://files.digital.nhs.uk/F8/1BB833/NHS%20Sickness%20Absence%20rates%20CSV%2C%20September%202025.csv"),
    ("10", "October", "https://files.digital.nhs.uk/34/43BD21/NHS%20Sickness%20Absence%20rates%20CSV%2C%20October%202025.csv"),
    ("11", "November", "https://files.digital.nhs.uk/70/89F714/NHS%20Sickness%20Absence%20rates%20CSV%2C%20November%202025.csv"),
    ("12", "December", "https://files.digital.nhs.uk/0F/AF7771/NHS%20Sickness%20Absence%20rates%20CSV%2C%20December%202025.csv"),
)

CURATED_FILES: tuple[dict[str, str], ...] = (
    {
        "dataset": "nhs-staff-survey-benchmark-2021-2025",
        "title": "NHS Staff Survey benchmark report Excel data 2021-2025",
        "url": "https://nhsstaffsurveys.com/static/be505cf2e70c080aa35d34279f68e3f2/NSS-Benchmark-report-excel-data-for-2021-2025-v2.xlsx",
        "period": "2025",
        "nof_metrics": "OF0047, OF0061, OF0084, OF0120",
    },
    {
        "dataset": "nhs-staff-survey-2025-local-data",
        "title": "NHS Staff Survey 2025 local dashboard data (CSV zip)",
        "url": "https://nhsstaffsurveys.com/static/305912560d76c82103edb7111251805f/2025_Local_data_files_v1.zip",
        "period": "2025",
        "nof_metrics": "OF0047, OF0061, OF0084, OF0120",
    },
    {
        "dataset": "nhs-staff-survey-2025-detailed-spreadsheets",
        "title": "NHS Staff Survey 2025 detailed spreadsheets (zip)",
        "url": "https://nhsstaffsurveys.com/static/98d750b25a18cce79ff98383f0d6d1d4/NSS25-Detailed-spreadsheets.zip",
        "period": "2025",
        "nof_metrics": "OF0047, OF0061, OF0084, OF0120",
    },
    {
        "dataset": "nhs-sickness-absence-rates-january-2026",
        "title": "NHS Sickness Absence Rates, January 2026",
        "url": "https://files.digital.nhs.uk/2B/0D8B9F/NHS%20Sickness%20Absence%20rates%20CSV%2C%20January%202026.csv",
        "period": "2026-01",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-rates-february-2026",
        "title": "NHS Sickness Absence Rates, February 2026",
        "url": "https://files.digital.nhs.uk/55/DAC81B/NHS%20Sickness%20Absence%20rates%20CSV%2C%20February%202026.csv",
        "period": "2026-02",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-rates-march-2026",
        "title": "NHS Sickness Absence Rates, March 2026",
        "url": "https://files.digital.nhs.uk/BE/026860/NHS%20Sickness%20Absence%20rates%20CSV%2C%20March%202026.csv",
        "period": "2026-03",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-by-reason-staff-group-organisation-march-2026",
        "title": "NHS Sickness Absence by reason, staff group and organisation, March 2026",
        "url": "https://files.digital.nhs.uk/2D/9F9146/NHS%20Sickness%20Absence%20by%20reason%2C%20staff%20group%20and%20organisation%20CSV%2C%20March%202026.csv",
        "period": "2026-03",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-rates-april-2026",
        "title": "NHS Sickness Absence Rates, April 2026",
        "url": "https://files.digital.nhs.uk/93/908F94/NHS%20Sickness%20Absence%20rates%20CSV%2C%20April%202026.csv",
        "period": "2026-04",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-rates-may-2026",
        "title": "NHS Sickness Absence Rates, May 2026",
        "url": "https://files.digital.nhs.uk/E5/F34FC4/NHS%20Sickness%20Absence%20rates%20CSV%2C%20May%202026.csv",
        "period": "2026-05",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-rates-june-2026",
        "title": "NHS Sickness Absence Rates, June 2026",
        "url": "https://files.digital.nhs.uk/EB/613C34/NHS%20Sickness%20Absence%20rates%20CSV%2C%20June%202026.csv",
        "period": "2026-06",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-by-reason-staff-group-organisation-june-2026",
        "title": "NHS Sickness Absence by reason, staff group and organisation, June 2026",
        "url": "https://files.digital.nhs.uk/10/8BE61E/NHS%20Sickness%20Absence%20by%20reason%2C%20staff%20group%20and%20organisation%20CSV%2C%20June%202026.csv",
        "period": "2026-06",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-rates-july-2026",
        "title": "NHS Sickness Absence Rates, July 2026",
        "url": "https://files.digital.nhs.uk/E1/B48B72/NHS%20Sickness%20Absence%20rates%20CSV%2C%20July%202026.csv",
        "period": "2026-07",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "nhs-sickness-absence-by-reason-staff-group-organisation-july-2026",
        "title": "NHS Sickness Absence by reason, staff group and organisation, July 2026",
        "url": "https://files.digital.nhs.uk/30/8BBE44/NHS%20Sickness%20Absence%20by%20reason%2C%20staff%20group%20and%20organisation%20CSV%2C%20July%202026.csv",
        "period": "2026-07",
        "nof_metrics": "OF0082",
    },
    {
        "dataset": "data-quality-maturity-index-april-2026",
        "title": "Data Quality Maturity Index, DQMI-103 April 2026 CSV",
        "url": "https://digital.nhs.uk/binaries/content/assets/website-assets/data-and-information/data-tools-and-services/data-services/data-quality/dqmi-2026/july/dqmi_103_csv-v1.csv",
        "period": "2026-04",
        "nof_metrics": "OF0096",
        "fetch_method": "browser",
    },
    {
        "dataset": "data-quality-maturity-index-july-2026",
        "title": "Data Quality Maturity Index, DQMI-106 July 2026 CSV",
        "url": "https://digital.nhs.uk/binaries/content/assets/website-assets/data-and-information/data-tools-and-services/data-services/data-quality/dqmi-2026/november/dqmi_106_csv-v1.csv",
        "period": "2026-07",
        "nof_metrics": "OF0096",
        "fetch_method": "browser",
    },
    {
        "dataset": "national-cost-collection-national-schedule-2024-25",
        "title": "2024/25 National Cost Collection National Schedule of NHS Costs",
        "url": "https://england.nhs.uk/wp-content/uploads/2025/11/NCC_National-Schedule_2024_25.zip",
        "period": "2024-25",
        "nof_metrics": "OF0086",
    },
    {
        "dataset": "national-cost-collection-national-schedule-2025-26",
        "title": "2025/26 National Cost Collection National Schedule of NHS Costs",
        "url": "https://england.nhs.uk/wp-content/uploads/2026/10/NCC_FY2025-26_National_Schedule.zip",
        "period": "2025-26",
        "nof_metrics": "OF0086",
    },
    {
        "dataset": "national-cost-collection-ncci-2024-25",
        "title": "2024/25 National Cost Collection Index (NCCI) trust-level file",
        "url": "https://www.england.nhs.uk/wp-content/uploads/2025/11/NCCI-2024_25.zip",
        "period": "2024-25",
        "nof_metrics": "OF0086",
    },
        {
        "dataset": "national-cost-collection-ncci-2025-26",
        "title": "2025/26 National Cost Collection Index (NCCI) trust-level file",
        "url": "https://www.england.nhs.uk/wp-content/uploads/2026/10/NCC_FY2025-26_NCCI.zip",
        "period": "2025-26",
        "nof_metrics": "OF0086",
    },
    {
        "dataset": "national-cost-collection-2023-24-organisation-source-data-2",
        "title": "2023/24 National Cost Collection organisation level source data 2 (MFF adjusted)",
        "url": "https://www.england.nhs.uk/wp-content/uploads/2023/04/Organisation_level_source_data_2_2324-v2.zip",
        "period": "2023-24",
        "nof_metrics": "OF0086",
    },
) + tuple(
    {
        "dataset": f"nhs-sickness-absence-rates-{name.lower()}-2025",
        "title": f"NHS Sickness Absence Rates, {name} 2025",
        "url": url,
        "period": f"2025-{month}",
        "nof_metrics": "OF0082",
    }
    for month, name, url in _SICKNESS_2025_MONTHS
)

def collect(collector: Collector) -> dict[str, object]:
    report: dict[str, object] = {
        "source": SOURCE,
        "status": "ok",
        "url": "https://www.england.nhs.uk/costing-in-the-nhs/national-cost-collection/",
        "method": "curated direct public downloads",
        "update_rhythm": "mixed (annual, monthly) - manual review, not used for scheduled NOF derivation",
        "license": "Open Government Licence v3.0 (OGL)",
        "rows": 0,
        "files": [],
        "notes": [
            "Curated high-priority NOF gap inputs from original public publishers. "
            "This is not a full collection of the Facts and Dimensions catalogue."
        ],
        "error": None,
    }
    rows = 0
    failed = 0
    for item in CURATED_FILES:
        if item.get("fetch_method") == "browser":
            # Cloudflare fronts the DQMI CSV URLs and returns HTTP 403 to plain
            # HTTP clients.  The manual browser download is held in the run
            # cache and data/raw/nof-inputs; collection must not fail on it.
            report["files"].append(  # type: ignore[union-attr]
                {
                    "source": SOURCE,
                    "area": AREA,
                    "dataset": item["dataset"],
                    "title": item["title"],
                    "url": item["url"],
                    "period_label": item["period"],
                    "status": "browser_only",
                    "rows": 0,
                    "nof_metrics": item["nof_metrics"],
                    "note": "Requires a real browser download; plain HTTP gets HTTP 403 from Cloudflare.",
                }
            )
            report["notes"].append(  # type: ignore[union-attr]
                f"{item['dataset']}: browser-only download recorded; plain HTTP skipped."
            )
            continue
        period = parse_period(item["period"])
        file_entry = collector.process_download(
            source=SOURCE,
            area=AREA,
            dataset=item["dataset"],
            period_label=item["period"],
            url=item["url"],
            period=period,
            area_url=report["url"],
        )
        file_entry["title"] = item["title"]
        file_entry["nof_metrics"] = item["nof_metrics"]
        report["files"].append(file_entry)  # type: ignore[union-attr]
        rows += int(file_entry.get("rows") or 0)
        if file_entry.get("status") == "failed":
            failed += 1
    report["rows"] = rows
    if failed and not rows:
        report["status"] = "failed"
    elif failed:
        report["status"] = "ok"
        report["notes"].append(f"{failed} curated file(s) failed; see files for details.")  # type: ignore[union-attr]
    return report
