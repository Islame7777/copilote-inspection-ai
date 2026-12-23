import io

import pytest
from PIL import Image

from app import main


def image_png():
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), color="white").save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


def post_inspection(client, piece_type="surface_acier"):
    return client.post(
        "/inspections",
        files={"image": ("test.png", image_png(), "image/png")},
        data={"piece_type": piece_type},
    )


def fail_if_called(**kwargs):
    raise AssertionError("Ce détecteur ne devrait pas être appelé")


YOLO_RESULT = {
    "modele": "test.onnx",
    "n_defauts": 1,
    "defauts": [
        {"classe": "crazing", "confiance": 0.9, "boite": [10, 10, 50, 50]}
    ],
}

PATCHCORE_ANOMALY = {
    "image_score": 5.2,
    "threshold": 4.3461,
    "is_anomaly": True,
    "prediction": "anomaly",
    "anomaly_map_path": "/data/anomaly_maps/test_anomaly_map.png",
    "map_min": 0.1,
    "map_max": 5.2,
    "map_mean": 1.0,
}

PATCHCORE_NORMAL = {
    **PATCHCORE_ANOMALY,
    "image_score": 3.1,
    "is_anomaly": False,
    "prediction": "normal",
}


# ---------- surface_acier (YOLO) ----------

def test_create_inspection_valid_image(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: YOLO_RESULT)
    monkeypatch.setattr(main.patchcore, "detect_anomalies", fail_if_called)

    response = post_inspection(client, "surface_acier")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert body["piece_type"] == "surface_acier"
    assert body["detections"]["detector"] == "YOLO11"
    assert body["detections"]["results"] == YOLO_RESULT
    assert body["detections"]["model_provenance"]["name"] == "yolo11"
    assert body["detections"]["model_provenance"]["engine"] == "onnxruntime-cpu"
    persisted = client.get(f"/inspections/{body['id']}").json()
    assert persisted["detections"]["model_provenance"] == body["detections"]["model_provenance"]
    assert "processing_time_ms" in body
    assert "id" in body


def test_create_inspection_persists_operator_description_in_report_and_context(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: YOLO_RESULT)
    response = client.post(
        "/inspections",
        files={"image": ("test.png", image_png(), "image/png")},
        data={"description": "Rayure près de la soudure, côté gauche."},
    )

    assert response.status_code == 200
    body = response.json()
    persisted = client.get(f"/inspections/{body['id']}").json()
    report = client.get(f"/inspections/{body['id']}/report").json()
    assert persisted["description"] == "Rayure près de la soudure, côté gauche."
    assert "description_operateur" in body["decision"]["modalites"]
    assert report["observation_operateur"] == persisted["description"]


def test_create_inspection_invalid_image(client, monkeypatch):
    def invalid_image(**kwargs):
        raise ValueError("Image de test invalide")

    monkeypatch.setattr(main.vision, "detecter", invalid_image)

    response = post_inspection(client, "surface_acier")

    assert response.status_code == 400
    assert "Image invalide" in response.json()["detail"]


def test_missing_onnx_model(client, monkeypatch):
    def missing_model(**kwargs):
        raise FileNotFoundError("Modèle ONNX introuvable : test.onnx")

    monkeypatch.setattr(main.vision, "detecter", missing_model)

    response = post_inspection(client, "surface_acier")

    assert response.status_code == 503
    assert "Modèle de détection indisponible" in response.json()["detail"]


def test_correction_humaine_est_validee_et_journalisee(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {
        "modele": "test.onnx", "n_defauts": 0, "defauts": []
    })
    created = post_inspection(client).json()
    response = client.post(f"/inspections/{created['id']}/corrections", json={
        "technicien": "tech-test",
        "boites_ajoutees_ou_corrigees": [{"classe": "corrosion", "boite": [5, 6, 50, 60]}],
        "detections_supprimees": [],
    })
    assert response.status_code == 201
    assert response.json()["statut"] == "en_attente_de_revue_dataset"
    queue = client.get("/learning/queue").json()["corrections"]
    assert len(queue) == 1
    assert queue[0]["details"]["boites_ajoutees_ou_corrigees"][0]["classe"] == "corrosion"
    assert queue[0]["eligible_for_training"] is False


def test_correction_hors_image_est_refusee(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {
        "modele": "test.onnx", "n_defauts": 0, "defauts": []
    })
    created = post_inspection(client).json()
    response = client.post(f"/inspections/{created['id']}/corrections", json={
        "technicien": "tech-test",
        "boites_ajoutees_ou_corrigees": [{"classe": "corrosion", "boite": [5, 6, 500, 600]}],
    })
    assert response.status_code == 422
    assert client.get("/learning/queue").json()["corrections"] == []


# ---------- metal_nut (PatchCore) ----------

def test_metal_nut_anomaly_detected(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", fail_if_called)
    monkeypatch.setattr(
        main.patchcore, "detect_anomalies", lambda *a, **k: PATCHCORE_ANOMALY
    )

    response = post_inspection(client, "metal_nut")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert body["piece_type"] == "metal_nut"
    assert body["detections"]["detector"] == "PatchCore"
    assert body["detections"]["is_anomaly"] is True
    assert body["detections"]["prediction"] == "anomaly"
    assert body["detections"]["image_score"] == 5.2


def test_metal_nut_normal(client, monkeypatch):
    monkeypatch.setattr(
        main.patchcore, "detect_anomalies", lambda *a, **k: PATCHCORE_NORMAL
    )

    response = post_inspection(client, "metal_nut")

    assert response.status_code == 200
    assert response.json()["detections"]["prediction"] == "normal"


def test_heatmap_patchcore_est_servie_depuis_le_repertoire_autorise(client, monkeypatch, tmp_path):
    output = tmp_path / "maps"
    output.mkdir()
    heatmap = output / "actual-map.png"
    Image.new("L", (8, 8), 128).save(heatmap)
    monkeypatch.setattr(main.patchcore, "OUTPUT_DIR", output)
    monkeypatch.setattr(main.patchcore, "detect_anomalies", lambda *args, **kwargs: {
        **PATCHCORE_ANOMALY, "anomaly_map_path": str(heatmap)
    })
    created = post_inspection(client, "metal_nut").json()
    response = client.get(f"/inspections/{created['id']}/heatmap")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_heatmap_hors_du_repertoire_est_inaccessible(client, monkeypatch, tmp_path):
    output = tmp_path / "maps"
    output.mkdir()
    elsewhere = tmp_path / "not-a-map.png"
    Image.new("L", (8, 8), 0).save(elsewhere)
    monkeypatch.setattr(main.patchcore, "OUTPUT_DIR", output)
    monkeypatch.setattr(main.patchcore, "detect_anomalies", lambda *args, **kwargs: {
        **PATCHCORE_ANOMALY, "anomaly_map_path": str(elsewhere)
    })
    created = post_inspection(client, "metal_nut").json()
    response = client.get(f"/inspections/{created['id']}/heatmap")
    assert response.status_code == 404


def test_metal_nut_model_missing(client, monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError("Backbone introuvable : /models/test.pt")

    monkeypatch.setattr(main.patchcore, "detect_anomalies", missing)

    response = post_inspection(client, "metal_nut")

    assert response.status_code == 503
    assert "Modèle de détection indisponible" in response.json()["detail"]


def test_metal_nut_invalid_image(client, monkeypatch):
    def invalid(*a, **k):
        raise ValueError("Impossible de lire l'image")

    monkeypatch.setattr(main.patchcore, "detect_anomalies", invalid)

    response = post_inspection(client, "metal_nut")

    assert response.status_code == 400
    assert "Image invalide" in response.json()["detail"]


# ---------- validation des entrées, validation humaine ----------

def test_unknown_piece_type_rejected(client):
    response = post_inspection(client, "piece_inconnue")
    assert response.status_code == 422


def test_validate_inspection(client, monkeypatch):
    monkeypatch.setattr(
        main.vision,
        "detecter",
        lambda **kwargs: {"modele": "test.onnx", "n_defauts": 0, "defauts": []},
    )

    created = post_inspection(client, "surface_acier")
    assert created.status_code == 200
    inspection_id = created.json()["id"]
    assert created.json()["status"] == "pending"

    validated = client.post(
        f"/inspections/{inspection_id}/validate",
        params={"technicien": "test-technicien"},
    )
    assert validated.status_code == 200
    assert validated.json()["status"] == "validated"
    assert validated.json()["validated_by"] == "test-technicien"

    fetched = client.get(f"/inspections/{inspection_id}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "validated"


def test_get_unknown_inspection(client):
    response = client.get("/inspections/999999")
    assert response.status_code == 404
