import io
import zipfile

import pytest

from nhs_public_data.normalize import (
    SCHEMA_COLUMNS,
    RowContext,
    format_number,
    iter_ods_events,
    parse_number,
    process_file,
    process_table,
)
from nhs_public_data.periods import parse_period


def context(**kwargs):
    period = kwargs.pop("period", parse_period("2026-09"))
    return RowContext(
        source="nhs-england",
        area="ae-waiting-times-and-activity",
        dataset="ae-test",
        period=period,
        source_url="https://example.test/ae.csv",
        sha256="abc123",
        fetched_at="2026-12-15T00:00:00Z",
        **kwargs,
    )


def test_parse_number_rules():
    assert parse_number("1,234") == 1234.0
    assert parse_number("0") == 0.0
    assert parse_number("(5)") == -5.0
    assert parse_number("£12.5") == 12.5
    assert parse_number("85%") == 85.0
    assert parse_number("-") is None
    assert parse_number("") is None
    assert parse_number("NA") is None
    assert parse_number("[c]") is None
    assert parse_number("suppressed") is None
    assert parse_number("Good") is None
    assert format_number(1234.0) == "1234"
    assert format_number(0.0) == "0"


def test_process_table_long_schema_and_gaps():
    rows = [
        ["NHS England A&E", "", "", "", ""],
        ["Trust Code", "Trust Name", "Month", "Attendances", "Waiting %"],
        ["R1A", "Trust Alpha", "2026-09", "1,200", "85.5%"],
        ["R1B", "Trust Beta", "2026-09", "0", "-"],
        ["R1C", "Trust Gamma", "2026-09", "", "NA"],
        ["R1D", "Trust Delta", "2026-09", "[c]", "90%"],
    ]
    emitted = []
    result = process_table("test", (row for row in rows), context(), emitted.append)
    assert result.rows_out == 4
    assert result.rows_in == 4
    assert result.gaps.get("blank cell") == 1
    assert result.gaps.get("marker '-' in the source") == 1
    assert result.gaps.get("marker 'NA' in the source") == 1
    assert result.gaps.get("marker '[c]' in the source") == 1
    for row in emitted:
        assert tuple(row.keys()) == SCHEMA_COLUMNS
        assert row["source"] == "nhs-england"
        assert row["period"] == "2026-09"
        assert row["period_type"] == "month"
        assert row["org_code"].startswith("R1")
        assert row["geography_level"] == "trust"
        assert row["source_url"] == "https://example.test/ae.csv"
        assert row["source_file_sha256"] == "abc123"
    alpha = [row for row in emitted if row["org_code"] == "R1A"]
    assert {row["metric"] for row in alpha} == {"Attendances", "Waiting %"}
    attendance = next(row for row in alpha if row["metric"] == "Attendances")
    assert attendance["value"] == "1200"
    assert attendance["unit"] == "count"
    percent = next(row for row in alpha if row["metric"] == "Waiting %")
    assert percent["value"] == "85.5"
    assert percent["unit"] == "percent"
    # A published zero stays zero and is not confused with a blank.
    beta_zero = next(row for row in emitted if row["org_code"] == "R1B")
    assert beta_zero["value"] == "0"
    # No invented row for the blank/marker cells.
    assert all(row["value"] != "0" or row["org_code"] == "R1B" for row in emitted)


def test_process_table_uses_label_column_and_row_period():
    rows = [
        ["Org Code", "Org Name", "Financial Year", "Metric", "Value"],
        ["R1A", "Trust Alpha", "2025/26", "Admissions", "12"],
        ["R1A", "Trust Alpha", "2025/26", "Discharges", "9"],
    ]
    emitted = []
    result = process_table("test", iter(rows), context(), emitted.append)
    assert result.rows_out == 2
    assert [row["metric"] for row in emitted] == ["Admissions", "Discharges"]
    assert [row["value"] for row in emitted] == ["12", "9"]
    assert emitted[0]["period"] == "2025-26"
    assert emitted[0]["period_type"] == "year"


def test_missing_period_is_skipped_not_guessed():
    rows = [["Org Code", "Org Name", "Value"], ["R1A", "Trust Alpha", "12"]]
    emitted = []
    result = process_table("test", iter(rows), context(period=None), emitted.append)
    assert result.rows_out == 0
    assert result.gaps.get("no period for row") == 1


def test_extra_dimensions_go_to_json():
    rows = [
        ["Org Code", "Org Name", "Region", "Service", "Value"],
        ["R1A", "Trust Alpha", "North West", "Adult", "7"],
    ]
    emitted = []
    process_table("test", iter(rows), context(), emitted.append)
    assert len(emitted) == 1
    assert '"Region":"North West"' in emitted[0]["dimensions"]
    assert '"Service":"Adult"' in emitted[0]["dimensions"]


def test_csv_file_process(tmp_path):
    path = tmp_path / "sample.csv"
    path.write_text(
        "Org Code,Org Name,Month,Value\nR1A,Trust Alpha,2026-09,10\nR1B,Trust Beta,2026-09,NA\n",
        encoding="utf-8",
    )
    emitted = []
    result = process_file(path, context(), emitted.append)
    assert result.error is None
    assert result.rows_out == 1
    assert result.gaps.get("marker 'NA' in the source") == 1
    assert emitted[0]["value"] == "10"


def _tiny_ods(path, content_xml: str):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", content_xml)
        archive.writestr(
            "META-INF/manifest.xml",
            '<?xml version="1.0"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
            '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>',
        )


def test_ods_streaming_and_repeated_cells(tmp_path):
    content = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
 <office:body><office:spreadsheet>
  <table:table table:name="Data">
   <table:table-row><table:table-cell office:value-type="string"><text:p>Org Code</text:p></table:table-cell>
    <table:table-cell office:value-type="string"><text:p>Org Name</text:p></table:table-cell>
    <table:table-cell office:value-type="string"><text:p>Value</text:p></table:table-cell>
    <table:table-cell table:number-columns-repeated="50"/></table:table-row>
   <table:table-row><table:table-cell office:value-type="string"><text:p>R1A</text:p></table:table-cell>
    <table:table-cell office:value-type="string"><text:p>Alpha</text:p></table:table-cell>
    <table:table-cell office:value-type="float" office:value="4"><text:p>4</text:p></table:table-cell>
    <table:table-cell table:number-columns-repeated="50"/></table:table-row>
   <table:table-row table:number-rows-repeated="1000000"><table:table-cell table:number-columns-repeated="60"/></table:table-row>
  </table:table>
  <table:table table:name="Other"><table:table-row><table:table-cell><text:p>Ignore</text:p></table:table-cell></table:table-row></table:table>
 </office:spreadsheet></office:body></office:document-content>"""
    path = tmp_path / "sample.ods"
    _tiny_ods(path, content)
    events = list(iter_ods_events(path))
    starts = [event for event in events if event[0] == "start"]
    rows = [event for event in events if event[0] == "row"]
    assert [event[1] for event in starts] == ["Data", "Other"]
    assert len(rows) == 3
    assert rows[1][2][:3] == ["R1A", "Alpha", "4"]

    emitted = []
    result = process_file(path, context(), emitted.append)
    assert result.error is None
    assert result.rows_out == 1
    assert emitted[0]["org_code"] == "R1A"
    assert emitted[0]["value"] == "4"


def test_zip_csv_is_streamed(tmp_path):
    path = tmp_path / "sample.zip"
    payload = "Org Code,Org Name,Value\nR1A,Alpha,3\n"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("table.csv", payload)
    emitted = []
    result = process_file(path, context(), emitted.append)
    assert result.rows_out == 1
    assert emitted[0]["value"] == "3"


def test_zip_xlsx_member_is_parsed(tmp_path):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    sheet.append(["Org Code", "Org Name", "Value"])
    sheet.append(["R1A", "Alpha", 4])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    path = tmp_path / "workbooks.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("table.xlsx", buffer.getvalue())
    emitted = []
    result = process_file(path, context(), emitted.append)
    assert result.error is None
    assert result.rows_out == 1
    assert emitted[0]["value"] == "4"


def test_xlsx_with_broken_print_titles_name_is_parsed(tmp_path):
    from openpyxl import Workbook, load_workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    sheet.append(["Org Code", "Org Name", "Value"])
    sheet.append(["R1A", "Alpha", 4])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    broken_xml = '<definedNames><definedName name="_xlnm.Print_Titles" localSheetId="0">#N/A</definedName></definedNames>'
    patched = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as source, zipfile.ZipFile(
        patched, "w", zipfile.ZIP_DEFLATED
    ) as target:
        for info in source.infolist():
            payload = source.read(info)
            if info.filename == "xl/workbook.xml":
                xml = payload.decode("utf-8")
                if "<calcPr" in xml:
                    xml = xml.replace("<calcPr", broken_xml + "<calcPr", 1)
                else:
                    xml = xml.replace("</workbook>", broken_xml + "</workbook>")
                payload = xml.encode("utf-8")
            target.writestr(info, payload)
    path = tmp_path / "broken.xlsx"
    path.write_bytes(patched.getvalue())
    with pytest.raises(ValueError):
        load_workbook(path, read_only=True, data_only=True)
    emitted = []
    result = process_file(path, context(), emitted.append)
    assert result.error is None
    assert result.rows_out == 1
    assert emitted[0]["value"] == "4"


def test_large_csv_field_is_accepted(tmp_path):
    path = tmp_path / "large_field.csv"
    big_text = "x" * 200_000
    path.write_text(
        "Org Code,Org Name,Value,Notes\n"
        f"R1A,Trust Alpha,10,{big_text}\n",
        encoding="utf-8",
    )
    emitted = []
    result = process_file(path, context(), emitted.append)
    assert result.error is None
    assert result.rows_out == 1
    assert emitted[0]["value"] == "10"


def test_numeric_named_column_with_many_markers_is_metric():
    rows = [["Org Code", "Org Name", "COVERAGE_COUNT"]]
    for i in range(1, 251):
        value = str(i) if i <= 10 else "*"
        rows.append([f"R{i:03d}", f"Trust {i}", value])
    emitted = []
    result = process_table("test", iter(rows), context(), emitted.append)
    assert result.rows_out == 10
    assert result.gaps.get("marker '*' in the source") == 240
    assert emitted[0]["metric"] == "COVERAGE_COUNT"


def test_alias_mapping_for_ons_columns():
    rows = [["v4_2", "yyyy-qq", "Geography", "uk-only"], ["7.5", "2023-q1", "United Kingdom", "K02000001"]]
    emitted = []
    result = process_table(
        "test",
        iter(rows),
        context(column_aliases={"v4_2": "Percentage", "uk-only": "Geography code"}),
        emitted.append,
    )
    assert result.rows_out == 1
    assert emitted[0]["metric"] == "Percentage"
    assert emitted[0]["period"] == "2023 Q1"
    assert emitted[0]["org_code"] == "K02000001"
