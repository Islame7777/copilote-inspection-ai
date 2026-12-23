from datetime import date

import pytest

from scripts.evaluate_evidently_drift import make_features, partition


def test_make_features_filters_unverified_and_removes_identity_fields():
    rows = [
        {"provenance": "non_verifiee", "created_at": "2026-12-01T12:00:00",
         "status": "pending", "defects": [{"x": 1}], "equipment_id": "private"},
        {"provenance": "demo", "created_at": "2026-12-02"},
    ]
    result = make_features(rows)
    assert result == [{"created_at": "2026-12-01", "status": "pending",
                       "conflict": "false", "detector": "missing",
                       "defect_count": 1, "decision": "missing"}]


def test_partition_requires_two_rows_in_each_cohort():
    rows = [{"created_at": day} for day in
            ("2026-12-01", "2026-12-02", "2026-12-08", "2026-12-09")]
    reference, current = partition(rows, date(2026, 12, 7))
    assert (len(reference), len(current)) == (2, 2)
    with pytest.raises(ValueError, match="Cohortes insuffisantes"):
        partition(rows[:3], date(2026, 12, 7))
