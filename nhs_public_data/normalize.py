"""Normalise published tables into one tidy long schema.

Rules:
* One row is one published value for one organisation, metric and period.
* A blank, dash, NA, [c] or other placeholder is "not reported". It is left
  out and counted as a gap. It is never written as zero.
* A published zero stays zero.
* Nothing is filled in or guessed. A missing period means the row is skipped.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator

from .periods import Period, parse_period

SCHEMA_COLUMNS: tuple[str, ...] = (
    "source",
    "area",
    "dataset",
    "period",
    "period_start",
    "period_end",
    "period_type",
    "org_code",
    "org_name",
    "geography_level",
    "metric",
    "dimensions",
    "value",
    "value_text",
    "unit",
    "source_url",
    "source_file_sha256",
    "fetched_at",
)

NULL_MARKERS = frozenset(
    {
        "",
        "-",
        "--",
        ".",
        "..",
        "na",
        "n/a",
        "nan",
        "null",
        "none",
        "x",
        ":",
        "*",
        "[c]",
        "[x]",
        "c",
        "suppressed",
        "not available",
        "not applicable",
        "not reported",
        "did not submit",
        "[z]",
        "z",
        "not known",
        "unknown",
    }
)

CODE_HEADERS = {
    "orgcode",
    "organisationcode",
    "organizationcode",
    "providercode",
    "trustcode",
    "odscode",
    "locationcode",
    "locationodscode",
    "practicecode",
    "sitecode",
    "establishmentcode",
    "code",
}
NAME_HEADERS = {
    "orgname",
    "organisationname",
    "organizationname",
    "providername",
    "trustname",
    "locationname",
    "practicename",
    "sitename",
    "name",
    "organisation",
    "organization",
    "provider",
}
LABEL_HEADERS = {"metric", "metrics", "measure", "measures", "indicator", "indicators", "category", "breakdown"}
PERIOD_HEADERS = {"period", "month", "date", "year", "reportingperiod", "financiallyear", "financialyear", "time", "yearmonth", "monthyear", "yyyyqq", "yyyymm", "calendarmonth", "calendaryear", "calendaryears"}
GENERIC_VALUE_HEADERS = {"value", "val", "count", "number", "total", "figure", "figures", "data"}
DIMENSION_HINTS = (
    "region",
    "icb",
    "integratedcareboard",
    "localauthority",
    "area",
    "geography",
    "country",
    "nation",
    "county",
    "district",
    "healthboard",
    "stp",
    "ccg",
    "sublocation",
    "sub-location",
    "ward",
    "service",
    "sector",
    "type",
    "group",
    "age",
    "sex",
    "gender",
    "ethnicity",
    "domain",
    "status",
    "category",
    "breakdown",
    "orgtype",
    "organisationtype",
)
IGNORED_HEADER_PARTS = ("address", "postcode", "post code", "phone", "website", "url", "notes", "comment")

UNIT_MARKERS: tuple[tuple[str, str], ...] = (
    ("per 100,000", "per 100,000"),
    ("per 100000", "per 100,000"),
    ("per 10,000", "per 10,000"),
    ("per 10000", "per 10,000"),
    ("per 1,000", "per 1,000"),
    ("per 1000", "per 1,000"),
    ("£000", "GBP thousand"),
    ("£m", "GBP million"),
    ("gbp", "GBP"),
    ("£", "GBP"),
    ("percent", "percent"),
    ("percentage", "percent"),
    ("%", "percent"),
    ("(days)", "days"),
    ("(weeks)", "weeks"),
    ("(years)", "years"),
    ("(hours)", "hours"),
    ("(minutes)", "minutes"),
)

NUMBER_RE = re.compile(r"^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$")


# Some published CSVs contain very long free-text fields (for example embedded
# notes or lists). The Python csv default 128 KiB field limit stops with
# "field larger than field limit". Raise it for the collector process.
try:
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
except (OverflowError, ValueError):
    pass


def clean(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).replace("\u00a0", " ").replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", text).strip()


def compact(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


def slug(value: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return text or "value"


def published_text(value: object) -> str:
    text = clean(value)
    return "" if text.lower() in NULL_MARKERS else text


def parse_number(value: object) -> float | None:
    """A published number, or None when the cell is not a number/not reported."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return float(value)
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if hasattr(value, "to_eng_string") and not isinstance(value, (str, bytes)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    text = clean(value)
    if not text or text.lower() in NULL_MARKERS:
        return None
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    text = (
        text.replace(",", "")
        .replace(" ", "")
        .replace("%", "")
        .replace("£", "")
        .replace("$", "")
        .replace("\u2212", "-")
    )
    if not NUMBER_RE.match(text):
        return None
    number = float(text)
    if math.isnan(number) or math.isinf(number):
        return None
    return -number if negative else number


def format_number(number: float) -> str:
    if number == 0:
        return "0"
    if float(number).is_integer() and abs(number) < 1e16:
        return str(int(number))
    return repr(float(number))


def unit_for(header: str) -> tuple[str | None, str | None]:
    text = header.lower()
    for marker, unit in UNIT_MARKERS:
        if marker in text:
            return unit, "header"
    return None, None


def infer_geography_level(header: str) -> str:
    key = compact(header)
    if "sublocation" in key or "sublocation" in key:
        return "sub_location"
    if "integratedcareboard" in key or key.startswith("icb"):
        return "icb"
    if "clinicalcommissioninggroup" in key or key.startswith("ccg"):
        return "ccg"
    if "localauthority" in key:
        return "local_authority"
    if "healthboard" in key:
        return "health_board"
    if "trust" in key:
        return "trust"
    if "region" in key:
        return "region"
    if "geog" in key or key in ("areacode", "areaname"):
        return "area"
    if "practice" in key or "gp" in key:
        return "practice"
    if "location" in key or "site" in key:
        return "location"
    if "national" in key or "england" in key or "uk" in key or "country" in key:
        return "national"
    if "provider" in key or "organisation" in key or "organization" in key or "org" in key:
        return "provider"
    if "ward" in key:
        return "ward"
    if "area" in key or "geography" in key or "county" in key or "district" in key:
        return "area"
    return "unknown"


@dataclass
class RowContext:
    source: str
    area: str
    dataset: str
    period: Period | None
    source_url: str
    sha256: str
    fetched_at: str
    column_aliases: dict[str, str] = field(default_factory=dict)


@dataclass
class TableResult:
    table: str = ""
    rows_in: int = 0
    rows_out: int = 0
    gaps: dict[str, int] = field(default_factory=dict)
    metrics: set[str] = field(default_factory=set)
    ignored_columns: list[str] = field(default_factory=list)
    skipped_reason: str | None = None

    def add_gap(self, reason: str, count: int = 1) -> None:
        self.gaps[reason] = self.gaps.get(reason, 0) + count


@dataclass
class FileResult:
    path: str = ""
    tables: int = 0
    rows_in: int = 0
    rows_out: int = 0
    gaps: dict[str, int] = field(default_factory=dict)
    metrics: set[str] = field(default_factory=set)
    ignored_columns: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    error: str | None = None

    def merge(self, result: TableResult) -> None:
        self.tables += 1
        self.rows_in += result.rows_in
        self.rows_out += result.rows_out
        for key, value in result.gaps.items():
            self.gaps[key] = self.gaps.get(key, 0) + value
        self.metrics.update(result.metrics)
        for name in result.ignored_columns:
            if name not in self.ignored_columns:
                self.ignored_columns.append(name)
        if result.skipped_reason:
            self.notes.append(f"{result.table or 'table'}: {result.skipped_reason}")


def _cell(row: list[object], index: int) -> object:
    return row[index] if 0 <= index < len(row) else None


def _trim_row(row: list[object]) -> list[object]:
    end = len(row)
    while end > 0 and not clean(row[end - 1]):
        end -= 1
    return list(row[:end])


def _row_filled(row: list[object]) -> int:
    return sum(1 for cell in row if clean(cell))


def _find_header(rows: list[list[object]]) -> int | None:
    best_index: int | None = None
    best_score = -1.0
    header_words = (
        "code",
        "name",
        "org",
        "provider",
        "metric",
        "measure",
        "value",
        "total",
        "period",
        "month",
        "year",
        "time",
        "date",
        "region",
        "area",
        "geo",
        "number",
        "count",
        "rate",
        "%",
        "£",
    )
    for index, row in enumerate(rows[:40]):
        filled = _row_filled(row)
        if filled < 2:
            continue
        texts = [clean(cell) for cell in row if clean(cell)]
        alpha = sum(1 for text in texts if re.search(r"[A-Za-z]", text))
        if alpha == 0:
            continue
        joined = " ".join(texts).lower()
        keyword_bonus = sum(1 for word in header_words if word in joined)
        numeric_cells = sum(1 for text in texts if parse_number(text) is not None)
        # A data row is mostly numbers; a header row is mostly words.
        word_ratio = 1.0 - (numeric_cells / max(1, len(texts)))
        score = filled + keyword_bonus * 2.0 + word_ratio * len(texts) - index * 0.05
        if score > best_score:
            best_score = score
            best_index = index
    return best_index


def _disambiguate(header: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for index, name in enumerate(header):
        label = clean(name) or f"column_{index + 1}"
        count = seen.get(label, 0) + 1
        seen[label] = count
        result.append(label if count == 1 else f"{label} ({count})")
    return result


def process_table(
    table_name: str,
    rows: Iterable[list[object]],
    context: RowContext,
    emit: Callable[[dict[str, object]], None],
    *,
    include_sheet: bool = False,
    profile_rows: int = 250,
    keep_periods: set[str] | None = None,
    use_context_period: bool = False,
) -> TableResult:
    """Turn one table into tidy long rows, streaming where possible."""
    result = TableResult(table=table_name)
    iterator = iter(rows)
    header_buffer: list[list[object]] = []
    for _ in range(40):
        try:
            row = next(iterator)
        except StopIteration:
            break
        trimmed = _trim_row(list(row))
        if trimmed:
            header_buffer.append(trimmed)
    if not header_buffer:
        result.skipped_reason = "empty table"
        return result
    header_index = _find_header(header_buffer)
    if header_index is None:
        result.skipped_reason = "no header row found"
        return result
    raw_header = header_buffer[header_index]
    width = min(max(len(raw_header), 1), 200)
    header = _disambiguate([clean(value) for value in raw_header[:width]])
    if context.column_aliases:
        compact_aliases = {compact(key): value for key, value in context.column_aliases.items()}
        header = [compact_aliases.get(compact(label), label) for label in header]
    # Pad the header if later rows are wider than the header.
    data_buffer: list[list[object]] = [row for row in header_buffer[header_index + 1 :]]
    for _ in range(profile_rows - len(data_buffer)):
        try:
            row = next(iterator)
        except StopIteration:
            break
        trimmed = _trim_row(list(row))
        if trimmed:
            data_buffer.append(trimmed)
            width = max(width, min(len(trimmed), 200))
    while len(header) < width:
        header.append(f"column_{len(header) + 1}")

    # Classify columns.
    roles: dict[str, int] = {}
    code_suffixes = ("odscode", "orgcode", "organisationcode", "providercode", "trustcode", "locationcode", "practicecode", "sitecode", "areacode", "geographycode")
    name_suffixes = ("orgname", "geogname", "organisationname", "providername", "trustname", "locationname", "practicename", "sitename", "areaname")
    for index, label in enumerate(header):
        key = compact(label)
        if not key:
            continue
        if "code" not in roles and (key in CODE_HEADERS or key.endswith(code_suffixes)):
            roles["code"] = index
        elif "name" not in roles and (key in NAME_HEADERS or key.endswith(name_suffixes)):
            roles["name"] = index
    for index, label in enumerate(header):
        key = compact(label)
        if not key:
            continue
        if "period" not in roles and (key in PERIOD_HEADERS or key.startswith("year") or key.endswith("year")):
            # Only call it a period column when the values look like periods/dates.
            sample = [clean(_cell(row, index)) for row in data_buffer[:20] if clean(_cell(row, index))]
            if sample and sum(1 for value in sample if parse_period(value) is not None) >= max(1, len(sample) // 2):
                roles["period"] = index
        if "label" not in roles and key in LABEL_HEADERS:
            roles["label"] = index

    metric_columns: list[int] = []
    dimension_columns: list[int] = []
    role_indexes = set(roles.values())
    for index, label in enumerate(header):
        if index in role_indexes:
            continue
        key = compact(label)
        if not key:
            continue
        samples = [clean(_cell(row, index)) for row in data_buffer[:profile_rows]]
        filled_values = [value for value in samples if value]
        filled = len(filled_values)
        numbers = sum(1 for value in filled_values if parse_number(value) is not None)
        distinct_values = {value.lower() for value in filled_values}
        if key in ("id", "rowid", "orgid", "organisationid", "organizationid", "providerid", "locationid", "index", "rank", "skill", "note", "notes"):
            if filled:
                result.ignored_columns.append(label)
            continue
        if ("code" in key or key.endswith("id")) and "icb" not in key and "region" not in key and "area" not in key and "la" != key:
            if filled:
                if "icb" in key or "region" in key or "area" in key or "localauthority" in key:
                    dimension_columns.append(index)
                else:
                    result.ignored_columns.append(label)
            continue
        if any(part in label.lower() for part in IGNORED_HEADER_PARTS):
            if filled:
                result.ignored_columns.append(label)
            continue
        if key in PERIOD_HEADERS or key in ("yyyyqq", "yyyymm", "yyyyww", "weeknumber") or key.endswith("date"):
            # A second period/date column next to the period role is not a metric.
            continue
        numeric_name = key in GENERIC_VALUE_HEADERS or any(
            token in key
            for token in (
                "count",
                "value",
                "number",
                "total",
                "rate",
                "amount",
                "cost",
                "score",
                "percent",
                "percentage",
            )
        )
        if filled and numbers > 0 and (
            numbers >= max(1, int(0.3 * filled)) or numeric_name
        ) and not key.endswith("year"):
            metric_columns.append(index)
        elif filled and (len(distinct_values) <= 30 or key in LABEL_HEADERS or any(hint in key for hint in DIMENSION_HINTS)):
            dimension_columns.append(index)
        elif filled:
            result.ignored_columns.append(label)

    if not metric_columns:
        result.skipped_reason = "no numeric metric columns"
        return result

    label_index = roles.get("label")
    units: dict[int, tuple[str | None, str | None]] = {}
    for index in metric_columns:
        unit, source = unit_for(header[index])
        if unit is None:
            numbers = [
                number
                for number in (
                    parse_number(_cell(row, index)) for row in data_buffer[:profile_rows]
                )
                if number is not None
            ]
            if numbers and all(float(number).is_integer() for number in numbers):
                unit, source = "count", "inferred: whole numbers in the column"
        units[index] = (unit, source)

    code_index = roles.get("code")
    name_index = roles.get("name")
    period_index = roles.get("period")
    geo_header = header[code_index] if code_index is not None else (
        header[name_index] if name_index is not None else ""
    )
    geography_level = infer_geography_level(geo_header) if geo_header else "unknown"
    if geography_level == "unknown" and dimension_columns:
        for index in dimension_columns:
            key = compact(header[index])
            if any(hint in key for hint in ("region", "icb", "localauthority", "area", "geography")):
                geography_level = infer_geography_level(header[index])
                break

    def handle(row: list[object]) -> None:
        result.rows_in += 1
        code = published_text(_cell(row, code_index)) if code_index is not None else ""
        name = published_text(_cell(row, name_index)) if name_index is not None else ""
        row_period = context.period
        if period_index is not None and not use_context_period:
            raw_period = published_text(_cell(row, period_index))
            if raw_period:
                parsed = parse_period(raw_period)
                if parsed is not None:
                    row_period = parsed
        if row_period is None:
            if code or name or any(published_text(_cell(row, index)) for index in metric_columns):
                result.add_gap("no period for row")
            return
        if keep_periods is not None and row_period.label not in keep_periods:
            return
        label_value = published_text(_cell(row, label_index)) if label_index is not None else ""
        dimensions: dict[str, str] = {}
        for index in dimension_columns:
            value = published_text(_cell(row, index))
            if value:
                dimensions[header[index]] = value
        row_geography = geography_level
        if row_geography in ("provider", "unknown"):
            for dim_key, dim_value in dimensions.items():
                dim_compact = compact(dim_key)
                if dim_compact in ("organisationtype", "organizationtype", "orgtype", "providertype", "geographytype"):
                    mapped = infer_geography_level(dim_value)
                    if mapped != "unknown":
                        row_geography = mapped
                    break
        if include_sheet and table_name:
            dimensions["sheet"] = table_name
        dims_json = json.dumps(dimensions, ensure_ascii=False, sort_keys=True, separators=(",", ":")) if dimensions else ""
        for index in metric_columns:
            raw_value = _cell(row, index)
            number = parse_number(raw_value)
            if number is None:
                cleaned = clean(raw_value)
                if not cleaned:
                    result.add_gap("blank cell")
                elif cleaned.lower() in NULL_MARKERS:
                    result.add_gap(f"marker '{cleaned}' in the source")
                else:
                    result.add_gap("not a number")
                continue
            column_label = header[index]
            key = compact(column_label)
            if label_value:
                metric_name = label_value if key in GENERIC_VALUE_HEADERS else f"{label_value} ({column_label})"
            else:
                metric_name = column_label
            metric_name = clean(metric_name)
            row_out = {
                "source": context.source,
                "area": context.area,
                "dataset": context.dataset,
                "period": row_period.label,
                "period_start": row_period.start.isoformat() if row_period.start else "",
                "period_end": row_period.end.isoformat() if row_period.end else "",
                "period_type": row_period.kind,
                "org_code": code,
                "org_name": name,
                "geography_level": row_geography,
                "metric": metric_name,
                "dimensions": dims_json,
                "value": format_number(number),
                "value_text": "",
                "unit": units[index][0] or "",
                "source_url": context.source_url,
                "source_file_sha256": context.sha256,
                "fetched_at": context.fetched_at,
            }
            if emit(row_out) is False:
                result.gaps["row cap reached"] = result.gaps.get("row cap reached", 0) + 1
                return
            result.rows_out += 1
            if metric_name not in result.metrics and len(result.metrics) < 5000:
                result.metrics.add(metric_name)

    for row in data_buffer:
        handle(row)
    for row in iterator:
        if not _row_filled(row):
            continue
        handle(row)
    return result


# --------------------------------------------------------------------------- #
# File readers
# --------------------------------------------------------------------------- #


def iter_csv_rows(stream: io.TextIOBase) -> Iterator[list[object]]:
    reader = csv.reader(stream)
    for row in reader:
        yield row


BROKEN_DEFINED_NAME_RE = re.compile(
    rb"<(?:[A-Za-z_][\w.-]*:)?definedName\b[^>]*>\s*#[^<]*</(?:[A-Za-z_][\w.-]*:)?definedName>"
)


def _sanitize_xlsx_defined_names(data: bytes) -> bytes | None:
    """Remove error-valued defined names that openpyxl cannot parse.

    Some published workbooks contain a Print_Titles or Print_Area defined
    name with a value such as #N/A. Excel ignores it, but openpyxl rejects the
    whole workbook while reading names. Cell values do not use defined names,
    so dropping only those broken entries is safe.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "xl/workbook.xml" not in archive.namelist():
                return None
            xml = archive.read("xl/workbook.xml")
            cleaned = BROKEN_DEFINED_NAME_RE.sub(b"", xml)
            if cleaned == xml:
                return None
            target = io.BytesIO()
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as rebuilt:
                for info in archive.infolist():
                    payload = archive.read(info)
                    if info.filename == "xl/workbook.xml":
                        payload = cleaned
                    rebuilt.writestr(info, payload)
            return target.getvalue()
    except (OSError, zipfile.BadZipFile):
        return None


def _load_workbook(source: Path | bytes):
    """Open an XLSX workbook, retrying once with broken defined names removed."""
    from openpyxl import load_workbook

    filename: Path | io.BytesIO
    if isinstance(source, (bytes, bytearray)):
        filename = io.BytesIO(source)
    else:
        filename = source
    try:
        return load_workbook(filename=filename, read_only=True, data_only=True)
    except Exception as first_error:
        try:
            data = bytes(source) if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
        except OSError:
            raise first_error
        cleaned = _sanitize_xlsx_defined_names(data)
        if cleaned is None:
            raise
        try:
            return load_workbook(filename=io.BytesIO(cleaned), read_only=True, data_only=True)
        except Exception:
            raise first_error


def iter_xlsx_tables(path: Path):
    workbook = _load_workbook(path)
    try:
        for sheet in workbook.worksheets:
            # Some NHS England XLSX files declare dimension A1 even when the
            # sheet holds thousands of rows. Reset it so read-only streaming
            # walks the real cell range.
            if hasattr(sheet, "reset_dimensions"):
                sheet.reset_dimensions()

            def rows(sheet=sheet):
                for row in sheet.iter_rows(values_only=True):
                    yield list(row)

            yield sheet.title, rows()
    finally:
        workbook.close()


ODS_TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
ODS_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
ODS_OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def iter_ods_events(path: Path) -> Iterator[tuple[str, str, list[str] | None]]:
    """Stream an ODS file as ('start'|'row'|'end', sheet, values)."""
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(path) as archive:
        if "content.xml" not in archive.namelist():
            raise ValueError("ODS file has no content.xml")
        with archive.open("content.xml") as handle:
            current: str | None = None
            for event, element in ET.iterparse(handle, events=("start", "end")):
                if event == "start" and element.tag == ODS_TABLE + "table":
                    current = element.attrib.get(ODS_TABLE + "name") or "sheet"
                    yield "start", current, None
                elif event == "end" and element.tag == ODS_TABLE + "table":
                    if current is not None:
                        yield "end", current, None
                    current = None
                    element.clear()
                elif event == "end" and element.tag == ODS_TABLE + "table-row" and current is not None:
                    repeat = int(element.attrib.get(ODS_TABLE + "number-rows-repeated") or 1)
                    values: list[str] = []
                    for cell in element:
                        if cell.tag not in (ODS_TABLE + "table-cell", ODS_TABLE + "covered-table-cell"):
                            continue
                        col_repeat = int(cell.attrib.get(ODS_TABLE + "number-columns-repeated") or 1)
                        text = " ".join(
                            "".join(paragraph.itertext()).strip()
                            for paragraph in cell
                            if paragraph.tag == ODS_TEXT + "p"
                        ).strip()
                        if not text:
                            text = (
                                cell.attrib.get(ODS_OFFICE + "value")
                                or cell.attrib.get(ODS_OFFICE + "date-value")
                                or cell.attrib.get(ODS_OFFICE + "string-value")
                                or cell.attrib.get(ODS_OFFICE + "boolean-value")
                                or ""
                            )
                        text = clean(text)
                        if len(values) < 250:
                            values.extend([text] * min(col_repeat, 250 - len(values)))
                    element.clear()
                    values = _trim_row(values)  # type: ignore[assignment]
                    if not values:
                        continue
                    times = 1 if repeat > 8 else max(1, repeat)
                    for _ in range(times):
                        yield "row", current, values


def iter_ods_tables(path: Path):
    events = iter_ods_events(path)
    for kind, sheet, values in events:
        if kind != "start":
            continue

        def rows(events=events, sheet=sheet):
            for next_kind, next_sheet, next_values in events:
                if next_kind == "end":
                    break
                if next_kind == "row" and next_values is not None:
                    yield next_values

        yield sheet, rows()


def iter_zip_csv(path: Path):
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = info.filename
            lower = name.lower()
            if not lower.endswith(".csv") or name.startswith("__MACOSX"):
                continue
            if "/" in name and lower.endswith("/"):
                continue
            with archive.open(info) as raw:
                stream = io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="")
                yield name, iter_csv_rows(stream)


def iter_zip_tables(path: Path):
    """Yield (table_name, rows, include_sheet) for CSV and XLSX zip members."""
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = info.filename
            lower = name.lower()
            if name.startswith("__MACOSX") or lower.endswith("/"):
                continue
            if lower.endswith(".csv"):
                with archive.open(info) as raw:
                    stream = io.TextIOWrapper(
                        raw, encoding="utf-8-sig", errors="replace", newline=""
                    )
                    yield Path(name).name, iter_csv_rows(stream), False
            elif lower.endswith(".xlsx"):
                # Stream large workbook members to a temp file instead of
                # loading the whole expanded member into memory.
                temp_path: Path | None = None
                try:
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as handle:
                        temp_path = Path(handle.name)
                    with archive.open(info) as raw, temp_path.open("wb") as target:
                        shutil.copyfileobj(raw, target, 1 << 20)
                    workbook = _load_workbook(temp_path)
                    try:
                        sheets = list(workbook.worksheets)
                        include_sheet = len(sheets) > 1
                        for sheet in sheets:
                            if hasattr(sheet, "reset_dimensions"):
                                sheet.reset_dimensions()

                            def rows(sheet=sheet):
                                for row in sheet.iter_rows(values_only=True):
                                    yield list(row)

                            yield f"{Path(name).name}: {sheet.title}", rows(), include_sheet
                    finally:
                        workbook.close()
                finally:
                    if temp_path is not None:
                        temp_path.unlink(missing_ok=True)


def process_file(
    path: Path,
    context: RowContext,
    emit: Callable[[dict[str, object]], None],
) -> FileResult:
    """Parse one downloaded file and emit all tidy rows."""
    result = FileResult(path=str(path))
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
                table = process_table("csv", iter_csv_rows(handle), context, emit)
            result.merge(table)
        elif suffix == ".zip":
            tables = 0
            for table_name, rows, include_sheet in iter_zip_tables(path):
                tables += 1
                table = process_table(
                    table_name,
                    rows,
                    context,
                    emit,
                    include_sheet=include_sheet,
                )
                result.merge(table)
            if tables == 0:
                result.notes.append("zip file holds no CSV or XLSX member; not parsed")
        elif suffix == ".xlsx":
            workbook = _load_workbook(path)
            try:
                sheets = list(workbook.worksheets)
                include_sheet = len(sheets) > 1
                for sheet in sheets:
                    if hasattr(sheet, "reset_dimensions"):
                        sheet.reset_dimensions()

                    def rows(sheet=sheet):
                        for row in sheet.iter_rows(values_only=True):
                            yield list(row)

                    table = process_table(
                        sheet.title,
                        rows(),
                        context,
                        emit,
                        include_sheet=include_sheet,
                    )
                    result.merge(table)
            finally:
                workbook.close()
        elif suffix == ".ods":
            names = [sheet for kind, sheet, _ in iter_ods_events(path) if kind == "start"]
            include_sheet = len(names) > 1
            events = iter_ods_events(path)
            for kind, sheet, values in events:
                if kind != "start":
                    continue

                def rows(events=events, sheet=sheet):
                    for next_kind, next_sheet, next_values in events:
                        if next_kind == "end":
                            return
                        if next_kind == "row" and next_values is not None and next_sheet == sheet:
                            yield next_values

                table = process_table(
                    sheet,
                    rows(),
                    context,
                    emit,
                    include_sheet=include_sheet,
                )
                result.merge(table)
        elif suffix == ".xls":
            with path.open("rb") as probe:
                is_zip_xlsx = probe.read(4) == b"PK\x03\x04"
            if is_zip_xlsx:
                # Some publishers serve an XLSX workbook with a .xls name.
                workbook = _load_workbook(path)
                try:
                    sheets = list(workbook.worksheets)
                    include_sheet = len(sheets) > 1
                    for sheet in sheets:
                        if hasattr(sheet, "reset_dimensions"):
                            sheet.reset_dimensions()

                        def rows(sheet=sheet):
                            for row in sheet.iter_rows(values_only=True):
                                yield list(row)

                        table = process_table(
                            sheet.title,
                            rows(),
                            context,
                            emit,
                            include_sheet=include_sheet,
                        )
                        result.merge(table)
                finally:
                    workbook.close()
            else:
                try:
                    import xlrd
                except ImportError:
                    result.notes.append("legacy .xls needs xlrd; listed as a gap")
                else:
                    workbook = xlrd.open_workbook(filename=str(path), on_demand=True)
                    try:
                        sheets = workbook.sheets()
                        include_sheet = len(sheets) > 1
                        for sheet in sheets:
                            def rows(sheet=sheet):
                                for row_index in range(sheet.nrows):
                                    values: list[object] = []
                                    for column_index in range(sheet.ncols):
                                        cell = sheet.cell(row_index, column_index)
                                        value = cell.value
                                        if cell.ctype == xlrd.XL_CELL_DATE:
                                            try:
                                                value = xlrd.xldate_as_datetime(value, workbook.datemode).isoformat()
                                            except (ValueError, OverflowError):
                                                pass
                                        values.append(value)
                                    yield values

                            table = process_table(
                                sheet.name,
                                rows(),
                                context,
                                emit,
                                include_sheet=include_sheet,
                            )
                            result.merge(table)
                    finally:
                        workbook.release_resources()
        else:
            result.notes.append(f"unsupported file format: {suffix or 'none'}")
    except Exception as error:  # noqa: BLE001 - report per-file parse errors
        result.error = f"{type(error).__name__}: {error}"
    return result
