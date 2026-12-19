import csv
import hashlib
import json
import zipfile
from pathlib import Path

import pyarrow.parquet as pq

from nhs_public_data.core import Collector, DatasetWriter, Options
from nhs_public_data.http import FileCache
from nhs_public_data.nof_derivation import (
    ATLAS_NOF_METRICS,
    _comparison_row,
    _dqmi_provider_score,
    _load_ncci_totals,
    _nss_staff_standards_score,
    _parse_clinical_trials_html,
    _sickness_quarter_months,
    derive_nof,
)
from nhs_public_data.periods import parse_period
from nhs_public_data.sources import nof


class FakeFetcher:
    def __init__(self, pages=None, archive=None, search=None, payloads=None):
        self.pages = pages or {}
        self.archive = archive or []
        self.search = search or []
        self.payloads = payloads or {}
        self.requests_made = 0
        self.download_calls = 0

    def get_json(self, url, params=None):
        self.requests_made += 1
        params = params or {}
        if url.endswith("/documents"):
            return self.archive
        if url.endswith("/search"):
            return self.search
        if url.endswith("/long-read"):
            slug = params.get("slug")
            return [self.pages[slug]] if slug in self.pages else []
        raise AssertionError(f"unexpected JSON request {url} {params}")

    def download(self, url, target, *, max_bytes=None):
        self.download_calls += 1
        payload = self.payloads[url]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        return {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
            "etag": '"v1"',
            "last_modified": None,
        }


TRUST_HEADER = (
    "Quarter,Region,Trust_type,Trust_subtype,Trust_code,Trust_name,Domain,Sub-domain,"
    "Metric_ID,Metric_description,Reporting_date,Units,Value,Median_value,Lower_quartile,"
    "Upper_quartile,Rank\n"
)
TRUST_NO_QUARTER_HEADER = (
    "Region,Trust_type,Trust_subtype,Trust_code,Trust_name,Domain,Sub-domain,"
    "Metric_ID,Metric_description,Reporting_date,Units,Value,Median_value,Lower_quartile,"
    "Upper_quartile,Rank\n"
)
LEAGUE_HEADER = (
    "Quarter,Region,Trust_type,Trust_subtype,Trust_code,Trust_name,Average_score,"
    "Likely_range_of_average_score,Segment,Trust_in_financial_deficit,Rank,"
    "Likely_range_of_rank\n"
)


def _trust_row(quarter: str, value: str, rank: str, *, with_quarter: bool = True) -> str:
    cells = [
        quarter,
        "North West",
        "Acute trust",
        "Acute - Teaching",
        "R0A",
        "Manchester University NHS Foundation Trust",
        "Access to services",
        "Elective care",
        "OF0001",
        "Percentage of cases where a patient is waiting less than 18 weeks for community treatment",
        "Sep-26",
        "%",
        value,
        "81.06",
        "",
        "",
        rank,
    ]
    if not with_quarter:
        cells = cells[1:]
    return ",".join(cells) + "\n"


def _league_row(quarter: str, average: str, rank: str) -> str:
    return ",".join(
        [
            quarter,
            "North West",
            "Acute trust",
            "Acute - Teaching",
            "R0A",
            "Manchester University NHS Foundation Trust",
            average,
            "1.5 to 2.7",
            "2.0",
            "No",
            rank,
            "1 to 10",
        ]
    ) + "\n"


def test_period_roundtrip_year_first_quarter():
    period = parse_period("2026-27 Q2")
    assert period is not None
    assert period.kind == "quarter"
    assert period.label == "2026-27 Q2"
    assert period.start.isoformat() == "2026-07-01"
    assert period.end.isoformat() == "2026-09-30"


def test_nof_discovery_collect_and_reference(tmp_path):
    q2_trust_url = "https://www.england.nhs.uk/wp-content/uploads/2026/12/nhs-oversight-framework-q2-26-27-acute-trust-data.csv"
    q2_league_url = "https://www.england.nhs.uk/wp-content/uploads/2026/12/nhs-oversight-framework-q2-26-27-acute-trust-league-table.csv"
    q1_trust_url = "https://www.england.nhs.uk/wp-content/uploads/2026/10/nhs-oversight-framework-acute-trust-data-q1-2026-27-v3.csv"
    q1_league_url = "https://www.england.nhs.uk/wp-content/uploads/2026/10/nhs-oversight-framework-acute-trust-league-table-q1-2026-27-v3.csv"
    q4_trust_url = "https://www.england.nhs.uk/wp-content/uploads/2026/06/nhs-oversight-framework-acute-trust-data.csv"

    payloads = {
        q2_trust_url: (
            TRUST_HEADER
            + _trust_row("Q1 2026/27", "81.25", "39")
            + _trust_row("Q2 2026/27", "77.17", "40")
        ).encode(),
        q2_league_url: (LEAGUE_HEADER + _league_row("Q2 26/27", "2.10", "5")).encode(),
        q1_trust_url: (TRUST_HEADER + _trust_row("Q1 2026/27", "81.25", "39")).encode(),
        q1_league_url: (LEAGUE_HEADER + _league_row("Q1 26/27", "2.20", "4")).encode(),
        q4_trust_url: (TRUST_NO_QUARTER_HEADER + _trust_row("", "70.00", "20", with_quarter=False)).encode(),
    }
    pages = {
        "nhs-oversight-framework-csv-metadata-file": {
            "slug": "nhs-oversight-framework-csv-metadata-file",
            "link": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-csv-metadata-file/",
            "title": {"rendered": "NHS oversight framework csv metadata file – Q2 2026/27"},
            "content": {
                "rendered": (
                    f'<a href="{q2_trust_url}">acute data</a>'
                    f'<a href="{q2_league_url}">acute league</a>'
                )
            },
        },
        "nhs-oversight-framework-csv-metadata-file-q1-2026-27": {
            "slug": "nhs-oversight-framework-csv-metadata-file-q1-2026-27",
            "link": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-csv-metadata-file-q1-2026-27/",
            "title": {"rendered": "NHS oversight framework csv metadata file – Q1 2026/27"},
            "content": {
                "rendered": (
                    f'<a href="{q1_trust_url}">acute data</a>'
                    f'<a href="{q1_league_url}">acute league</a>'
                )
            },
        },
        "nhs-oversight-framework-csv-metadata-file-q4-2025-26": {
            "slug": "nhs-oversight-framework-csv-metadata-file-q4-2025-26",
            "link": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-csv-metadata-file-q4-2025-26/",
            "title": {"rendered": "NHS oversight framework csv metadata file – Q4 2025/26"},
            "content": {"rendered": f'<a href="{q4_trust_url}">acute data</a>'},
        },
    }
    archive = [
        {
            "custom_fields": {
                "links": [
                    {
                        "link_url": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-csv-metadata-file-q1-2026-27/"
                    },
                    {
                        "link_url": "https://www.england.nhs.uk/long-read/nhs-oversight-framework-csv-metadata-file-q4-2025-26/"
                    },
                ]
            }
        }
    ]
    fetcher = FakeFetcher(pages=pages, archive=archive, payloads=payloads)
    options = Options(
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        sources=("nhs-oversight-framework",),
        delay=0,
    )
    writer = DatasetWriter(tmp_path)
    collector = Collector(options, writer=writer, log=lambda message: None)
    collector.fetcher = fetcher
    report = nof.collect(collector)
    parts = writer.close()
    assert report["status"] == "ok"
    assert report["method_manual_url"] == nof.METHOD_MANUAL_URL
    assert report["rows"] > 0
    assert len(report["files"]) == 5
    by_name = {item["file_name"]: item for item in report["files"]}
    # The Q2 file carries both Q1 and Q2 2026/27; the older Q1 file is skipped as a duplicate vintage.
    assert by_name["nhs-oversight-framework-q2-26-27-acute-trust-data.csv"]["status"] == "ok"
    assert by_name["nhs-oversight-framework-acute-trust-data-q1-2026-27-v3.csv"]["status"] == "skipped_duplicate"
    assert by_name["nhs-oversight-framework-acute-trust-league-table-q1-2026-27-v3.csv"]["status"] == "ok"
    # Missing Quarter column takes the quarter from the linking page.
    assert by_name["nhs-oversight-framework-acute-trust-data.csv"]["quarter"] == "Q4 2025/26"
    assert report["metric_definitions"]
    definition = report["metric_definitions"][0]
    assert definition["Metric_ID"] == "OF0001"
    assert definition["Domain"] == "Access to services"
    reference = json.loads((tmp_path / "reference" / "nof_metrics.json").read_text())
    assert reference["method_manual_url"] == nof.METHOD_MANUAL_URL
    assert reference["metric_count"] == 1
    assert reference["metrics"][0]["Metric_ID"] == "OF0001"
    assert parts and parts[0]["rows"] == report["rows"]
    table = pq.read_table(tmp_path / "tidy" / parts[0]["path"])
    rows = table.to_pylist()
    periods = {row["period"] for row in rows}
    assert {"2026-27 Q1", "2026-27 Q2", "2025-26 Q4"} <= periods
    primary = [row for row in rows if row["metric"] == "OF0001"]
    assert {row["period"] for row in primary} == {"2026-27 Q1", "2026-27 Q2", "2025-26 Q4"}
    q2_row = next(row for row in primary if row["period"] == "2026-27 Q2")
    assert q2_row["org_code"] == "R0A"
    assert q2_row["value"] == 77.17
    dims = json.loads(q2_row["dimensions"])
    assert dims["Metric_ID"] == "OF0001"
    assert dims["Reporting_date"] == "Sep-26"
    league = [row for row in rows if row["dataset"] == "acute-trust-league-table"]
    assert {row["metric"] for row in league} == {"Average_score", "Segment", "Rank"}
    assert {row["period"] for row in league} == {"2026-27 Q1", "2026-27 Q2"}


def _tiny_ods(path: Path, content_xml: str):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", content_xml)


def _mrsa_ods(path: Path):
    rows = [
        ["Collection", "Organisation type", "Organisation code", "Organisation name", "Year", "Month", "Metric", "Figure"],
    ]
    months = [(2025, month) for month in range(10, 13)] + [(2026, month) for month in range(1, 10)]
    for year, month in months:
        figure = "0"
        metric = "Hospital-onset, healthcare-associated"
        if (year, month) == (2025, 10):
            figure = "1"
        elif (year, month) == (2026, 9):
            figure = "1"
            metric = "Community-onset, healthcare-associated"
        rows.append(["MRSA", "NHS acute trust", "R0A", "Trust Alpha", str(year), str(month), metric, figure])
    rows.append(["MRSA", "NHS acute trust", "R0A", "Trust Alpha", "2026", "9", "Community-onset, community-associated", "7"])

    def cell(value: str) -> str:
        return f"<table:table-cell><text:p>{value}</text:p></table:table-cell>"

    row_xml = "".join(
        "<table:table-row>" + "".join(cell(value) for value in row) + "</table:table-row>"
        for row in rows
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        "<office:body><office:spreadsheet>"
        '<table:table table:name="Table_2_raw_data">'
        + row_xml
        + "</table:table></office:spreadsheet></office:body></office:document-content>"
    )
    _tiny_ods(path, content)


def test_nof_derivation_and_unverified_registry(tmp_path):
    tidy = tmp_path / "tidy"
    writer = DatasetWriter(tmp_path)

    def published(metric_id: str, period: str, reporting_date: str, value: str):
        writer.write(
            {
                "source": "nhs-oversight-framework",
                "area": "nhs-oversight-framework",
                "dataset": "acute-trust-data",
                "period": period,
                "period_start": "",
                "period_end": "",
                "period_type": "quarter",
                "org_code": "R0A",
                "org_name": "Trust Alpha",
                "geography_level": "trust",
                "metric": metric_id,
                "dimensions": json.dumps(
                    {
                        "Metric_ID": metric_id,
                        "Metric_description": f"Description {metric_id}",
                        "Reporting_date": reporting_date,
                        "Units": "%" if metric_id != "OF0020" else "count",
                    }
                ),
                "value": value,
                "unit": "percent" if metric_id != "OF0020" else "count",
            }
        )

    published("OF0001", "2026-27 Q1", "Jun-26", "30")
    published("OF0005", "2026-27 Q1", "Jun-26", "5")
    published("OF0001", "2026-27 Q2", "Sep-26", "20")
    published("OF0005", "2026-27 Q2", "Sep-26", "5")
    published("OF0020", "2026-27 Q2", "12 months to September 2026", "2")
    published("OF0020", "2026-27 Q1", "12 months to June 2026", "3")

    def community(dataset: str, sheet: str, value: float):
        writer.write(
            {
                "source": "nhs-england",
                "area": "community-health-services-waiting-lists",
                "dataset": dataset,
                "period": "2026-27",
                "period_start": "2026-04-01",
                "period_end": "2027-03-31",
                "period_type": "year",
                "org_code": "R0A",
                "org_name": "Trust Alpha",
                "geography_level": "provider",
                "metric": "Service A",
                "dimensions": json.dumps({"sheet": sheet}),
                "value": value,
                "unit": "count",
                "source_url": "https://example.test/community.xlsx",
                "source_file_sha256": "abc",
                "fetched_at": "2026-12-16T00:00:00Z",
            }
        )

    june = "Community health services waiting lists 2026 27 June"
    for sheet, value in [("Table 4", 100), ("Table 4a", 10), ("Table 4b", 20), ("Table 4g", 5)]:
        community(june, sheet, value)
    sept = "Community health services waiting lists 2026 27 September"
    for sheet, value in [("Table 4", 200), ("Table 4a", 20), ("Table 4b", 20), ("Table 4g", 10)]:
        community(sept, sheet, value)
    writer.close()

    raw_dir = tmp_path / "raw" / "ukhsa" / "2026-10"
    raw_dir.mkdir(parents=True)
    ods_path = raw_dir / "MRSA-monthly-table-2026-october.ods"
    _mrsa_ods(ods_path)
    (tmp_path / "raw" / "index.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "source": "ukhsa",
                        "area": "healthcare-associated-infections",
                        "period": "2026-10",
                        "url": "https://example.test/MRSA-monthly-table-2026-october.ods",
                        "filename": ods_path.name,
                        "raw_path": str(ods_path),
                        "sha256": "raw-sha",
                        "fetched_at": "2026-12-16T00:00:00Z",
                    }
                ]
            }
        )
    )
    ref_dir = tmp_path / "reference"
    ref_dir.mkdir()
    (ref_dir / "nof_metrics.json").write_text(
        json.dumps(
            {
                "method_manual_url": nof.METHOD_MANUAL_URL,
                "metrics": [
                    {"Metric_ID": "OF0001", "Description": "Community within 18 weeks", "Domain": "Access to services", "Sub-domain": "Elective care", "Units": "%"},
                    {"Metric_ID": "OF0005", "Description": "Community over 52 weeks", "Domain": "Access to services", "Sub-domain": "Elective care", "Units": "%"},
                    {"Metric_ID": "OF0020", "Description": "MRSA cases", "Domain": "Patient safety", "Sub-domain": "Safe outcomes", "Units": "count"},
                    {"Metric_ID": "OF0003", "Description": "RTT over 52 weeks", "Domain": "Access to services", "Sub-domain": "Elective care", "Units": "%"},
                    {"Metric_ID": "OF2001", "Description": "Score", "Domain": "Access to services", "Sub-domain": "Elective care", "Units": "score"},
                    {"Metric_ID": "OF1003", "Description": "Legacy score", "Domain": "Access to services", "Sub-domain": "Elective care", "Units": "score"},
                ],
            }
        )
    )
    result = derive_nof(tmp_path)
    summary = result["summary"]
    assert summary["derived_metrics"] == ["OF0001", "OF0005", "OF0020"]
    # Q1 OF0001/5 (2) + Q2 OF0001/5 (2) + Q2 MRSA (1) = 5 same-period comparisons.
    assert summary["derived_rows"] == 5
    assert summary["compared"] == 5
    assert summary["matched"] == 5
    assert summary["exact_matches"] == 5
    assert summary["within_tolerance_only"] == 0
    assert summary["mismatches"] == 0
    assert summary["match_rate"] == 1.0
    assert summary["published_metric_ids_total"] == 6
    assert summary["published_metric_ids_derived"] == 3
    assert summary["published_metric_ids_unverified"] == 3
    assert summary["atlas_measures_total"] == 86
    assert summary["atlas_measures_derived"] == 2
    assert summary["atlas_measures_unverified"] == 84
    assert summary["unverified_mean_summary_metrics"] == 0
    assert (tmp_path / "nof" / "unverified_summary_derivations.json").exists()
    assert len({item[0] for item in ATLAS_NOF_METRICS}) == 86

    derived_rows = pq.read_table(tmp_path / "nof" / "derived.parquet").to_pylist()
    assert len(derived_rows) == 5
    assert {row["source"] for row in derived_rows} == {"nhs-oversight-framework-derived"}
    of0001_q2 = next(
        row for row in derived_rows
        if row["metric"] == "OF0001" and row["period"] == "2026-27 Q2"
    )
    assert of0001_q2["value"] == 20.0
    of0020_q2 = next(row for row in derived_rows if row["metric"] == "OF0020")
    assert of0020_q2["value"] == 2.0
    assert json.loads(of0020_q2["dimensions"])["input_period_start"] == "2025-10"

    comparison = list(csv.DictReader((tmp_path / "nof" / "comparison.csv").open(encoding="utf-8")))
    assert len(comparison) == 5
    assert all(item["matched"] == "True" for item in comparison)
    assert all(item["exact_match"] == "True" for item in comparison)
    assert all(item["status"] == "exact" for item in comparison)

    registry = json.loads((tmp_path / "nof" / "derivation_registry.json").read_text())
    assert registry["method_manual_url"] == nof.METHOD_MANUAL_URL
    derived_atlas = {item["key"] for item in registry["atlas_measures"] if item["status"] == "derived"}
    assert derived_atlas == {"community_18_weeks", "mrsa"}
    unverified = registry["unverified_not_built"]
    assert len(unverified["published_metric_ids"]) == 3
    assert len(unverified["atlas_measures"]) == 84
    assert all(item.get("reason") for item in unverified["published_metric_ids"])
    assert all(item.get("reason") for item in unverified["atlas_measures"])
    # No invented derived row for an unverified metric.
    assert {row["metric"] for row in derived_rows} == {"OF0001", "OF0005", "OF0020"}


def test_nof_comparison_exact_at_published_precision_counts_as_matched():
    row = _comparison_row(
        metric_id="OF0023",
        description="RTT within 18 weeks",
        quarter_label="2025-26 Q3",
        reporting_date="Dec-25",
        org_code="R0A",
        org_name="Trust Alpha",
        published_value=56.1,
        derived_value=56.060598,
        tolerance=0.01,
        source_dataset="nhs-england/rtt-waiting-times",
        round_dp=1,
    )
    assert row["exact_match"] is True
    assert row["matched"] is True
    assert row["status"] == "exact"


def test_nof_mrsa_uses_full_cached_ods_when_raw_is_sample(tmp_path):
    writer = DatasetWriter(tmp_path)
    writer.write(
        {
            "source": "nhs-oversight-framework",
            "area": "nhs-oversight-framework",
            "dataset": "acute-trust-data",
            "period": "2026-27 Q2",
            "period_start": "2026-07-01",
            "period_end": "2026-09-30",
            "period_type": "quarter",
            "org_code": "R0A",
            "org_name": "Trust Alpha",
            "geography_level": "trust",
            "metric": "OF0020",
            "dimensions": json.dumps(
                {
                    "Metric_ID": "OF0020",
                    "Metric_description": "MRSA cases",
                    "Reporting_date": "12 months to September 2026",
                    "Units": "count",
                }
            ),
            "value": "2",
            "unit": "count",
        }
    )
    writer.close()
    raw_dir = tmp_path / "raw" / "ukhsa" / "2026-10"
    raw_dir.mkdir(parents=True)
    sample_path = raw_dir / "MRSA-monthly-table-2026-october.ods.sample"
    sample_path.write_bytes(b"sample-only")
    url = "https://example.test/MRSA-monthly-table-2026-october.ods"
    cache_dir = tmp_path / "cache"
    full_path = FileCache(cache_dir).path_for("ukhsa", url)
    full_path.parent.mkdir(parents=True, exist_ok=True)
    _mrsa_ods(full_path)
    import hashlib

    sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
    (tmp_path / "raw" / "index.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "source": "ukhsa",
                        "area": "healthcare-associated-infections",
                        "period": "2026-10",
                        "url": url,
                        "filename": "MRSA-monthly-table-2026-october.ods",
                        "raw_path": str(sample_path),
                        "kind": "sample",
                        "sha256": sha,
                        "fetched_at": "2026-12-16T00:00:00Z",
                    }
                ]
            }
        )
    )
    ref_dir = tmp_path / "reference"
    ref_dir.mkdir()
    (ref_dir / "nof_metrics.json").write_text(
        json.dumps(
            {
                "method_manual_url": nof.METHOD_MANUAL_URL,
                "metrics": [
                    {"Metric_ID": "OF0020", "Description": "MRSA cases", "Domain": "Patient safety", "Sub-domain": "Safe outcomes", "Units": "count"}
                ],
            }
        )
    )
    result = derive_nof(tmp_path, cache_dir=cache_dir)
    summary = result["summary"]
    assert summary["derived_metrics"] == ["OF0020"]
    assert summary["compared"] == 1
    assert summary["matched"] == 1
    derived_rows = pq.read_table(tmp_path / "nof" / "derived.parquet").to_pylist()
    assert len(derived_rows) == 1
    assert derived_rows[0]["metric"] == "OF0020"
    assert derived_rows[0]["value"] == 2.0


def test_nof_rtt_derived_from_indexed_original_and_exact_reporting(tmp_path):
    writer = DatasetWriter(tmp_path)

    def published(metric_id: str, code: str, name: str, value: str):
        writer.write(
            {
                "source": "nhs-oversight-framework",
                "area": "nhs-oversight-framework",
                "dataset": "acute-trust-data",
                "period": "2026-27 Q2",
                "period_start": "2026-07-01",
                "period_end": "2026-09-30",
                "period_type": "quarter",
                "org_code": code,
                "org_name": name,
                "geography_level": "trust",
                "metric": metric_id,
                "dimensions": json.dumps(
                    {
                        "Metric_ID": metric_id,
                        "Metric_description": f"Description {metric_id}",
                        "Reporting_date": "Sep-26",
                        "Units": "%",
                    }
                ),
                "value": value,
                "unit": "percent",
            }
        )

    published("OF0003", "R0A", "Trust Alpha", "5")
    published("OF0003", "R0B", "Trust Beta", "10")
    published("OF0023", "R0A", "Trust Alpha", "80")
    published("OF0023", "R0B", "Trust Beta", "70")
    writer.close()

    zip_dir = tmp_path / "raw" / "nhs-england" / "2026-09"
    zip_dir.mkdir(parents=True)
    zip_path = zip_dir / "Full-CSV-data-file-Sep26-test.zip"
    header = (
        "Period,Provider Org Code,Provider Org Name,RTT Part Description,"
        "Treatment Function Name,Gt 00 To 01 Weeks SUM 1,Gt 17 To 18 Weeks SUM 1,"
        "Gt 52 To 53 Weeks SUM 1,Total All\n"
    )
    lines = [
        "RTT-September-2026,R0A,Trust Alpha,Incomplete Pathways,Total,80,0,5,100\n",
        "RTT-September-2026,R0A,Trust Alpha,Incomplete Pathways,Trauma,10,0,1,20\n",
        "RTT-September-2026,R0B,Trust Beta,Incomplete Pathways,Total,70,0,10,100\n",
        "RTT-September-2026,R0B,Trust Beta,Completed Pathways For Admitted Patients,Total,80,0,20,100\n",
    ]
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("20260930-RTT-September-2026-full-extract.csv", header + "".join(lines))
    sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    url = "https://example.test/Full-CSV-data-file-Sep26-test.zip"
    (tmp_path / "raw" / "index.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "source": "nhs-england",
                        "area": "rtt-waiting-times",
                        "period": "2026-09",
                        "url": url,
                        "filename": zip_path.name,
                        "raw_path": str(zip_path),
                        "kind": "original",
                        "sha256": sha,
                        "fetched_at": "2026-12-16T00:00:00Z",
                    }
                ]
            }
        )
    )
    result = derive_nof(tmp_path)
    summary = result["summary"]
    assert summary["derived_metrics"] == ["OF0003", "OF0023"]
    assert summary["compared"] == 4
    assert summary["matched"] == 4
    assert summary["exact_matches"] == 4
    assert summary["within_tolerance_only"] == 0
    assert summary["mismatches"] == 0
    derived_rows = pq.read_table(tmp_path / "nof" / "derived.parquet").to_pylist()
    assert len(derived_rows) == 4
    assert {row["source_url"] for row in derived_rows} == {url}
    assert {row["source_file_sha256"] for row in derived_rows} == {sha}
    of0003 = next(row for row in derived_rows if row["metric"] == "OF0003" and row["org_code"] == "R0A")
    assert of0003["value"] == 5.0
    dims = json.loads(of0003["dimensions"])
    assert dims["numerator"] == 5.0 and dims["denominator"] == 100.0
    comparison = list(csv.DictReader((tmp_path / "nof" / "comparison.csv").open(encoding="utf-8")))
    assert all(item["status"] == "exact" and item["exact_match"] == "True" for item in comparison)


def test_nof_score_derived_independently_and_mismatch_reported(tmp_path):
    writer = DatasetWriter(tmp_path)

    def row(metric: str, code: str, value: str, unit: str, description: str):
        writer.write(
            {
                "source": "nhs-oversight-framework",
                "area": "nhs-oversight-framework",
                "dataset": "acute-trust-data",
                "period": "2026-27 Q2",
                "period_start": "2026-07-01",
                "period_end": "2026-09-30",
                "period_type": "quarter",
                "org_code": code,
                "org_name": f"Trust {code}",
                "geography_level": "trust",
                "metric": metric,
                "dimensions": json.dumps(
                    {
                        "Metric_ID": metric,
                        "Metric_description": description,
                        "Reporting_date": "Q2 26/27",
                        "Units": unit,
                        "Trust_type": "Acute trust",
                    }
                ),
                "value": value,
                "unit": unit,
                "source_url": "https://example.test/nof-q2-acute.csv",
                "source_file_sha256": "sha-nof-q2",
                "fetched_at": "2026-12-16T00:00:00Z",
            }
        )

    for code, raw_value in [("R0A", "85"), ("R0B", "75"), ("R0C", "65")]:
        row("OF0010", code, raw_value, "percent", "Cancer 28-day FDS")
    # OF2010 is a 2026/27 score whose per-metric scoring rule is not published.
    # The legacy-rule derived score is still computed from raw values, but the
    # comparison is marked 'rule not published' instead of mismatch.
    for code, score in [("R0A", "1"), ("R0B", "2"), ("R0C", "3.5")]:
        row("OF2010", code, score, "score", "Cancer 28-day score")
    writer.close()
    ref_dir = tmp_path / "reference"
    ref_dir.mkdir()
    (ref_dir / "nof_metrics.json").write_text(
        json.dumps(
            {
                "method_manual_url": nof.METHOD_MANUAL_URL,
                "metrics": [
                    {"Metric_ID": "OF0010", "Description": "Cancer 28-day FDS", "Domain": "Access to services", "Sub-domain": "Cancer", "Units": "%"},
                    {"Metric_ID": "OF2010", "Description": "Cancer 28-day score", "Domain": "Access to services", "Sub-domain": "Cancer", "Units": "score"},
                ],
            }
        )
    )
    result = derive_nof(tmp_path)
    summary = result["summary"]
    assert summary["derived_metrics"] == ["OF2010"]
    assert summary["compared"] == 0
    assert summary["matched"] == 0
    assert summary["exact_matches"] == 0
    assert summary["mismatches"] == 0
    assert summary["mismatch_metric_ids"] == []
    assert summary["rule_not_published_rows"] == 3
    assert summary["rule_not_published_metric_ids"] == ["OF2010"]
    assert summary["rule_not_published_metric_count"] == 1
    assert summary["legacy_rule_unverified_metric_count"] == 1
    derived_rows = pq.read_table(tmp_path / "nof" / "derived.parquet").to_pylist()
    values = {row["org_code"]: row["value"] for row in derived_rows}
    assert values == {"R0A": 1.0, "R0B": 2.0, "R0C": 4.0}
    assert all(row["source_url"] == "https://example.test/nof-q2-acute.csv" for row in derived_rows)
    assert all(json.loads(row["dimensions"])["verified"] is False for row in derived_rows)
    comparison = list(csv.DictReader((tmp_path / "nof" / "comparison.csv").open(encoding="utf-8")))
    rule_row = next(item for item in comparison if item["trust_code"] == "R0C")
    assert rule_row["published_value"] == "3.5"
    assert float(rule_row["derived_value"]) == 4.0
    assert rule_row["status"] == "rule not published"
    assert rule_row["matched"] == ""
    assert rule_row["exact_match"] == ""
    registry = json.loads((tmp_path / "nof" / "derivation_registry.json").read_text())
    stats = registry["derived_metrics"]["OF2010"]
    assert stats["verification"] == "rule not published"
    assert stats["mismatches"] == 0
    assert stats["rule_not_published_rows"] == 3
    assert stats["legacy_rule_unverified"] is True
    assert stats["mismatch_details"] == []
    assert any("2026/27 per-metric scoring rule is not published" in note for note in stats["definitional_gaps"])
    unverified = json.loads((tmp_path / "nof" / "unverified_metrics.json").read_text())
    assert [item["metric_id"] for item in unverified["rule_not_published_metrics"]] == ["OF2010"]
    assert unverified["rule_not_published_metrics"][0]["legacy_rule_value"] == "unverified"


def test_clinical_trials_html_parser_and_sickness_quarter_mapping():
    html = (
        "<html><body><p>Report date: 03 December 2026</p>"
        "<table><tr><th>Trust name</th><th>Trust code</th>"
        "<th>Studies that recruited the first participant</th>"
        "<th>Within 90 days of approval or selection</th></tr>"
        "<tr><td>Example Acute Trust</td><td>R1H</td><td>4</td><td>75%</td></tr>"
        "<tr><td>North London NHS Foundation Trust</td><td>G6V2S</td><td>0</td><td>-</td></tr>"
        "<tr><td>Average for all Trusts in England</td><td>-</td><td>-</td><td>61%</td></tr>"
        "</table></body></html>"
    )
    rows, report_date = _parse_clinical_trials_html(html)
    assert report_date == "03 December 2026"
    assert set(rows) == {"R1H", "G6V2S"}
    assert rows["R1H"]["studies_count"] == 4
    assert rows["R1H"]["derived_percent"] == 75.0
    assert rows["R1H"]["inferred_numerator"] == 3
    assert rows["G6V2S"]["studies_count"] == 0
    assert rows["G6V2S"]["derived_percent"] == 0.0
    assert rows["G6V2S"]["zero_studies_dash"] is True
    assert _sickness_quarter_months("Mar-26") == ["2026-01", "2026-02", "2026-03"]
    assert _sickness_quarter_months("Q1 26/27") == ["2026-04", "2026-05", "2026-06"]
    assert _sickness_quarter_months("Q4 2024-25") == ["2025-01", "2025-02", "2025-03"]


def test_dqmi_provider_score_weights_standard_items_and_coverage():
    rows = [
        {"Dataset": "A", "Standard Item": "1", "Dataset Score": "90", "Coverage per dataset": "1"},
        {"Dataset": "A", "Standard Item": "1", "Dataset Score": "90", "Coverage per dataset": "1"},
        {"Dataset": "A", "Standard Item": "0", "Dataset Score": "90", "Coverage per dataset": "1"},
        {"Dataset": "B", "Standard Item": "1", "Dataset Score": "0", "Coverage per dataset": "0"},
    ]
    result = _dqmi_provider_score(rows)
    assert result is not None
    dqmi, mean_score, coverage, standard_count = result
    assert standard_count == 3
    assert mean_score == 60.0
    assert coverage == 0.75
    assert dqmi == 45.0


def test_ncci_totals_from_2023_24_organisation_source_csv(tmp_path):
    path = tmp_path / "Organisation_level_source_data_2_2324-v2.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "Organisation_level_source_data_2_2324 v2.csv",
            "Provider Code,Department Code,Currency code,Service Code,Activity,"
            "MFFd National Mean,MFFd Actual Cost,MFFd Expected Cost,Mapping Pot,Scaled MFF\n"
            "RRP,ACC,XC02Z,CCU01,10,100,120.5,150.0,04_CCS,1\n"
            "RRP,MH,XC02Z,CCU01,5,100,79.5,100.0,08_MH,1\n"
            "RRP,OP,XC02Z,CCU01,1,100,*,-,04_CCS,0\n"
            "RRP,OP,XC02Z,CCU01,1,100,N/A,Not applicable,04_CCS,0\n",
        )
    totals = _load_ncci_totals(path)
    assert totals["RRP"]["rows"] == 2
    assert round(float(totals["RRP"]["ncci"]), 4) == 80.0


def test_ncci_reporting_period_maps_2023_24():
    from nhs_public_data.nof_derivation import _ncci_reporting_period

    assert _ncci_reporting_period("2023/24") == "2023-24"
    assert _ncci_reporting_period("2024/25") == "2024-25"
    assert _ncci_reporting_period("2025") == "2024-25"
    assert _ncci_reporting_period("2025/26") == "2025-26"


def test_ncci_totals_use_mff_adjusted_mapping_pot_workbook(tmp_path):
    from io import BytesIO
    from openpyxl import Workbook

    def sheet_bytes(total):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Mapping pot", "01_EI", "Total"])
        sheet.append(["Provider", "NCCI", "NCCI"])
        sheet.append(["R0A - Trust Alpha", 50.0, total])
        payload = BytesIO()
        workbook.save(payload)
        workbook.close()
        return payload.getvalue()

    path = tmp_path / "NCCI.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "NCCI by Mapping Pot MFF Adjusted.xlsx",
            sheet_bytes(150.0),
        )
        archive.writestr(
            "NCCI by Mapping Pot MFF Unadjusted.xlsx",
            sheet_bytes(999.0),
        )
    totals = _load_ncci_totals(path)
    assert totals["R0A"]["ncci"] == 150.0
    assert totals["R0A"]["source"] == "NCCI by Mapping Pot MFF Adjusted.xlsx"


def test_nss_staff_standards_score_uses_six_equal_standards():
    record = {
        "q9d_2025": 1.0, "q9f_2025": 1.0, "q9i_2025": 1.0, "q7a_2025": 1.0,
        "q7h_2025": 1.0, "q23a_2025": 1.0, "q23c_2025": 1.0, "q23d_2025": 1.0,
        "q24d_2025": 1.0, "q24e_2025": 1.0,
        "q11a_2025": 1.0, "q11c_2025": 0.0, "q12b_2025": 0.0,
        "q13a_2025": 0.0, "q13b_2025": 0.0, "q13c_2025": 0.0, "q13d_2025": 1.0,
        "q17b_2025": 0.0, "q4d_2025": 1.0, "q6b_2025": 1.0, "q6d_2025": 1.0,
        "equal_eth_summary_2_2025": 1.0,
        "har_from_pat_eth_summary_2_2025": 0.0,
        "har_from_staff_eth_summary_2_2025": 0.0,
        "q16b_eth_summary_2_2025": 0.0,
        "q16a_2025": 0.0,
    }
    assert abs(_nss_staff_standards_score(record) - 10.0) < 1e-9
    record["q4d_2025"] = 0.0
    assert abs(_nss_staff_standards_score(record) - 9.444444444444445) < 1e-9
