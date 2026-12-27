import json
import zipfile
from pathlib import Path

import pytest

from nhs_public_data.core import DatasetWriter
from nhs_public_data.http import Fetcher, FileCache
from nhs_public_data.normalize import RowContext
from nhs_public_data.periods import parse_period
from nhs_public_data.report import build_state, compare_state
from nhs_public_data.sources import cqc, fad_england, nhs_digital, nhsbsa, nhse, ohid, ons, ukhsa
from nhs_public_data.core import DatasetStat
from nhs_public_data.cli import _count_skipped_oversize


class FakeFetcher:
    def __init__(self, pages=None, payloads=None, pages_content=None):
        self.pages = pages or []
        self.content = pages_content or {}
        self.payloads = payloads or {}
        self.requests_made = 0
        self.download_calls = 0
        self.conditional_calls = 0
        self._conditional_response = None

    def get_json(self, url, params=None):
        self.requests_made += 1
        if url in self.payloads:
            return self.payloads[url]
        if url.endswith("/pages"):
            params = params or {}
            if "slug" in params:
                return [page for page in self.pages if page.get("slug") == params["slug"]]
            if "parent" in params:
                return [
                    {
                        "id": page["id"],
                        "link": page["link"],
                        "title": {"rendered": page["title"]},
                        "parent": page.get("parent", 0),
                    }
                    for page in self.pages
                    if page.get("parent") == params["parent"]
                ]
        raise AssertionError(f"unexpected JSON request {url} {params}")

    def get_text(self, url, **kwargs):
        self.requests_made += 1
        if url in self.payloads:
            return self.payloads[url]
        raise AssertionError(f"unexpected text request {url}")

    def download(self, url, target, *, max_bytes=None):
        from nhs_public_data.http import FileTooLarge

        self.download_calls += 1
        payload = self.payloads[url]
        if max_bytes and len(payload) > max_bytes:
            raise FileTooLarge(url, len(payload), max_bytes)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        import hashlib

        return {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
            "etag": '"v1"',
            "last_modified": None,
        }

    def download_conditional(self, url, target, *, etag=None, last_modified=None, max_bytes=None):
        self.conditional_calls += 1
        if self._conditional_response is not None:
            response = self._conditional_response
            self._conditional_response = None
            if response[0] == 304:
                return 304, None
            payload = response[1]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            import hashlib

            return 200, {
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
                "etag": '"v2"',
                "last_modified": None,
            }
        return 304, None


def test_select_latest_and_undated_files():
    files = [
        nhse.FileLink("https://x/a-Sep-2026.csv", "Sep 2026", "p", "p", parse_period("Sep 2026")),
        nhse.FileLink("https://x/a-Aug-2026.csv", "Aug 2026", "p", "p", parse_period("Aug 2026")),
        nhse.FileLink("https://x/extra.csv", "extra", "p", "p", None),
    ]
    latest, chosen, notes, skipped = nhse.select_latest(files)
    assert latest is not None and latest.label == "2026-09"
    assert [item.url for item in chosen] == ["https://x/a-Sep-2026.csv"]
    assert any("no stated or page period" in note for note in notes)
    assert {item.url for item in skipped} == {"https://x/a-Aug-2026.csv", "https://x/extra.csv"}


def test_select_latest_with_override_pattern():
    files = [
        nhse.FileLink("https://x/Full-CSV-data-file-Oct26-ZIP.zip", "", "p", "p", parse_period("Oct 2026")),
        nhse.FileLink("https://x/Admitted-Provider-Oct26-XLSX.xlsx", "", "p", "p", parse_period("Oct 2026")),
    ]
    override = nhse.Override(file_pattern=r"(?i)^Full[-_ ]?CSV")
    latest, chosen, notes, skipped = nhse.select_latest(files, override)
    assert latest is not None and latest.label == "2026-10"
    assert [item.url for item in chosen] == ["https://x/Full-CSV-data-file-Oct26-ZIP.zip"]
    assert len(skipped) == 1


def test_select_latest_ignores_technical_notes():
    files = [
        nhse.FileLink("https://x/Technical-note-Nov26.xlsx", "Technical note", "p", "p", parse_period("Nov 2026")),
        nhse.FileLink("https://x/CWT-data-Oct-2026.csv", "Oct 2026", "p", "p", parse_period("Oct 2026")),
    ]
    latest, chosen, notes, skipped = nhse.select_latest(files)
    assert latest is not None and latest.label == "2026-10"
    assert [item.url for item in chosen] == ["https://x/CWT-data-Oct-2026.csv"]
    assert any("guidance/technical-note" in note for note in notes)
    assert {item.url for item in skipped} == {"https://x/Technical-note-Nov26.xlsx"}


def test_prefer_csv_keeps_csv_and_drops_xlsx_duplicate():
    files = [
        nhse.FileLink("https://x/September-2026-XLSX-28KB-abc123.xlsx", "", "p", "p", parse_period("Sep 2026")),
        nhse.FileLink("https://x/September-2026-CSV-28KB-def456.csv", "", "p", "p", parse_period("Sep 2026")),
    ]
    kept, skipped = nhse.prefer_csv(files)
    assert len(kept) == 1 and kept[0].url.endswith(".csv")
    assert len(skipped) == 1 and skipped[0]["format"] == "xlsx"


def test_filename_period_rules():
    assert nhse.period_from_filename("September-2026-CSV-Re72Eh.csv").label == "2026-09"
    assert nhse.period_from_filename("ECDS_Activity_Finalised_Apr_26_2026-06-05_x.xlsx").label == "2026-04"


def test_rest_discovery_and_crawl():
    pages = [
        {"id": 1, "slug": "statistical-work-areas", "link": "https://www.england.nhs.uk/statistics/statistical-work-areas/", "title": "Statistical work areas", "parent": 0},
        {"id": 2, "slug": "ae-waiting-times-and-activity", "link": "https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/", "title": "A&E", "parent": 1},
        {"id": 3, "slug": "ae-2026-27", "link": "https://www.england.nhs.uk/statistics/statistical-work-areas/ae-waiting-times-and-activity/ae-2026-27/", "title": "A&E 2026-27", "parent": 2},
    ]
    content = {
        1: "",
        2: "",
        3: '<a href="/files/September-2026-CSV-abc.csv">Sep 2026 CSV</a>'
           '<a href="/files/September-2026-XLSX-abc.xlsx">Sep 2026 XLSX</a>'
           '<a href="/files/August-2026-CSV-abc.csv">Aug 2026 CSV</a>',
    }
    fetcher = FakeFetcher(pages=pages, pages_content=content)
    # page_by_id GETs a single dict at /pages/{id}.
    base = fetcher.get_json
    def get_json(url, params=None):
        for page_id, html in content.items():
            if url.endswith(f"/{page_id}"):
                page = next(p for p in pages if p["id"] == page_id)
                return {"id": page_id, "link": page["link"], "title": {"rendered": page["title"]}, "content": {"rendered": html}}
        return base(url, params)
    fetcher.get_json = get_json
    rest = nhse.RestReader(fetcher)
    areas = rest.discover_areas()
    assert [area.slug for area in areas] == ["ae-waiting-times-and-activity"]
    crawl = nhse.crawl_area(rest, areas[0])
    assert crawl.error is None
    urls = {item.url for item in crawl.files}
    assert "https://www.england.nhs.uk/files/September-2026-CSV-abc.csv" in urls
    latest, chosen, _, _ = nhse.select_latest(crawl.files)
    assert latest is not None and latest.label == "2026-09"
    kept, skipped = nhse.prefer_csv(chosen)
    assert len(kept) == 1 and kept[0].url.endswith(".csv")


def test_cqc_link_discovery_picks_newest():
    html = """
    <a href="https://www.cqc.org.uk/system/files/2026-11/01_November_2026_Latest_ratings.ods">ratings old</a>
    <a href="https://www.cqc.org.uk/system/files/2026-12/01_December_2026_Latest_ratings.ods">ratings new</a>
    <a href="https://www.cqc.org.uk/system/files/2026-11/09_November_2026_CQC_directory.csv">dir old</a>
    <a href="https://www.cqc.org.uk/system/files/2026-12/09_December_2026_CQC_directory.csv">dir new</a>
    <a href="https://www.cqc.org.uk/system/files/2026-12/09_December_2026_CQC_directory.zip">zip</a>
    """
    links = cqc.discover_links(html)
    assert links["directory"].endswith("09_December_2026_CQC_directory.csv")
    assert links["ratings"].endswith("01_December_2026_Latest_ratings.ods")


def test_cqc_directory_parser(tmp_path):
    path = tmp_path / "09_December_2026_CQC_directory.csv"
    path.write_text(
        "CQC Locations data,,,,,\n\nThis data was produced on 09 December 2026,,,,,\n\n"
        "Name,Also known as,Address,Postcode,Phone number,Service's website (if available),Service types,"
        "Date of latest check,Specialisms/services,Provider name,Local authority,Region,Location URL,"
        "CQC Location ID (for office use only),CQC Provider ID (for office use only)\n"
        "Care Home One,,1 Street,AB1 2CD,123,https://x,Care home,01/Jan/2026,Dementia,Provider Ltd,Leeds,Yorkshire,"
        "https://www.cqc.org.uk/location/1-1,1-1,1-9\n",
        encoding="utf-8",
    )
    emitted = []
    period = parse_period("09 December 2026")
    result = cqc.parse_directory_csv(
        path,
        source_url="https://example.test/directory.csv",
        sha256="sha",
        fetched_at="2026-12-15T00:00:00Z",
        fallback_period=period,
        emit=emitted.append,
    )
    assert result.rows_out == 1
    row = emitted[0]
    assert row["source"] == "cqc"
    assert row["org_code"] == "1-1"
    assert row["org_name"] == "Care Home One"
    assert row["value_text"] == "listed"
    assert row["period"] == "2026-12-09"
    assert '"region":"Yorkshire"' in row["dimensions"]


def _tiny_ods(path, content_xml):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", content_xml)


def test_cqc_ratings_parser_long(tmp_path):
    content = """<?xml version="1.0"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet>
<table:table table:name="README"><table:table-row><table:table-cell><text:p>Notes</text:p></table:table-cell></table:table-row></table:table>
<table:table table:name="Locations">
 <table:table-row>
  <table:table-cell><text:p>Location ID</text:p></table:table-cell><table:table-cell><text:p>Location ODS Code</text:p></table:table-cell>
  <table:table-cell><text:p>Location Name</text:p></table:table-cell><table:table-cell><text:p>Location Region</text:p></table:table-cell>
  <table:table-cell><text:p>Service / Population Group</text:p></table:table-cell><table:table-cell><text:p>Domain</text:p></table:table-cell>
  <table:table-cell><text:p>Latest Rating</text:p></table:table-cell><table:table-cell><text:p>Publication Date</text:p></table:table-cell>
  <table:table-cell><text:p>Provider ID</text:p></table:table-cell><table:table-cell><text:p>Provider Name</text:p></table:table-cell>
 </table:table-row>
 <table:table-row>
  <table:table-cell><text:p>1-1</text:p></table:table-cell><table:table-cell><text:p>R1A</text:p></table:table-cell>
  <table:table-cell><text:p>Care Home One</text:p></table:table-cell><table:table-cell><text:p>Yorkshire</text:p></table:table-cell>
  <table:table-cell><text:p>Overall</text:p></table:table-cell><table:table-cell><text:p>Safe</text:p></table:table-cell>
  <table:table-cell><text:p>Good</text:p></table:table-cell><table:table-cell><text:p>20/04/2022</text:p></table:table-cell>
  <table:table-cell><text:p>1-9</text:p></table:table-cell><table:table-cell><text:p>Provider Ltd</text:p></table:table-cell>
 </table:table-row>
 <table:table-row>
  <table:table-cell><text:p>1-2</text:p></table:table-cell><table:table-cell><text:p>R1B</text:p></table:table-cell>
  <table:table-cell><text:p>Care Home Two</text:p></table:table-cell><table:table-cell><text:p>Yorkshire</text:p></table:table-cell>
  <table:table-cell><text:p>Overall</text:p></table:table-cell><table:table-cell><text:p>Safe</text:p></table:table-cell>
  <table:table-cell><text:p>-</text:p></table:table-cell><table:table-cell><text:p>20/04/2022</text:p></table:table-cell>
  <table:table-cell><text:p>1-9</text:p></table:table-cell><table:table-cell><text:p>Provider Ltd</text:p></table:table-cell>
 </table:table-row>
</table:table></office:spreadsheet></office:body></office:document-content>"""
    path = tmp_path / "01_December_2026_Latest_ratings.ods"
    _tiny_ods(path, content)
    emitted = []
    result = cqc.parse_ratings_ods(
        path,
        source_url="https://example.test/ratings.ods",
        sha256="sha",
        fetched_at="2026-12-15T00:00:00Z",
        fallback_period=parse_period("01 December 2026"),
        emit=emitted.append,
    )
    assert result.rows_out == 1
    assert result.gaps.get("blank or placeholder rating") == 1
    row = emitted[0]
    assert row["org_code"] == "R1A"
    assert row["metric"] == "CQC rating: Safe"
    assert row["value_text"] == "Good"
    assert row["period"] == "2022-04-20"
    assert '"sheet":"Locations"' in row["dimensions"]


def test_bsa_selection():
    period = nhsbsa.bsa_period_from_name("UDA_CONTRACTOR_202609")
    assert period is not None and period.label == "2026-09"
    resources = [
        {"name": "UDA_CONTRACTOR_202608", "format": "CSV", "url": "https://x/202608.csv", "size": "1000"},
        {"name": "UDA_CONTRACTOR_202609", "format": "CSV", "url": "https://x/202609.csv", "size": "1000"},
        {"name": "UDA_CONTRACTOR_202610", "format": "CSV", "url": "https://x/202610.csv", "size": "999999999"},
        {"name": "notes.pdf", "format": "PDF", "url": "https://x/notes.pdf"},
    ]
    selected, skipped = nhsbsa.select_resources(resources, max_bytes=10_000)
    assert {item["name"] for item in selected} == {"UDA_CONTRACTOR_202609", "UDA_CONTRACTOR_202608"}
    assert {item["name"] for item in skipped} == {"UDA_CONTRACTOR_202610"}


def test_ons_health_filter_and_aliases():
    assert ons.is_health_dataset("weekly-deaths-region", "Deaths registered weekly in England and Wales by region")
    assert ons.is_health_dataset("wellbeing-quarterly", "Quarterly personal well-being estimates")
    assert ons.is_health_dataset("population-estimates", "Population estimates for England and Wales")
    assert not ons.is_health_dataset("RM073", "Disability by sex by age")
    aliases = ons.csvw_aliases(
        {
            "tableSchema": {
                "columns": [
                    {"name": "Percentage", "titles": "v4_2"},
                    {"name": "Time", "titles": "time"},
                    {"name": "yyyy-qq"},
                ]
            }
        }
    )
    assert aliases == {"v4_2": "Percentage", "time": "Time", "yyyy-qq": "Period"}


def test_ons_latest_skips_placeholder_rows(tmp_path):
    path = tmp_path / "weekly-deaths-region.csv"
    path.write_text(
        "v4_1,Data Marking,calendar-years,Time,administrative-geography,Geography,week-number,Week,cause-of-death,CauseOfDeath\n"
        "18,,2025,2025,E92000001,England,week-52,Week 52,deaths-due-to-covid-19,Deaths due to COVID-19\n"
        ",x,2026,2026,E92000001,England,week-52,Week 52,deaths-due-to-covid-19,Deaths due to COVID-19\n",
        encoding="utf-8",
    )
    aliases = ons.csvw_aliases(
        {
            "tableSchema": {
                "columns": [
                    {"name": "Value", "titles": "v4_1"},
                    {"name": "Calendar years", "titles": "calendar-years"},
                    {"name": "Week number", "titles": "week-number"},
                ]
            }
        }
    )
    latest, _ = ons.find_latest_period(path, aliases)
    assert latest is not None and latest.label == "2025-W52"
    rows = list(ons.filtered_rows(path, aliases, latest))
    assert len(rows) == 2  # header plus the published row, not the placeholder


def test_ukhsa_selects_latest_hcai_month_and_year_files():
    attachments = [
        {"filename": "e-coli-monthly-table-2026-september.ods", "title": "", "url": "https://x/e-sep.ods"},
        {"filename": "e-coli-monthly-table-2026-october.ods", "title": "", "url": "https://x/e-oct.ods"},
        {"filename": "mrsa-monthly-table-2026-october.ods", "title": "", "url": "https://x/m-oct.ods"},
        {"filename": "cdi-monthly-table-2026-october.ods", "title": "", "url": "https://x/c-oct.ods"},
    ]
    chosen, skipped = ukhsa.select_hcai_latest_month(attachments)
    assert {item["url"] for item in chosen} == {"https://x/e-oct.ods", "https://x/m-oct.ods", "https://x/c-oct.ods"}
    assert {item["url"] for item in skipped} == {"https://x/e-sep.ods"}
    year_files = [
        {"filename": "coverage-2024-to-2025.xlsx", "title": "", "url": "https://x/2025.xlsx"},
        {"filename": "coverage-2023-to-2024.xlsx", "title": "", "url": "https://x/2024.xlsx"},
    ]
    chosen, skipped = ukhsa.select_latest_year_files(year_files, max_files=1)
    assert [item["url"] for item in chosen] == ["https://x/2025.xlsx"]
    assert [item["url"] for item in skipped] == ["https://x/2024.xlsx"]


def test_ohid_latest_data_maps_to_long_schema():
    payload = [
        {
            "IID": 108,
            "Sex": {"Id": 4, "Name": "Persons"},
            "Age": {"Id": 1, "Name": "All ages"},
            "Category": {"Id": -1, "Name": "Undefined"},
            "Data": [
                {
                    "AreaCode": "E06000001",
                    "Val": "12.5",
                    "Count": "10",
                    "Denom": "100",
                    "LoCI": "11.0",
                    "UpCI": "14.0",
                    "Year": 2024,
                    "YearRange": 1,
                }
            ],
        }
    ]
    emitted = []
    result, periods = ohid.parse_latest_data(
        payload,
        profile_key="mortality-profile",
        profile_name="Mortality Profile",
        group_name="Life expectancy",
        area_names={"E06000001": "Hartlepool"},
        geography_level="local_authority",
        summaries={"108": {"IndicatorName": "Rate", "Unit": {"Label": "per 100,000"}, "ValueType": {"Name": "Rate"}}},
        source_url="https://fingertips.phe.org.uk/api/example",
        sha256="abc",
        fetched_at="2026-12-15T00:00:00Z",
        emit=lambda row: emitted.append(row) or True,
    )
    assert result.rows_out == 1
    assert periods == {"2024": 1}
    row = emitted[0]
    assert row["source"] == "ohid-fingertips"
    assert row["org_code"] == "E06000001"
    assert row["org_name"] == "Hartlepool"
    assert row["metric"] == "Rate"
    assert row["value"] == "12.5"
    assert row["unit"] == "per 100,000"
    assert row["period"] == "2024"
    assert '"denominator":"100"' in row["dimensions"]


def test_raw_publisher_full_sample_and_sidecar(tmp_path):
    import hashlib
    import json

    from nhs_public_data.raw import publish_raw

    cache = tmp_path / "cache"
    cache.mkdir()
    small = cache / "small.csv"
    small.write_bytes(b"a,b\n1,2\n")
    large = cache / "large.csv"
    large.write_bytes(b"x" * 20)
    entries = [
        {
            "source": "test",
            "url": "https://example.test/small.csv",
            "cache_path": str(small),
            "sha256": hashlib.sha256(small.read_bytes()).hexdigest(),
            "bytes": small.stat().st_size,
            "fetched_at": "2026-12-15T00:00:00Z",
            "area": "area",
            "period": "2026-01",
        },
        {
            "source": "test",
            "url": "https://example.test/large.csv",
            "cache_path": str(large),
            "sha256": hashlib.sha256(large.read_bytes()).hexdigest(),
            "bytes": large.stat().st_size,
            "fetched_at": "2026-12-15T00:00:00Z",
            "area": "area",
            "period": "2026-01",
        },
    ]
    published, summary = publish_raw(
        tmp_path / "data",
        entries,
        full_max_bytes=10,
        total_bytes=10,
        sample_bytes=4,
        sample_total_bytes=4,
    )
    assert summary["raw_files_total"] == 2
    assert summary["raw_originals"] == 1
    assert summary["raw_samples"] == 1
    assert summary["raw_committed_bytes"] == 12
    kinds = {item["url"]: item["kind"] for item in published}
    assert kinds["https://example.test/small.csv"] == "original"
    assert kinds["https://example.test/large.csv"] == "sample"
    small_entry = next(item for item in published if item["kind"] == "original")
    assert (tmp_path / small_entry["raw_path"]).read_bytes() == b"a,b\n1,2\n"
    sidecar = json.loads((tmp_path / small_entry["metadata_path"]).read_text())
    assert sidecar["url"] == "https://example.test/small.csv"
    assert sidecar["sha256"] == small_entry["sha256"]
    assert sidecar["fetched_at"] == "2026-12-15T00:00:00Z"
    index = json.loads((tmp_path / "data" / "raw" / "index.json").read_text())
    assert len(index["files"]) == 2


def test_raw_publisher_keeps_curated_nof_inputs(tmp_path):
    import hashlib

    from nhs_public_data.raw import publish_raw

    curated = tmp_path / "data" / "raw" / "nof-inputs" / "batch-test" / "input.csv"
    curated.parent.mkdir(parents=True)
    curated.write_bytes(b"curated\n")
    cache = tmp_path / "cache"
    cache.mkdir()
    small = cache / "small.csv"
    small.write_bytes(b"a,b\n1,2\n")
    entries = [
        {
            "source": "test",
            "url": "https://example.test/small.csv",
            "cache_path": str(small),
            "sha256": hashlib.sha256(small.read_bytes()).hexdigest(),
            "bytes": small.stat().st_size,
            "fetched_at": "2026-12-15T00:00:00Z",
            "area": "area",
            "period": "2026-01",
        }
    ]
    publish_raw(
        tmp_path / "data",
        entries,
        full_max_bytes=100,
        total_bytes=100,
        sample_bytes=4,
        sample_total_bytes=4,
    )
    assert curated.read_bytes() == b"curated\n"
    assert (tmp_path / "data" / "raw" / "test" / "2026-01" / "small.csv").is_file()


def test_merge_runs_keeps_curated_nof_inputs(tmp_path):
    from nhs_public_data.publish import merge_runs

    out_dir = tmp_path / "data"
    curated = out_dir / "raw" / "nof-inputs" / "batch-test" / "input.csv"
    curated.parent.mkdir(parents=True)
    curated.write_bytes(b"curated\n")
    main_dir = tmp_path / "run-main"
    (main_dir / "raw" / "test" / "2026-01").mkdir(parents=True)
    (main_dir / "raw" / "test" / "2026-01" / "small.csv").write_bytes(b"small\n")
    merge_runs(out_dir, main_dir, [], existing_dir=out_dir)
    assert curated.read_bytes() == b"curated\n"
    assert (out_dir / "raw" / "test" / "2026-01" / "small.csv").is_file()


def test_nhs_digital_selects_edition_and_filters_data_links():
    series_url = (
        "https://digital.nhs.uk/data-and-information/publications/statistical/"
        "appointments-in-general-practice"
    )
    anchors = [
        {
            "href": series_url + "/october-2026",
            "text": "Appointments in General Practice, October 2026",
            "section": "Upcoming publications",
        },
        {
            "href": series_url + "/september-2026",
            "text": "Appointments in General Practice, September 2026",
            "section": "Latest statistics",
        },
        {
            "href": series_url + "/june-2026",
            "text": "Appointments in General Practice, June 2026",
            "section": "Past publications",
        },
    ]
    edition, note = nhs_digital.select_latest_edition(anchors, series_url)
    assert edition is not None and edition["href"].endswith("/september-2026")
    assert "Latest statistics" in note
    fallback, note = nhs_digital.select_latest_edition(
        [anchors[0], anchors[2]], series_url
    )
    assert fallback is not None and fallback["href"].endswith("/june-2026")
    assert "Past publications" in note

    file_anchors = [
        {"href": "https://files.digital.nhs.uk/A/B/data.csv", "text": "Data csv 6 MB"},
        {"href": "https://files.digital.nhs.uk/A/B/pre-release.pdf", "text": "Pre-release pdf"},
        {"href": "https://example.test/other.csv", "text": "Other host"},
        {"href": "https://files.digital.nhs.uk/A/B/data.csv", "text": "Duplicate"},
        {"href": "https://files.digital.nhs.uk/A/B/workbook.xlsx", "text": "Workbook xlsx 1 MB"},
    ]
    links = nhs_digital.data_file_links(file_anchors)
    assert [link.url for link in links] == [
        "https://files.digital.nhs.uk/A/B/data.csv",
        "https://files.digital.nhs.uk/A/B/workbook.xlsx",
    ]
    assert links[0].size_hint == 6 * 1024 * 1024
    assert links[1].size_hint == 1024 * 1024

    edition_url = series_url + "/september-2026"
    children = nhs_digital.child_data_pages(
        [
            {"href": edition_url + "/datasets", "text": "Data sets"},
            {"href": edition_url + "/referrals", "text": "Referrals"},
            {"href": edition_url + "/datasets", "text": "Duplicate"},
        ],
        edition_url,
    )
    assert children == [edition_url + "/datasets"]
    assert nhs_digital.edition_period("Appointments in General Practice, September 2026", "september-2026").label == "2026-09"
    assert nhs_digital.edition_period("Hospital Outpatient Activity 2025-26", "2025-26").label == "2025-26"

    # The mirror fallback keeps canonical digital.nhs.uk URLs for parsing and
    # for the source URL recorded against each dataset.
    url = "https://digital.nhs.uk/data-and-information/publications/statistical/appointments-in-general-practice"
    assert nhs_digital.proxy_page_url(url) == (
        "https://nhsd-proxy.openprescribing.net/data-and-information/publications/statistical/appointments-in-general-practice"
    )
    mirror_anchors = [
        {
            "href": "https://nhsd-proxy.openprescribing.net/data-and-information/publications/statistical/appointments-in-general-practice/october-2026",
            "text": "October 2026",
            "section": "Latest statistics",
        },
        {
            "href": "https://files.digital.nhs.uk/C6/20B72B/National_Overview.csv",
            "text": "National overview",
            "section": "Resources",
        },
    ]
    rewritten = nhs_digital.canonicalise_anchors(mirror_anchors)
    assert rewritten[0]["href"] == (
        "https://digital.nhs.uk/data-and-information/publications/statistical/appointments-in-general-practice/october-2026"
    )
    assert rewritten[1]["href"] == "https://files.digital.nhs.uk/C6/20B72B/National_Overview.csv"


def test_nhs_digital_mirror_plain_http_fallback(monkeypatch):
    canonical = (
        "https://digital.nhs.uk/data-and-information/publications/statistical/"
        "hospital-admitted-patient-care-activity"
    )
    edition = canonical + "/2025-26"
    mirror = (
        "https://nhsd-proxy.openprescribing.net/data-and-information/publications/"
        "statistical/hospital-admitted-patient-care-activity"
    )
    html = f"""
    <html><head><title>Hospital Admitted Patient Care Activity</title></head>
    <body>
      <h1>Hospital Admitted Patient Care Activity</h1>
      <p>Official statistics</p>
      <h2>Latest statistics</h2>
      <a href="{edition.replace('https://digital.nhs.uk', '')}">2025-26</a>
      <h2>Resources</h2>
      <a href="https://files.digital.nhs.uk/AA/BB/admi.csv">Data CSV <span>1 MB</span></a>
    </body></html>
    """
    calls = []

    class FakeResponse:
        status_code = 200
        text = html

    def fake_get(url, **kwargs):
        calls.append(url)
        return FakeResponse()

    monkeypatch.setattr(nhs_digital.requests, "get", fake_get)
    browser = object.__new__(nhs_digital.PlaywrightBrowser)
    browser.proxy_base = nhs_digital.DISCOVERY_PROXY_BASE
    browser.use_proxy = False
    browser.proxy_pages = 0
    browser.proxy_http_pages = 0
    browser.timeout_ms = 60000
    browser.log = lambda message: None

    def blocked_load(url, **kwargs):
        raise nhs_digital.BrowserBlocked(
            "Cloudflare/WAF browser challenge did not clear (HTTP 403, title 'Just a moment...')"
        )

    browser._load_page = blocked_load
    data = browser.get_page(canonical)
    assert calls == [mirror]
    assert browser.use_proxy is True
    assert browser.proxy_pages == 1
    assert browser.proxy_http_pages == 1
    assert data["h1"] == "Hospital Admitted Patient Care Activity"
    latest = next(anchor for anchor in data["anchors"] if anchor["text"] == "2025-26")
    assert latest["section"] == "Latest statistics"
    assert latest["href"] == edition
    resource = next(anchor for anchor in data["anchors"] if anchor["text"].startswith("Data CSV"))
    assert resource["section"] == "Resources"
    assert resource["href"] == "https://files.digital.nhs.uk/AA/BB/admi.csv"


def _fake_nhs_digital_browser(series_slug, edition_slug, edition_anchors, payloads):
    series_url = f"{nhs_digital.BASE_URL}/{series_slug}"
    edition_url = f"{series_url}/{edition_slug}"

    class FakeBrowserFetcher:
        def __init__(self):
            self.requests_made = 0

        def download(self, url, target, *, max_bytes=None):
            from nhs_public_data.http import FileTooLarge

            payload = payloads[url]
            if max_bytes and len(payload) > max_bytes:
                raise FileTooLarge(url, len(payload), max_bytes)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            import hashlib

            return {
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
                "etag": '"fake"',
                "last_modified": None,
            }

        def download_conditional(self, url, target, *, etag=None, last_modified=None, max_bytes=None):
            return 304, None

    class FakeBrowser:
        def __init__(self):
            self.requests_made = 0
            self.fetcher = FakeBrowserFetcher()
            self.pages = {
                series_url: {
                    "title": "Test series",
                    "h1": "Test series",
                    "text": "",
                    "anchors": [
                        {
                            "href": edition_url,
                            "text": f"Test series, {edition_slug}",
                            "section": "Latest statistics",
                        }
                    ],
                },
                edition_url: {
                    "title": "Test edition",
                    "h1": "Test edition",
                    "text": "",
                    "anchors": edition_anchors,
                },
            }

        def get_page(self, url):
            self.requests_made += 1
            return self.pages[url]

        def close(self):
            pass

    return FakeBrowser(), series_url, edition_url


def test_nhs_digital_collect_parses_csv_and_keeps_licence(tmp_path):
    from nhs_public_data.core import Collector, Options

    series_slug = "test-series"
    file_url = "https://files.digital.nhs.uk/AA/BB/test-data.csv"
    payloads = {file_url: b"Org Code,Org Name,Value\nR1A,Trust Alpha,12\n"}
    browser, _, edition_url = _fake_nhs_digital_browser(
        series_slug,
        "2025-26",
        [{"href": file_url, "text": "Test data csv 1 KB", "section": "Resources"}],
        payloads,
    )
    options = Options(
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        sources=("nhs-digital",),
        delay=0,
    )
    writer = DatasetWriter(tmp_path)
    collector = Collector(options, writer=writer, log=lambda message: None)
    report = nhs_digital.collect(
        collector,
        browser=browser,
        series=[
            {
                "work_area": "hospital-activity",
                "slug": series_slug,
                "title": "Test series",
                "update_rhythm": "annual",
            }
        ],
    )
    parts = writer.close()
    assert report["status"] == "ok"
    assert report["rows"] == 1
    assert report["license"] == "Open Government Licence v3.0 (OGL)"
    assert report["method"] == "playwright-chromium"
    assert report["series"][0]["edition_url"] == edition_url
    assert report["files"][0]["status"] == "ok"
    assert report["files"][0]["rows"] == 1
    assert collector.rows_by_source["nhs-digital"] == 1
    raw = collector.raw_entries()
    assert raw and raw[0]["url"] == file_url
    assert raw[0]["sha256"] and raw[0]["fetched_at"]
    assert len(parts) == 1
    manifest = __import__("nhs_public_data.report", fromlist=["build_manifest"]).build_manifest(
        run_date="2026-12-16T00:00:00Z",
        dataset_path="data/tidy",
        dataset_sha256="abc",
        dataset_bytes=10,
        dataset_files=[],
        rows=1,
        datasets=list(collector.datasets.values()),
        source_reports=[report],
    )
    assert manifest["sources"]["nhs-digital"]["license"] == "Open Government Licence v3.0 (OGL)"
    assert manifest["datasets"][0]["license"] == "Open Government Licence v3.0 (OGL)"


def test_nhs_digital_records_blocked_and_oversize_files(tmp_path):
    from nhs_public_data.core import Collector, Options

    series_slug = "test-series"
    blocked_url = "https://files.digital.nhs.uk/CC/DD/blocked.csv"
    big_url = "https://files.digital.nhs.uk/EE/FF/big.csv"
    payloads = {big_url: b"x" * 5000}
    browser, series_url, _ = _fake_nhs_digital_browser(
        series_slug,
        "2025-26",
        [
            {"href": blocked_url, "text": "Blocked csv 1 KB", "section": "Resources"},
            {"href": big_url, "text": "Big csv 5 KB", "section": "Resources"},
        ],
        payloads,
    )

    original_download = browser.fetcher.download

    def blocked_download(url, target, *, max_bytes=None):
        from nhs_public_data.sources.nhs_digital import BrowserBlocked

        if url == blocked_url:
            raise BrowserBlocked(f"HTTP 403 browser challenge or access block for {url}")
        return original_download(url, target, max_bytes=max_bytes)

    browser.fetcher.download = blocked_download
    options = Options(
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        sources=("nhs-digital",),
        delay=0,
        nhs_digital_max_file_mb=0.001,
        nhs_digital_http_fallback=False,
    )
    writer = DatasetWriter(tmp_path)
    collector = Collector(options, writer=writer, log=lambda message: None)
    report = nhs_digital.collect(
        collector,
        browser=browser,
        series=[
            {
                "work_area": "hospital-activity",
                "slug": series_slug,
                "title": "Test series",
                "update_rhythm": "annual",
            }
        ],
    )
    writer.close()
    assert report["status"] == "failed"
    assert report["rows"] == 0
    assert report["blocked"][0]["kind"] == "file"
    assert report["blocked"][0]["url"] == blocked_url
    assert "403" in report["blocked"][0]["reason"]
    statuses = {item["url"]: item["status"] for item in report["files"]}
    assert statuses[blocked_url] == "failed"
    assert statuses[big_url] == "skipped_oversize"
    assert report["files_blocked"] == 1
    blocked_file = next(item for item in report["files"] if item["url"] == blocked_url)
    assert blocked_file["blocked"] is True
    assert "403" in blocked_file["error"]


def test_nhs_digital_parses_all_rows_without_row_cap(tmp_path):
    from nhs_public_data.core import Collector, Options

    series_slug = "test-series"
    big_url = "https://files.digital.nhs.uk/AA/BB/big.csv"
    small_url = "https://files.digital.nhs.uk/AA/BB/small.csv"
    metadata_url = "https://files.digital.nhs.uk/AA/BB/metadata.csv"
    payloads = {
        big_url: b"Org Code,Org Name,Value,Value2\nR1A,Alpha,1,2\nR1B,Beta,3,4\nR1C,Gamma,5,6\n",
        small_url: b"Org Code,Org Name,Value\nR1D,Delta,7\n",
        metadata_url: b"Code,Description\nA,Some reference text\n",
    }
    browser, _, _ = _fake_nhs_digital_browser(
        series_slug,
        "2025-26",
        [
            {"href": big_url, "text": "Big csv 1 KB", "section": "Resources"},
            {"href": small_url, "text": "Small csv 1 KB", "section": "Resources"},
            {"href": metadata_url, "text": "Metadata csv 1 KB", "section": "Resources"},
        ],
        payloads,
    )
    options = Options(
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        sources=("nhs-digital",),
        delay=0,
    )
    writer = DatasetWriter(tmp_path)
    collector = Collector(options, writer=writer, log=lambda message: None)
    report = nhs_digital.collect(
        collector,
        browser=browser,
        series=[
            {
                "work_area": "hospital-activity",
                "slug": series_slug,
                "title": "Test series",
                "update_rhythm": "annual",
            }
        ],
    )
    writer.close()
    by_url = {item["url"]: item for item in report["files"]}
    assert by_url[big_url]["status"] == "ok"
    assert by_url[big_url]["rows"] == 6
    assert "capped" not in by_url[big_url]
    assert by_url[small_url]["status"] == "ok"
    assert by_url[small_url]["rows"] == 1
    assert by_url[metadata_url]["status"] == "empty"
    assert "metadata or reference file" in by_url[metadata_url]["note"]
    assert report["rows"] == 7
    assert "file_row_cap" not in report
    assert "files_capped" not in report
    assert "nhs-digital" not in collector.source_caps
    assert collector.capped_rows["nhs-digital"] == 0
    assert any("no per-file row cap" in note.lower() for note in report["notes"])


def test_nhs_digital_http_fallback_after_browser_block(tmp_path):
    from nhs_public_data.core import Collector, Options

    series_slug = "test-series"
    blocked_url = "https://files.digital.nhs.uk/CC/DD/blocked.csv"
    payloads = {blocked_url: b"Org Code,Org Name,Value\nR1A,Trust Alpha,12\n"}
    browser, _, _ = _fake_nhs_digital_browser(
        series_slug,
        "2025-26",
        [{"href": blocked_url, "text": "Blocked csv 1 KB", "section": "Resources"}],
        payloads,
    )

    def blocked_download(url, target, *, max_bytes=None):
        from nhs_public_data.sources.nhs_digital import BrowserBlocked

        raise BrowserBlocked(f"HTTP 503 browser challenge or access block for {url}")

    browser.fetcher.download = blocked_download
    options = Options(
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        sources=("nhs-digital",),
        delay=0,
    )
    writer = DatasetWriter(tmp_path)
    collector = Collector(options, writer=writer, log=lambda message: None)
    collector.fetcher = FakeFetcher(payloads=payloads)
    report = nhs_digital.collect(
        collector,
        browser=browser,
        series=[
            {
                "work_area": "hospital-activity",
                "slug": series_slug,
                "title": "Test series",
                "update_rhythm": "annual",
            }
        ],
    )
    writer.close()
    assert report["rows"] == 1
    assert report["blocked"] == []
    assert report["files"][0]["status"] == "ok"
    assert report["files"][0]["download_route"] == "http-fallback"
    assert report["fallback_downloads"][0]["url"] == blocked_url
    assert "503" in report["fallback_downloads"][0]["reason"]
    assert any("plain HTTP streaming fallback" in note for note in report["notes"])


def test_compare_state_detects_changes_and_regressions():
    previous = {
        "sources": {"nhs-england": {"status": "ok", "rows": 100}},
        "datasets": {
            "nhs-england|ae|ae|2026-09": {
                "status": "ok",
                "rows": 100,
                "files": {"https://x/ae.csv": "sha1"},
            },
            "nhs-england|beds|beds|2026-09": {
                "status": "ok",
                "rows": 50,
                "files": {"https://x/beds.csv": "sha2"},
            },
            "nhs-england|weekly|weekly|2026-11": {
                "status": "ok",
                "rows": 10,
                "files": {"https://x/weekly-old.csv": "sha3"},
            },
            "nhs-england|retired|retired|2026-09": {
                "status": "ok",
                "rows": 10,
                "files": {"https://x/retired.csv": "sha4"},
            },
        },
    }
    current = {
        "sources": {"nhs-england": {"status": "ok", "rows": 60}},
        "datasets": {
            "nhs-england|ae|ae|2026-09": {
                "status": "ok",
                "rows": 20,
                "files": {"https://x/ae.csv": "sha1-new"},
            },
            "nhs-england|beds|beds|2026-09": {
                "status": "failed",
                "rows": 0,
                "files": {},
            },
            "nhs-england|weekly|weekly|2026-12": {
                "status": "ok",
                "rows": 10,
                "files": {"https://x/weekly-new.csv": "sha5"},
            },
        },
    }
    changes = compare_state(previous, current)
    assert any(item["url"] == "https://x/ae.csv" for item in changes["changed_files"])
    assert len(changes["row_changes"]) == 2
    reasons = [item["reason"] for item in changes["regressions"]]
    assert any("dropped" in reason for reason in reasons)
    assert any("now failed" in reason for reason in reasons)
    assert any("retired|retired" in item["dataset"] for item in changes["regressions"])
    assert not any("weekly|weekly" in item["dataset"] for item in changes["regressions"])
    assert [item["dataset"] for item in changes["superseded_datasets"]] == [
        "nhs-england|weekly|weekly|2026-11"
    ]


def test_state_manifest_and_writer(tmp_path):
    stat = DatasetStat(
        source="nhs-england",
        area="ae",
        dataset="ae",
        period="2026-09",
        rows=2,
        rows_in=2,
        metrics={"M1", "M2"},
        source_urls=["https://x/ae.csv"],
        file_sha256=["abc"],
        gaps={"blank cell": 1},
        status="ok",
        area_url="https://example.test/area",
    )
    writer = DatasetWriter(tmp_path)
    writer.write({"source": "nhs-england", "area": "ae", "dataset": "ae", "period": "2026-09", "value": "1"})
    writer.write({"source": "nhs-england", "area": "ae", "dataset": "ae", "period": "2026-09", "value": "0"})
    parts = writer.close()
    assert len(parts) == 1
    assert parts[0]["rows"] == 2
    assert parts[0]["path"].endswith(".parquet")
    assert (tmp_path / "tidy" / str(parts[0]["path"])).exists()
    import pyarrow.parquet as pq

    table = pq.read_table(tmp_path / "tidy" / str(parts[0]["path"]))
    assert table.num_rows == 2
    assert table.column("value").to_pylist() == [1.0, 0.0]
    state = build_state([stat], [{"source": "nhs-england", "status": "ok", "rows": 2}], updated_at="now")
    assert state["datasets"]["nhs-england|ae|ae|2026-09"]["files"] == {"https://x/ae.csv": "abc"}
    assert state["sources"]["nhs-england"]["rows"] == 2


def test_compare_state_treats_quarter_within_year_as_superseded():
    previous = {
        "sources": {"ukhsa": {"status": "ok"}},
        "datasets": {
            "ukhsa|screening|kpis|2026-27": {
                "source": "ukhsa",
                "area": "screening",
                "dataset": "kpis",
                "period": "2026-27",
                "status": "ok",
                "rows": 100,
                "files": {"https://x/kpis.ods": "abc"},
            }
        },
    }
    current = {
        "sources": {"ukhsa": {"status": "ok"}},
        "datasets": {
            "ukhsa|screening|kpis|2026-27 Q1": {
                "source": "ukhsa",
                "area": "screening",
                "dataset": "kpis",
                "period": "2026-27 Q1",
                "status": "ok",
                "rows": 100,
                "files": {"https://x/kpis.ods": "abc"},
            }
        },
    }
    changes = compare_state(previous, current)
    assert changes["regressions"] == []
    assert changes["disappeared_datasets"] == ["ukhsa|screening|kpis|2026-27"]
    assert changes["superseded_datasets"] == [
        {
            "dataset": "ukhsa|screening|kpis|2026-27",
            "replaced_by": ["ukhsa|screening|kpis|2026-27 Q1"],
        }
    ]


def test_summary_counts_skipped_oversize_across_sources():
    files = [
        {"status": "ok"},
        {"status": "skipped_oversize"},
        {"status": "failed"},
    ]
    source_reports = [
        {
            "source": "ons",
            "datasets": [
                {
                    "dataset": "mid-year-pop-est",
                    "status": "skipped",
                    "notes": ["CSV is 68413226 bytes, over the file guard"],
                    "files": [],
                },
                {
                    "dataset": "already-listed",
                    "status": "skipped",
                    "notes": ["CSV is 68413226 bytes, over the file guard"],
                    "files": [{"status": "skipped_oversize"}],
                },
            ],
        },
        {
            "source": "nhsbsa",
            "packages": [
                {
                    "skipped_resources": [
                        {"reason": "size 438009921 bytes is over the file guard"},
                        {"reason": "size 999 bytes is over the file guard"},
                        {"reason": "older resource; newest per series is used"},
                    ]
                }
            ],
        },
    ]
    # 1 file-status skipped_oversize (also referenced by an ONS dataset, not double-counted)
    # + 1 ONS skipped dataset + 2 NHSBSA resources over the guard = 4.
    assert _count_skipped_oversize(source_reports, files) == 4


def test_file_cache_checksum_and_conditional_reuse(tmp_path):
    url = "https://example.test/data.csv"
    fetcher = FakeFetcher(payloads={url: b"a,b\n1,2\n"})
    cache = FileCache(tmp_path / "cache", revalidate=True)
    first = cache.fetch(fetcher, source="test", url=url)
    assert first.from_cache is False
    assert first.bytes == 8
    assert first.sha256
    # Second fetch sends a conditional request; a 304 means the cached copy is kept.
    fetcher._conditional_response = (304, None)
    second = cache.fetch(fetcher, source="test", url=url)
    assert second.from_cache is True
    assert second.sha256 == first.sha256
    assert fetcher.download_calls == 1
    assert fetcher.conditional_calls == 1
    # A changed file is written and marked changed.
    fetcher._conditional_response = (200, b"a,b\n1,3\n")
    third = cache.fetch(fetcher, source="test", url=url)
    assert third.changed is True
    assert third.sha256 != first.sha256
    assert cache.path_for("test", url).read_bytes() == b"a,b\n1,3\n"


def test_fad_page_sharding_covers_every_page_once(monkeypatch):
    pages = [
        {"url": f"https://example.test/page-{index}", "adapter": "govuk" if index % 4 == 0 else "html"}
        for index in range(12)
    ]
    monkeypatch.setenv("FAD_PAGE_EXCLUDE", "govuk")
    monkeypatch.setenv("FAD_PAGE_SHARD_TOTAL", "3")
    expected = [item for item in pages if item["adapter"] != "govuk"]
    selected = []
    for shard_index in range(3):
        monkeypatch.setenv("FAD_PAGE_SHARD_INDEX", str(shard_index))
        part = fad_england._select_page_definitions(pages)
        assert part == [item for position, item in enumerate(expected) if position % 3 == shard_index]
        selected.extend(item["url"] for item in part)
    assert sorted(selected) == sorted(item["url"] for item in expected)
    assert len(selected) == len(set(selected))

    monkeypatch.setenv("FAD_PAGE_SHARD_INDEX", "3")
    with pytest.raises(ValueError):
        fad_england._select_page_definitions(pages)
