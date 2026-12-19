import csv
import io
import zipfile

from nhs_public_data import nof_batch_mh_annual as mod


def _write_zip(path, rows):
    header = [
        "REPORTING_PERIOD_START", "REPORTING_PERIOD_END", "STATUS", "BREAKDOWN",
        "PRIMARY_LEVEL", "PRIMARY_LEVEL_DESCRIPTION", "SECONDARY_LEVEL",
        "SECONDARY_LEVEL_DESCRIPTION", "MEASURE_ID", "MEASURE_NAME", "MEASURE_VALUE",
    ]
    payload = io.StringIO()
    writer = csv.DictWriter(payload, fieldnames=header)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in header})
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("MHSDS Data/test.csv", payload.getvalue())


def test_batch_definitions_present():
    assert set(mod.BATCH_DEFINITIONS) == {"OF0041", "OF0063"}
    assert mod.BATCH_DEFINITIONS["OF0063"]["tolerance"] == 0.5


def test_parse_provider_measure_filters_measure_breakdown_and_end_date(tmp_path):
    path = tmp_path / "sample.zip"
    _write_zip(
        path,
        [
            {
                "REPORTING_PERIOD_END": "30/06/2025", "BREAKDOWN": "Provider",
                "PRIMARY_LEVEL": "R1A", "MEASURE_ID": "MHS100b", "MEASURE_VALUE": "23",
            },
            {
                "REPORTING_PERIOD_END": "30/06/2025", "BREAKDOWN": "Provider",
                "PRIMARY_LEVEL": "R1A", "MEASURE_ID": "MHS100", "MEASURE_VALUE": "15",
            },
            {
                "REPORTING_PERIOD_END": "30/06/2025", "BREAKDOWN": "England",
                "PRIMARY_LEVEL": "England", "MEASURE_ID": "MHS100b", "MEASURE_VALUE": "25",
            },
            {
                "REPORTING_PERIOD_END": "31/03/2025", "BREAKDOWN": "Provider",
                "PRIMARY_LEVEL": "R1A", "MEASURE_ID": "MHS100b", "MEASURE_VALUE": "99",
            },
            {
                "REPORTING_PERIOD_END": "30/06/2025", "BREAKDOWN": "Provider",
                "PRIMARY_LEVEL": "R1A", "MEASURE_ID": "MHS100b", "MEASURE_VALUE": "*",
            },
        ],
    )
    loaded = mod._load_provider_measure(path, {"MHS100", "MHS100b"}, end_date="30/06/2025")
    assert loaded["MHS100b"] == {"R1A": 23.0}
    assert loaded["MHS100"] == {"R1A": 15.0}


def test_time_series_date_normalisation_handles_month_first_start_dates(tmp_path):
    path = tmp_path / "timeseries.zip"
    _write_zip(
        path,
        [
            {
                "REPORTING_PERIOD_START": "06/01/2024", "REPORTING_PERIOD_END": "31/05/2025",
                "BREAKDOWN": "Provider", "PRIMARY_LEVEL": "R1A", "MEASURE_ID": "MHS95",
                "MEASURE_VALUE": "10080",
            },
            {
                "REPORTING_PERIOD_START": "07/01/2024", "REPORTING_PERIOD_END": "30/06/2025",
                "BREAKDOWN": "Provider", "PRIMARY_LEVEL": "R1A", "MEASURE_ID": "MHS95",
                "MEASURE_VALUE": "10040",
            },
        ],
    )
    loaded = mod._load_time_series_mhs95(path, {"30/06/2025"})
    assert loaded["30/06/2025"] == {"R1A": 10040.0}


def test_annual_change_and_proportion_formulas():
    assert round(mod._annual_percent_change(9865, 7680), 2) == 28.45
    assert mod._annual_percent_change(10, 0) is None
    assert round(mod._proportion_percent(15, 85), 2) == 17.65
    assert mod._proportion_percent(10, 0) is None
