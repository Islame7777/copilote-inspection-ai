from io import BytesIO
from pathlib import Path

from PIL import Image
import torch

from app import main, object_learning


PUBLIC_BASE = "https://vistara-line-check.trycloudflare.com"


def _session(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", PUBLIC_BASE)
    response = client.post("/mobile/sessions", json={})
    assert response.status_code == 200
    return response.json()


def _jpeg():
    stream = BytesIO()
    Image.new("RGB", (320, 240), (120, 130, 140)).save(stream, format="JPEG")
    return stream.getvalue()


def test_one_photo_can_finish_object_learning_over_control_socket(client, monkeypatch, tmp_path):
    monkeypatch.setattr(object_learning, "STAGING_ROOT", tmp_path / "staging")
    monkeypatch.setattr(object_learning, "OBJECT_ROOT", tmp_path / "objects")
    monkeypatch.setattr(object_learning, "image_quality", lambda _: {"accepted": True, "focus_score": 90, "brightness": 120})
    monkeypatch.setattr(object_learning, "train_object", lambda name, object_id, photos, stage:
                        {"name": name, "object_id": object_id, "memory_photos": len(photos),
                         "threshold": 0.25, "threshold_method": "test fixture", "status": "ready"})
    session = _session(client, monkeypatch)
    control_headers = {"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"}
    with client.websocket_connect(f"/ws/mobile/control/{session['token']}", headers=control_headers) as control:
        assert control.receive_json()["type"] == "ready"
        control.send_json({"type": "start_training", "name": "Clou test"})
        assert control.receive_json()["type"] == "training_started"
        with main.MOBILE_SESSIONS_LOCK:
            main.MOBILE_SESSIONS[session["token"]]["latest_frame"] = _jpeg()
        control.send_json({"type": "keep_training_photo"})
        progress = control.receive_json()
        assert progress["type"] == "training_progress"
        assert progress["count"] == 1
        control.send_json({"type": "finish_training"})
        complete = control.receive_json()
        assert complete["type"] == "training_complete"
        assert complete["object"]["memory_photos"] == 1


def test_patchcore_training_threshold_supports_one_or_multiple_photos(monkeypatch, tmp_path):
    monkeypatch.setattr(object_learning, "STAGING_ROOT", tmp_path / "staging-root")
    monkeypatch.setattr(object_learning, "OBJECT_ROOT", tmp_path / "objects")
    monkeypatch.setattr(object_learning, "_backbone", lambda: object())
    count = object_learning.patchcore.FEATURE_MAP_SIZE
    dimensions = object_learning.patchcore.FEATURE_DIMENSION

    def features(_model, path: Path):
        offset = 0.0 if path.name == "one.jpg" else 0.1
        return torch.arange(count * count * dimensions, dtype=torch.float32).reshape(
            1, count * count, dimensions
        ) / (count * count * dimensions) + offset

    monkeypatch.setattr(object_learning, "_features", features)
    one = tmp_path / "one.jpg"
    two = tmp_path / "two.jpg"
    one.write_bytes(b"fixture image one")
    two.write_bytes(b"fixture image two")
    single = object_learning.train_object("Clou", "clou", [str(one)], str(tmp_path / "stage-one"))
    multiple = object_learning.train_object("Boulon", "boulon", [str(one), str(two)], str(tmp_path / "stage-two"))
    assert single["memory_photos"] == 1
    assert single["threshold_method"] == "leave_one_patch_out_max_neighbor_distance_single_photo"
    assert 0 <= single["threshold"] < float("inf")
    assert multiple["memory_photos"] == 2
    assert multiple["threshold_method"] == "leave_one_photo_out_max_patch_distance"
    assert 0 <= multiple["threshold"] < float("inf")


def test_training_refuses_twenty_first_photo(client, monkeypatch, tmp_path):
    monkeypatch.setattr(object_learning, "STAGING_ROOT", tmp_path / "staging")
    monkeypatch.setattr(object_learning, "OBJECT_ROOT", tmp_path / "objects")
    monkeypatch.setattr(object_learning, "image_quality", lambda _: {"accepted": True, "focus_score": 90, "brightness": 120})
    session = _session(client, monkeypatch)
    control_headers = {"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"}
    with client.websocket_connect(f"/ws/mobile/control/{session['token']}", headers=control_headers) as control:
        assert control.receive_json()["type"] == "ready"
        control.send_json({"type": "start_training", "name": "Pièce limite"})
        assert control.receive_json()["type"] == "training_started"
        for index in range(20):
            with main.MOBILE_SESSIONS_LOCK:
                main.MOBILE_SESSIONS[session["token"]]["latest_frame"] = f"jpeg-{index}".encode()
            control.send_json({"type": "keep_training_photo"})
            progress = control.receive_json()
            assert progress["type"] == "training_progress"
            assert progress["count"] == index + 1
        with main.MOBILE_SESSIONS_LOCK:
            main.MOBILE_SESSIONS[session["token"]]["latest_frame"] = b"jpeg-21"
        control.send_json({"type": "keep_training_photo"})
        rejected = control.receive_json()
        assert rejected["type"] == "error"
        assert "20" in rejected["message"]
        assert len(main.MOBILE_SESSIONS[session["token"]]["training"]["photos"]) == 20


def test_mobile_capture_persists_image_piece_and_real_result_fields(client, monkeypatch):
    session = _session(client, monkeypatch)
    monkeypatch.setattr(object_learning, "list_objects", lambda: [{"object_id": "clou", "name": "Clou", "threshold": 0.25}])
    monkeypatch.setattr(object_learning, "image_quality", lambda _: {"accepted": True, "focus_score": 90, "brightness": 120})
    monkeypatch.setattr(object_learning, "inspect_object", lambda *_args:
                        {"object_id": "clou", "object_name": "Clou", "score": 0.1,
                         "threshold": 0.25, "verdict": "normal", "heatmap_png": b"png"})
    phone_headers = {"Host": "127.0.0.1:8080", "Origin": PUBLIC_BASE}
    control_headers = {"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"}
    with client.websocket_connect(f"/ws/mobile/phone/{session['token']}", headers=phone_headers) as phone:
        assert phone.receive_json()["type"] == "ready"
        with client.websocket_connect(f"/ws/mobile/control/{session['token']}", headers=control_headers) as control:
            assert control.receive_json()["type"] == "ready"
            assert control.receive_json()["type"] == "phone_connected"
            control.send_json({"type": "inspect_object", "object_id": "clou"})
            assert control.receive_json()["type"] == "inspection_started"
            control.send_json({"type": "capture_piece"})
            assert control.receive_json()["type"] == "capture_queued"
            phone.send_bytes(_jpeg())
            status = client.get(f"/mobile/{session['token']}/status").json()
            assert status["camera_connected"] is True
            assert status["camera_frames_received"] >= 1
            assert control.receive_bytes() == _jpeg()
            inspection = control.receive_json()
            assert inspection["type"] == "inspection_result", inspection
            captured = control.receive_json()
            assert captured["type"] == "piece_captured"
            assert captured["inspection_id"] > 0
            assert captured["verdict"] == "normal"
            assert phone.receive_json()["accepted"] is True
            assert control.receive_bytes() == _jpeg()

    rows = client.get(f"/mobile/sessions/{session['token']}/captures").json()["captures"]
    assert len(rows) == 1
    assert rows[0]["object_id"] == "clou"
    assert rows[0]["verdict"] == "normal"
    image = client.get(rows[0]["image_url"])
    assert image.status_code == 200
    assert Image.open(BytesIO(image.content)).format == "JPEG"


def test_delete_patchcore_memory_is_scoped_to_learned_object_root(monkeypatch, tmp_path):
    root = tmp_path / "objects"
    memory = root / "clou-test"
    memory.mkdir(parents=True)
    (memory / "manifest.json").write_text("{}", encoding="utf-8")
    (memory / "coreset.pt").write_bytes(b"learned memory")
    monkeypatch.setattr(object_learning, "OBJECT_ROOT", root)

    assert object_learning.delete_object_memory("clou-test") is True
    assert not memory.exists()
    assert object_learning.delete_object_memory("clou-test") is False
