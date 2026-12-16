from datetime import date

from nhs_public_data.periods import latest_period, parse_period
from nhs_public_data.sources.nhsbsa import bsa_period_from_name
from nhs_public_data.sources.nhse import period_from_filename


def test_month_and_year():
    period = parse_period("September 2026")
    assert period is not None
    assert period.kind == "month"
    assert period.label == "2026-09"
    assert period.start == date(2026, 9, 1)
    assert period.end == date(2026, 9, 30)

    period = parse_period("2026-09")
    assert period is not None and period.label == "2026-09"

    period = parse_period("202609")
    assert period is not None and period.label == "2026-09"


def test_financial_year_and_quarter():
    period = parse_period("2026-27")
    assert period is not None
    assert period.kind == "year"
    assert period.start == date(2026, 4, 1)
    assert period.end == date(2027, 3, 31)

    period = parse_period("Q2 2026-27")
    assert period is not None
    assert period.kind == "quarter"
    assert period.start == date(2026, 7, 1)
    assert period.end == date(2026, 9, 30)

    period = parse_period("2023-q1")
    assert period is not None
    assert period.kind == "quarter"
    assert period.label == "2023 Q1"

    period = parse_period("Q2 26-27")
    assert period is not None
    assert period.kind == "quarter"
    assert period.label == "2026-27 Q2"
    assert period.start == date(2026, 7, 1)
    assert period.end == date(2026, 9, 30)
    assert period_from_filename("Genomics-performance-data-Q2-26-27.xlsx").label == "2026-27 Q2"


def test_iso_and_uk_dates():
    period = parse_period("2026-09-30")
    assert period is not None and period.label == "2026-09-30"
    period = parse_period("30/09/2026")
    assert period is not None and period.label == "2026-09-30"
    period = parse_period("30 September 2026")
    assert period is not None and period.label == "2026-09-30"


def test_filename_prefers_reference_month_over_publication_date():
    # This is the NHS England ECDS shape: reference month then publication date.
    period = period_from_filename("ECDS_Activity_Finalised_Apr_26_2026-06-05_132017_OFX88K.xlsx")
    assert period is not None
    assert period.kind == "month"
    assert period.label == "2026-04"

    period = period_from_filename("September-2026-CSV-Re72Eh.csv")
    assert period is not None and period.label == "2026-09"

    period = period_from_filename("Full-CSV-data-file-Oct26-ZIP-3M-X7gGnn.zip")
    assert period is not None and period.label == "2026-10"


def test_iso_interval_for_healthy_life_expectancy():
    period = parse_period("2022-01-01/P3Y")
    assert period is not None
    assert period.kind == "range"
    assert period.start == date(2022, 1, 1)
    assert period.end == date(2024, 12, 31)
    assert period.label == "2022-01-01/2024-12-31"


def test_no_period_is_none_not_invented():
    assert parse_period("latest-data.csv") is None
    assert parse_period("") is None
    assert parse_period("not a date") is None


def test_latest_period_prefers_finer_detail():
    periods = [parse_period("2026-27"), parse_period("August 2026"), parse_period("September 2026")]
    latest = latest_period(periods)
    assert latest is not None and latest.label == "2026-09"
    only_years = [parse_period("2024-25"), parse_period("2025-26")]
    latest = latest_period(only_years)
    assert latest is not None and latest.label == "2025-26"


def test_bsa_period_from_name():
    period = bsa_period_from_name("UDA_CONTRACTOR_202609")
    assert period is not None and period.label == "2026-09"
    period = bsa_period_from_name("DENTAL_ACTIVITY_DCP_201920_202526")
    assert period is not None
    assert period.kind == "range"
    assert period.start == date(2019, 4, 1)
    assert period.end == date(2026, 3, 31)
