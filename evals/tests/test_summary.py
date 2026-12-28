import pytest

from wes_evals.summary import NOT_MEASURED, summarize


def test_no_results_is_not_measured():
    assert all(row["grounded_hits"] == NOT_MEASURED for row in summarize([]).values())


def test_mock_results_are_excluded():
    result = summarize(
        [
            {"method": "S", "mock": False, "grounded_hit": False},
            {"method": "S", "mock": True, "grounded_hit": True},
            {"method": "D", "mock": True, "grounded_hit": True},
        ]
    )
    assert result["S"] == {"measured": 1, "mock_excluded": 1, "grounded_hits": 0}
    assert result["D"] == {"measured": 0, "mock_excluded": 1, "grounded_hits": NOT_MEASURED}


@pytest.mark.parametrize(
    "record",
    [
        {"method": "S", "grounded_hit": True},
        {"method": "S", "mock": "false", "grounded_hit": True},
        {"method": "other", "mock": False, "grounded_hit": True},
    ],
)
def test_unlabelled_or_unknown_records_are_rejected(record):
    with pytest.raises(ValueError):
        summarize([record])
