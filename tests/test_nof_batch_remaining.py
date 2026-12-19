from nhs_public_data.nof_batch_remaining import (
    BATCH_DEFINITIONS,
    UNRESOLVED_METRICS,
    _parse_date,
    _score_rating,
    _select_ratings,
)


def test_of1067_rating_scores_and_date_parse():
    assert _score_rating("Outstanding") == 1.0
    assert _score_rating("Good") == 2.0
    assert _score_rating("Requires improvement") == 3.0
    assert _score_rating("Inadequate") == 4.0
    assert _score_rating("Not rated") is None
    assert _parse_date("22/02/2024") == "2024-02-22"


def test_of1067_select_ratings_window():
    records = {
        "AAA": {"rating": "Good", "date": "2024-02-12", "name": "Before"},
        "BBB": {"rating": "Requires improvement", "date": "2024-02-13", "name": "Start"},
        "CCC": {"rating": "Good", "date": "2026-02-12", "name": "End"},
        "DDD": {"rating": "Good", "date": "2026-02-13", "name": "After"},
        "EEE": {"rating": "Not rated", "date": "2024-06-01", "name": "No score"},
    }
    selected = _select_ratings(records, "2024-02-13", "2026-02-12")
    assert set(selected) == {"BBB", "CCC"}
    assert selected["BBB"]["score"] == 3.0


def test_of1067_definition_and_unresolved_evidence():
    definition = BATCH_DEFINITIONS["OF1067"]
    assert "Care directory" in str(definition["source_dataset_name"])
    assert definition["tolerance"] == 0.01
    for metric_id in ("OF0060", "OF0102", "OF2045", "OF2097", "OF2108", "OF2207", "OF2208"):
        assert metric_id in UNRESOLVED_METRICS
        assert UNRESOLVED_METRICS[metric_id]["publisher_pages_checked"]
        assert UNRESOLVED_METRICS[metric_id]["date_checked"] == "2026-12-19"
        assert UNRESOLVED_METRICS[metric_id]["missing"]
