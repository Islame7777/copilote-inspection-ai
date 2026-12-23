import hashlib
import io
import json

from PIL import Image

from app import main


def test_model_provenance_uses_content_sha256(monkeypatch, tmp_path):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"actual-model-test-bytes")
    monkeypatch.setattr(main.vision, "MODEL_PATH", str(model))

    provenance = main._model_provenance(main.PieceType.surface_acier)

    expected = hashlib.sha256(model.read_bytes()).hexdigest()
    assert provenance["artifact_sha256"] == {"model": expected}
    manifest = json.dumps({"model": expected}, sort_keys=True, separators=(",", ":"))
    assert provenance["version"] == f"sha256:{hashlib.sha256(manifest.encode()).hexdigest()}"
    assert provenance["engine"] == "onnxruntime-cpu"


def test_metrics_expose_ai_inference_and_pipeline(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {
        "modele": "fixture.onnx", "n_defauts": 0, "defauts": []
    })
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buffer, format="PNG")
    response = client.post("/inspections", files={
        "image": ("sample.png", buffer.getvalue(), "image/png")
    })
    assert response.status_code == 200

    metrics = client.get("/metrics").text
    assert 'vistara_model_inferences_total{model="yolo11",model_version="sha256:' in metrics
    assert 'outcome="success"} 1' in metrics
    assert "vistara_model_inference_duration_seconds_bucket" in metrics
    assert 'vistara_yolo_detections_total{model_version="sha256:' in metrics
    assert "vistara_inspection_pipeline_duration_seconds_bucket" in metrics
    assert 'vistara_pipeline_stage_total{stage="image_validation",outcome="success"}' in metrics
    assert 'vistara_dependency_up{dependency="postgresql"} 1' in metrics


def test_transcription_metrics_do_not_include_transcript_or_file_path(client, monkeypatch, tmp_path):
    audio = tmp_path / "voice.wav"
    audio.write_bytes(b"test")
    monkeypatch.setattr(main.voice, "transcrire", lambda path: {"texte": "private phrase", "statut": "ok"})

    result = main._transcrire_mesure(str(audio))
    metrics = client.get("/metrics").text

    assert result["statut"] == "ok"
    assert 'vistara_transcriptions_total{outcome="ok"} 1' in metrics
    assert 'vistara_transcription_duration_seconds_bucket' in metrics
    assert "private phrase" not in metrics
    assert str(audio) not in metrics
