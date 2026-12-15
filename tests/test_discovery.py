import json
import zipfile
from pathlib import Path

from nhs_public_data.core import DatasetWriter
from nhs_public_data.http import Fetcher, FileCache
from nhs_public_data.normalize import RowContext
from nhs_public_data.periods import parse_period
from nhs_public_data.report import build_state, compare_state
from nhs_public_data.sources import cqc, nhs_digital, nhsbsa, nhse, ons
from nhs_public_data.core import DatasetStat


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
    assert not ons.is_health_dataset("population-estimates", "Population estimates for England and Wales")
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


def test_nhs_digital_unsourceable_is_reported():
    class BlockedFetcher:
        def get_text(self, url, **kwargs):
            from nhs_public_data.http import FetchError

            raise FetchError(f"HTTP 403 for {url}")

    class FakeCollector:
        fetcher = BlockedFetcher()
        log = staticmethod(lambda message: None)

    report = nhs_digital.collect(FakeCollector())
    assert report["status"] == "unsourceable"
    assert "403" in report["error"]
    assert report["notes"]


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
        },
    }
    changes = compare_state(previous, current)
    assert any(item["url"] == "https://x/ae.csv" for item in changes["changed_files"])
    assert len(changes["row_changes"]) == 2
    reasons = [item["reason"] for item in changes["regressions"]]
    assert any("dropped" in reason for reason in reasons)
    assert any("now failed" in reason for reason in reasons)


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
