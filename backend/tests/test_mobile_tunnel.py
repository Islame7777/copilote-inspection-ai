from io import BytesIO
import time

from PIL import Image
import pytest
from starlette.websockets import WebSocketDisconnect

from app import main


PUBLIC_BASE = "https://vistara-check-7.trycloudflare.com"


@pytest.fixture(autouse=True)
def clear_mobile_sessions():
    with main.MOBILE_SESSIONS_LOCK:
        main.MOBILE_SESSIONS.clear()
    yield
    with main.MOBILE_SESSIONS_LOCK:
        main.MOBILE_SESSIONS.clear()


def create_public_session(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", PUBLIC_BASE)
    response = client.post("/mobile/sessions", json={})
    assert response.status_code == 200, response.text
    return response.json()


def test_session_uses_configured_public_url_and_qr(client, monkeypatch):
    session = create_public_session(client, monkeypatch)
    assert len(session["token"]) == 43
    assert session["url"] == f"{PUBLIC_BASE}/mobile/{session['token']}"

    qr_inputs = []
    qr_class = main.qrcode.QRCode

    class CapturingQRCode(qr_class):
        def add_data(self, data, optimize=20):
            qr_inputs.append(data)
            return super().add_data(data, optimize=optimize)

    monkeypatch.setattr(main.qrcode, "QRCode", CapturingQRCode)

    response = client.get(session["qr_url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    qr_image = Image.open(BytesIO(response.content))
    assert qr_image.format == "PNG"
    assert qr_image.width > 100
    assert qr_inputs == [session["url"]]


def test_public_mobile_page_is_bound_to_allowed_host(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", PUBLIC_BASE)
    session = client.post("/mobile/sessions", json={"station_name": "Ligne A"}).json()
    headers = {"Host": "127.0.0.1:8080"}
    response = client.get(f"/mobile/{session['token']}", headers=headers)
    assert response.status_code == 200
    assert "navigator.mediaDevices.getUserMedia" in response.text
    assert "data:image/svg+xml;base64," in response.text
    assert "Connecter la caméra" in response.text
    assert "Analyser les photos sélectionnées" in response.text
    assert "indexedDB.open" in response.text
    assert "Ligne A" in response.text
    assert "wss://'+location.host" not in response.text

    rejected = client.get(
        f"/mobile/{session['token']}", headers={"Host": "attacker.invalid"}
    )
    assert rejected.status_code == 403
    forged_origin = client.get(
        f"/mobile/{session['token']}",
        headers={"Host": "127.0.0.1:8080", "Origin": "https://attacker.invalid"},
    )
    assert forged_origin.status_code == 403


def test_public_websocket_accepts_exact_host_and_origin(client, monkeypatch):
    session = create_public_session(client, monkeypatch)
    headers = {
        "Host": "127.0.0.1:8080",
        "Origin": PUBLIC_BASE,
    }
    with client.websocket_connect(f"/ws/mobile/phone/{session['token']}", headers=headers) as ws:
        assert ws.receive_json() == {"type": "ready", "fps": 3}
        ws.send_json({"type": "camera_state", "connected": True})
        status = client.get(f"/mobile/sessions/{session['token']}/status").json()
        assert status["phone_connected"] is True
        assert status["camera_connected"] is True
        assert status["station_name"] is None


def test_mobile_status_reports_real_desktop_and_station_state(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", PUBLIC_BASE)
    session = client.post("/mobile/sessions", json={"station_name": "Ligne B"}).json()
    status_url = f"/mobile/sessions/{session['token']}/status"
    status = client.get(status_url)
    assert status.status_code == 200
    assert status.json()["station_name"] == "Ligne B"
    assert status.json()["phone_connected"] is False
    assert status.json()["desktop_connected"] is False
    assert client.delete(f"/mobile/sessions/{session['token']}").status_code == 200
    assert client.get(status_url).status_code == 410


def test_public_mobile_analysis_uses_real_inspection_route_and_session_history(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", PUBLIC_BASE)
    monkeypatch.setattr(main.vision, "detecter", lambda **_kwargs: {
        "modele": "fixture.onnx", "n_defauts": 1,
        "defauts": [{"classe": "crazing", "confiance": 0.91, "boite": [2, 3, 20, 24]}],
    })
    session = client.post("/mobile/sessions", json={"station_name": "Ligne mobile QA"}).json()
    image = BytesIO()
    Image.new("RGB", (80, 60), (120, 130, 140)).save(image, format="JPEG")
    control_headers = {"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"}
    with client.websocket_connect(f"/ws/mobile/control/{session['token']}", headers=control_headers) as control:
        assert control.receive_json()["type"] == "ready"
        response = client.post(f"/mobile/{session['token']}/analyze",
            headers={"Host": "127.0.0.1:8080", "Origin": PUBLIC_BASE},
            files={"image": ("piece.jpg", image.getvalue(), "image/jpeg")},
            data={"piece_type": "surface_acier", "equipment_name": "Ligne mobile QA"})
        update = control.receive_json()
        assert update["type"] == "mobile_inspection_result"
    assert response.status_code == 200, response.text
    result = response.json()
    assert update["inspection_id"] == result["id"]
    assert result["detections"]["detector"] == "YOLO11"
    assert result["detections"]["results"]["defauts"][0]["classe"] == "crazing"
    saved = client.get(f"/inspections/{result['id']}").json()
    assert saved["equipment"] == "Ligne mobile QA"
    captures = client.get(f"/mobile/sessions/{session['token']}/captures").json()["captures"]
    assert len(captures) == 1
    assert captures[0]["detector"] == "YOLO11"
    assert captures[0]["verdict"] == "anomaly"
    assert client.get(captures[0]["image_url"]).status_code == 200


def test_lan_mode_keeps_private_https_gateway(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", "")
    response = client.post("/mobile/sessions", json={"phone_host": "192.168.137.1"})
    assert response.status_code == 200
    session = response.json()
    assert session["connection_mode"] == "lan"
    assert session["url"] == f"https://192.168.137.1:8443/mobile/{session['token']}"
    with client.websocket_connect(
        f"/ws/mobile/phone/{session['token']}",
        headers={"Host": "192.168.137.1:8443", "Origin": "https://192.168.137.1:8443"},
    ) as ws:
        assert ws.receive_json() == {"type": "ready", "fps": 3}


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "attacker.invalid", "Origin": PUBLIC_BASE},
        {"Host": "127.0.0.1:8080", "Origin": "https://attacker.invalid"},
        {"Host": "127.0.0.1:8080", "Origin": "null"},
    ],
)
def test_public_websocket_rejects_untrusted_host_or_origin(client, monkeypatch, headers):
    session = create_public_session(client, monkeypatch)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/mobile/phone/{session['token']}", headers=headers):
            pass


@pytest.mark.parametrize("path", ["/ws/mobile/control", "/ws/live"])
def test_non_phone_websockets_reject_cloudflare_gateway(client, monkeypatch, path):
    session = create_public_session(client, monkeypatch)
    token_path = f"{path}/{session['token']}" if path.endswith("control") else path
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            token_path,
            headers={"Host": "127.0.0.1:8080", "Origin": PUBLIC_BASE},
        ):
            pass


def test_mobile_control_websocket_remains_local(client, monkeypatch):
    session = create_public_session(client, monkeypatch)
    with client.websocket_connect(
        f"/ws/mobile/control/{session['token']}",
        headers={"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"},
    ) as ws:
        assert ws.receive_json()["type"] == "ready"


def test_expired_and_revoked_sessions_are_rejected(client, monkeypatch):
    session = create_public_session(client, monkeypatch)
    with main.MOBILE_SESSIONS_LOCK:
        main.MOBILE_SESSIONS[session["token"]]["expires_at"] = time.monotonic() - 1
    assert client.get(session["qr_url"]).status_code == 404
    assert client.get(
        f"/mobile/{session['token']}", headers={"Host": "127.0.0.1:8080"}
    ).status_code == 403

    session = create_public_session(client, monkeypatch)
    assert client.delete(f"/mobile/sessions/{session['token']}").json() == {"revoked": True}
    assert client.get(session["qr_url"]).status_code == 404


def test_public_gateway_cannot_reach_non_mobile_routes(client, monkeypatch):
    create_public_session(client, monkeypatch)
    headers = {"Host": "127.0.0.1:8080"}
    assert client.get("/health", headers=headers).status_code == 403
    assert client.get("/analytics/overview", headers=headers).status_code == 403
    assert client.get("/openapi.json", headers=headers).status_code == 403

    spoofed = {
        "Host": "attacker.invalid",
        "X-Forwarded-Host": "127.0.0.1:8000",
        "X-Forwarded-Proto": "http",
    }
    assert client.get("/health", headers=spoofed).status_code == 403


def test_public_base_rejects_non_cloudflare_or_non_https_url(client, monkeypatch):
    monkeypatch.setattr(main, "MOBILE_PUBLIC_BASE_URL", "https://example.org")
    response = client.post("/mobile/sessions", json={})
    assert response.status_code == 503
