"""Period parsing and selection.

A period is never guessed. When a source does not state a period, the caller
gets ``None`` and records the gap.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
MONTH_ABBR = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
MONTH_WORD = "|".join(sorted(list(MONTHS) + list(MONTH_ABBR), key=len, reverse=True))
MIN_YEAR, MAX_YEAR = 2000, 2035


@dataclass(frozen=True)
class Period:
    kind: str  # month, quarter, year, week, day, range
    label: str
    start: date | None
    end: date | None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.label}"

    @property
    def file_key(self) -> str:
        if self.start is not None:
            return self.start.isoformat()
        return re.sub(r"[^a-z0-9]+", "-", self.label.lower()).strip("-") or "period"

    def sort_key(self) -> tuple[date, date, int]:
        weight = {"day": 5, "week": 4, "month": 3, "quarter": 2, "year": 1}.get(self.kind, 0)
        return (self.end or date.min, self.start or date.min, weight)

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "label": self.label,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
        }


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _valid_year(value: int) -> bool:
    return MIN_YEAR <= value <= MAX_YEAR


def _month_period(year: int, month: int) -> Period | None:
    if not _valid_year(year) or not 1 <= month <= 12:
        return None
    return Period(
        "month",
        f"{year:04d}-{month:02d}",
        date(year, month, 1),
        _month_end(year, month),
    )


def _day_period(value: date) -> Period | None:
    if not _valid_year(value.year):
        return None
    return Period("day", value.isoformat(), value, value)


def _year_period(start_year: int, financial: bool = False) -> Period | None:
    if not _valid_year(start_year):
        return None
    if financial:
        return Period(
            "year",
            f"{start_year}-{str(start_year + 1)[-2:]}",
            date(start_year, 4, 1),
            date(start_year + 1, 3, 31),
        )
    return Period("year", f"{start_year}", date(start_year, 1, 1), date(start_year, 12, 31))


def _quarter_period(start_year: int, quarter: int, financial: bool = False) -> Period | None:
    if not _valid_year(start_year) or not 1 <= quarter <= 4:
        return None
    if financial:
        # Q1 = April to June, Q2 = July to September, Q3 = October to
        # December, Q4 = January to March of the next calendar year.
        month_offset = 4 + (quarter - 1) * 3
        real_start_year = start_year + (month_offset - 1) // 12
        start_month = (month_offset - 1) % 12 + 1
        start = date(real_start_year, start_month, 1)
        end_month = start_month + 2
        end_year = real_start_year
        if end_month > 12:
            end_month -= 12
            end_year += 1
        end = _month_end(end_year, end_month)
        label = f"{start_year}-{str(start_year + 1)[-2:]} Q{quarter}"
        return Period("quarter", label, start, end)
    start_month = 1 + (quarter - 1) * 3
    end_month = start_month + 2
    return Period(
        "quarter",
        f"{start_year} Q{quarter}",
        date(start_year, start_month, 1),
        _month_end(start_year, end_month),
    )


def _month_number(word: str) -> int | None:
    key = word.lower().strip()
    return MONTHS.get(key) or MONTH_ABBR.get(key)


def parse_period(text: object) -> Period | None:
    """Parse a period from a person-readable label or file name."""
    if text is None:
        return None
    raw = str(text).replace("\u00a0", " ").replace("_", " ").replace("\u2013", "-").replace("\u2014", "-")
    raw = re.sub(r"\s+", " ", raw).strip()
    if not raw:
        return None
    lowered = raw.lower()

    # ISO interval used by ONS Explore Local Statistics: 2022-01-01/P3Y
    m = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})/P(\d+)Y\b", raw, re.I)
    if m:
        try:
            start = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            years = int(m.group(4))
            end = date(start.year + years, start.month, start.day) - timedelta(days=1)
            return Period("range", f"{start.isoformat()}/{end.isoformat()}", start, end)
        except ValueError:
            pass

    # ISO date: 2026-09-30
    m = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", raw)
    if m:
        try:
            return _day_period(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            pass

    # UK date: 30/09/2026 or 30-09-2026
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", raw)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return _day_period(date(year, month, day))
        except ValueError:
            pass

    # Day + month name + year: 9 December 2026
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTH_WORD})\.?,?\s+(20\d{{2}})\b", lowered)
    if m:
        month = _month_number(m.group(2))
        if month:
            try:
                return _day_period(date(int(m.group(3)), month, int(m.group(1))))
            except ValueError:
                pass

    # Week ending 9 December 2026
    m = re.search(rf"week\s+ending\s+(\d{{1,2}})\s+({MONTH_WORD})\.?,?\s+(20\d{{2}})", lowered)
    if m:
        month = _month_number(m.group(2))
        if month:
            try:
                end = date(int(m.group(3)), month, int(m.group(1)))
                start = end - timedelta(days=6)
                iso = end.isocalendar()
                return Period("week", f"{iso.year}-W{iso.week:02d}", start, end)
            except ValueError:
                pass

    # Date range: 1 April 2026 to 30 June 2026
    m = re.search(
        rf"(\d{{1,2}})?\s*({MONTH_WORD})\.?\s+(20\d{{2}})\s*(?:to|-)\s*(\d{{1,2}})?\s*({MONTH_WORD})\.?\s+(20\d{{2}})",
        lowered,
    )
    if m:
        m1 = _month_number(m.group(2))
        m2 = _month_number(m.group(5))
        if m1 and m2:
            try:
                y1, y2 = int(m.group(3)), int(m.group(6))
                d1 = int(m.group(1)) if m.group(1) else 1
                d2 = int(m.group(4)) if m.group(4) else calendar.monthrange(y2, m2)[1]
                start, end = date(y1, m1, d1), date(y2, m2, d2)
                if start <= end:
                    return Period("range", f"{start.isoformat()}/{end.isoformat()}", start, end)
            except ValueError:
                pass

    # Quarter with financial year: Q2 2026-27 / Q2 2026/27 / Q2 2026-2027
    m = re.search(r"\bq([1-4])\s*(?:fy)?\s*[-/ ]?\s*(20\d{2})\s*[-/]\s*(20\d{2}|\d{2})\b", lowered)
    if m:
        q, y1 = int(m.group(1)), int(m.group(2))
        y2 = int(m.group(3))
        if y2 < 100:
            y2 += 2000 if y2 < 50 else 1900
        if y2 == y1 + 1:
            return _quarter_period(y1, q, financial=True)
    # Short financial-year quarter: Q2 26-27 / Q2 26 27
    m = re.search(r"\bq([1-4])\s*(?:fy)?\s*[-/ ]?\s*(\d{2})\s*[-/ ]\s*(\d{2})\b", lowered)
    if m:
        q = int(m.group(1))
        y1 = int(m.group(2)) + 2000
        y2 = int(m.group(3)) + 2000
        if 2000 <= y1 <= 2035 and y2 == y1 + 1:
            return _quarter_period(y1, q, financial=True)
    # Financial-year label written year first: 2026-27 Q2 / 2026/27 Q2
    m = re.search(r"\b(20\d{2})\s*[-/]\s*(20\d{2}|\d{2})\s+q([1-4])\b", lowered)
    if m:
        y1 = int(m.group(1))
        y2 = int(m.group(2))
        if y2 < 100:
            y2 += 2000
        if y2 == y1 + 1:
            return _quarter_period(y1, int(m.group(3)), financial=True)
    # Calendar quarter: Q2 2026 or 2026 Q2 or 2026-q2
    m = re.search(r"\bq([1-4])\s*[-/ ]?\s*(20\d{2})\b", lowered)
    if m:
        return _quarter_period(int(m.group(2)), int(m.group(1)))
    m = re.search(r"\b(20\d{2})\s*[-/ ]?\s*q([1-4])\b", lowered)
    if m:
        return _quarter_period(int(m.group(1)), int(m.group(2)))
    # Quarter from month range: April to June 2026 / Apr-Jun 2026
    m = re.search(rf"\b({MONTH_WORD})\s*(?:to|-)\s*({MONTH_WORD})\s+(20\d{{2}})\b", lowered)
    if m:
        m1, m2 = _month_number(m.group(1)), _month_number(m.group(3))
        if m1 and m2:
            year = int(m.group(4))
            if m1 in (1, 4, 7, 10) and m2 == m1 + 2:
                return _quarter_period(year, (m1 - 1) // 3 + 1)
            if m1 == 4 and m2 == 3:
                return _year_period(year, financial=True)
            try:
                return Period(
                    "range",
                    f"{year:04d}-{m1:02d}/{year:04d}-{m2:02d}",
                    date(year, m1, 1),
                    _month_end(year, m2),
                )
            except ValueError:
                pass

    # Year + month number: 2026-09 (not part of a longer number)
    m = re.search(r"(?<![\d-])(20\d{2})[-/](0?[1-9]|1[0-2])(?![\d-])", raw)
    if m:
        return _month_period(int(m.group(1)), int(m.group(2)))

    # Month name + year: September 2026, Sep-2026, Sep 26, September26
    m = re.search(rf"\b({MONTH_WORD})\.?\s*[-/ ]?\s*(20\d{{2}}|\d{{2}})\b", lowered)
    if m:
        month = _month_number(m.group(1))
        year = int(m.group(2))
        if year < 100:
            year += 2000
        period = _month_period(year, month or 0)
        if period:
            return period
    # Year + month name: 2026 September / 2026-Sep
    m = re.search(rf"\b(20\d{{2}})\s*[-/ ]?\s*({MONTH_WORD})\b", lowered)
    if m:
        month = _month_number(m.group(2))
        period = _month_period(int(m.group(1)), month or 0)
        if period:
            return period

    # Short financial year: 26-27, 25/26
    m = re.search(r"(?<!\d)(2\d)\s*[-/]\s*(2\d)(?!\d)", raw)
    if m:
        y1 = int(m.group(1)) + 2000
        y2 = int(m.group(2)) + 2000
        if 2000 <= y1 <= 2035 and y2 == y1 + 1:
            return _year_period(y1, financial=True)
    # Financial year: 2026-27, 2026/27, 2026-2027
    m = re.search(r"\b(20\d{2})\s*[-/]\s*(20\d{2}|\d{2})\b", raw)
    if m:
        y1 = int(m.group(1))
        y2 = int(m.group(2))
        if y2 < 100:
            y2 += 2000
        if y2 == y1 + 1:
            return _year_period(y1, financial=True)
        if _valid_year(y1) and _valid_year(y2) and y2 > y1 + 1:
            return Period(
                "range",
                f"{y1}-{y2}",
                date(y1, 1, 1),
                date(y2, 12, 31),
            )
    # Calendar year range written with a word: 2018 to 2020
    m = re.search(r"\b(20\d{2})\s+to\s+(20\d{2})\b", raw, re.I)
    if m:
        y1, y2 = int(m.group(1)), int(m.group(2))
        if _valid_year(y1) and _valid_year(y2) and y2 >= y1:
            return Period("range", f"{y1}-{y2}", date(y1, 1, 1), date(y2, 12, 31))

    # Six digit year-month used by open data portals: 202509
    m = re.search(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])(?!\d)", raw)
    if m and len(re.sub(r"\D", "", raw)) <= 12:
        return _month_period(int(m.group(1)), int(m.group(2)))

    # Calendar year alone
    m = re.search(r"\b(20\d{2})\b", raw)
    if m:
        return _year_period(int(m.group(1)))
    return None


def parse_date(value: object) -> date | None:
    """Parse a date cell (ISO, UK numeric, or day month year)."""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    period = parse_period(value)
    if period is None:
        return None
    if period.start and period.end and period.start == period.end:
        return period.start
    if period.start and period.end and period.kind == "month":
        # A month cell is not a single date; the caller wants a date only when
        # the cell is day-level. Keep the first day for sorting but callers
        # should use parse_period for periods.
        return None
    return period.start


def latest_period(periods: list[Period | None]) -> Period | None:
    """Pick the newest period, preferring finer detail over a bare year."""
    items = [item for item in periods if item is not None]
    if not items:
        return None
    finer = [item for item in items if item.kind != "year"]
    pool = finer or items
    return max(pool, key=lambda item: item.sort_key())
