import pytest
import pandera.errors

from app.data_quality import (
    validate_inspection_export,
    validate_patchcore_result,
    validate_yolo_defects,
)


def test_yolo_contract_accepts_valid_predictions():
    result = validate_yolo_defects([
        {"classe": "scratches", "confiance": 0.91, "boite": [1, 2, 30, 40]}
    ])

    assert len(result) == 1


@pytest.mark.parametrize("defect", [
    {"classe": "unknown", "confiance": 0.91, "boite": [1, 2, 30, 40]},
    {"classe": "scratches", "confiance": 1.2, "boite": [1, 2, 30, 40]},
    {"classe": "scratches", "confiance": 0.91, "boite": [30, 2, 1, 40]},
])
def test_yolo_contract_rejects_invalid_class_score_or_box(defect):
    with pytest.raises(pandera.errors.SchemaErrors):
        validate_yolo_defects([defect])


def test_patchcore_contract_checks_score_threshold_consistency():
    result = {"image_score": 4.4, "threshold": 4.3, "is_anomaly": True,
              "map_min": 0.2, "map_max": 4.4, "map_mean": 1.1,
              "prediction": "anomaly", "anomaly_map_path": "local.png"}

    assert validate_patchcore_result(result) is result
    with pytest.raises(ValueError, match="does not match"):
        validate_patchcore_result({**result, "is_anomaly": False})


def test_inspection_export_contract_accepts_and_rejects_rows():
    valid = [{"id": 1, "status": "pending", "provenance": "demo",
              "conflict_flag": False}]
    assert validate_inspection_export(valid).shape == (1, 4)

    with pytest.raises(pandera.errors.SchemaErrors):
        validate_inspection_export([{**valid[0], "provenance": "inventee"}])
