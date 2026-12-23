"""Pandera contracts for model outputs and exported inspection rows."""
import pandas as pd
import pandera.pandas as pa


YOLO_OUTPUT_SCHEMA = pa.DataFrameSchema(
    {
        "classe": pa.Column(str, checks=pa.Check.isin(
            ["crazing", "inclusion", "patches", "pitted_surface", "rolled-in_scale", "scratches"]
        )),
        "confiance": pa.Column(float, checks=pa.Check.in_range(0.0, 1.0)),
        "x1": pa.Column(float, checks=pa.Check.ge(0.0)),
        "y1": pa.Column(float, checks=pa.Check.ge(0.0)),
        "x2": pa.Column(float, checks=pa.Check.ge(0.0)),
        "y2": pa.Column(float, checks=pa.Check.ge(0.0)),
    },
    checks=[pa.Check(lambda df: (df["x2"] > df["x1"]).all()),
            pa.Check(lambda df: (df["y2"] > df["y1"]).all())],
    strict=True,
    coerce=True,
)

PATCHCORE_OUTPUT_SCHEMA = pa.DataFrameSchema(
    {
        "image_score": pa.Column(float, checks=pa.Check.ge(0.0)),
        "threshold": pa.Column(float, checks=pa.Check.ge(0.0)),
        "is_anomaly": pa.Column(bool),
        "map_min": pa.Column(float, checks=pa.Check.ge(0.0), required=False, nullable=True),
        "map_max": pa.Column(float, checks=pa.Check.ge(0.0), required=False, nullable=True),
        "map_mean": pa.Column(float, checks=pa.Check.ge(0.0), required=False, nullable=True),
    },
    strict=False,
    coerce=True,
)

INSPECTION_EXPORT_SCHEMA = pa.DataFrameSchema(
    {
        "id": pa.Column(int, checks=pa.Check.ge(1)),
        "status": pa.Column(str, checks=pa.Check.isin(
            ["pending", "draft", "validated", "rejected"]
        )),
        "provenance": pa.Column(str, checks=pa.Check.isin(
            ["reelle", "demo", "test", "non_verifiee"]
        )),
        "conflict_flag": pa.Column(bool),
    },
    strict=True,
    coerce=True,
)


def validate_yolo_defects(defects: list[dict]) -> list[dict]:
    rows = []
    for defect in defects:
        box = defect.get("boite")
        if not isinstance(box, list) or len(box) != 4:
            raise ValueError("YOLO output must contain four box coordinates.")
        rows.append({"classe": defect.get("classe"), "confiance": defect.get("confiance"),
                     "x1": box[0], "y1": box[1], "x2": box[2], "y2": box[3]})
    if rows:
        YOLO_OUTPUT_SCHEMA.validate(pd.DataFrame(rows), lazy=True)
    return defects


def validate_patchcore_result(result: dict) -> dict:
    PATCHCORE_OUTPUT_SCHEMA.validate(pd.DataFrame([result]), lazy=True)
    expected = float(result["image_score"]) >= float(result["threshold"])
    if bool(result["is_anomaly"]) != expected:
        raise ValueError("PatchCore anomaly flag does not match its score and threshold.")
    return result


def validate_inspection_export(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=["id", "status", "provenance", "conflict_flag"])
    return INSPECTION_EXPORT_SCHEMA.validate(frame, lazy=True)
