import pytest
from starlette.websockets import WebSocketDisconnect


def test_local_routes_work_without_api_key_or_cookie(client, monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("LOCAL_DEMO_SESSION", raising=False)
    for path in ("/health", "/inspections?limit=1", "/system/status", "/analytics/overview"):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)


@pytest.mark.parametrize("host", ["attacker.invalid", "localhost.evil.invalid", "127.0.0.1:9000"])
def test_http_rejects_non_local_or_unexpected_host(client, host):
    response = client.get("/health", headers={"Host": host})
    assert response.status_code == 403


@pytest.mark.parametrize("origin", ["http://attacker.invalid", "null", "https://127.0.0.1:8000"])
def test_http_rejects_external_or_mismatched_origin(client, origin):
    response = client.get("/health", headers={"Origin": origin})
    assert response.status_code == 403


def test_same_origin_mutation_works_without_credentials(client):
    response = client.post("/voice/commands/parse", json={"transcription": "inspecter"},
                           headers={"Origin": "http://127.0.0.1:8000"})
    assert response.status_code == 200


def test_live_websocket_requires_local_same_origin(client):
    with client.websocket_connect(
        "/ws/live", headers={"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"}
    ) as websocket:
        assert websocket.receive_json()["type"] == "ready"

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/ws/live", headers={"Host": "127.0.0.1:8000", "Origin": "http://attacker.invalid"}
        ):
            pass


def test_openapi_no_longer_advertises_api_key_auth(client):
    schema = client.get("/openapi.json").json()
    assert "ApiKeyAuth" not in schema.get("components", {}).get("securitySchemes", {})
    assert "security" not in schema["paths"]["/inspections"]["get"]
