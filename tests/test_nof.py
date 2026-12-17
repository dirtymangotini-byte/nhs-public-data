import csv
import hashlib
import json
import zipfile
from pathlib import Path

import pyarrow.parquet as pq

from nhs_public_data.core import Collector, DatasetWriter, Options
from nhs_public_data.http import FileCache
from nhs_public_data.nof_derivation import ATLAS_NOF_METRICS, derive_nof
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
    assert summary["match_rate"] == 1.0
    assert summary["published_metric_ids_total"] == 6
    assert summary["published_metric_ids_derived"] == 3
    assert summary["published_metric_ids_unverified"] == 3
    assert summary["atlas_measures_total"] == 86
    assert summary["atlas_measures_derived"] == 2
    assert summary["atlas_measures_unverified"] == 84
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
