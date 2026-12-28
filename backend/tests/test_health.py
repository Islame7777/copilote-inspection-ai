def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_login_local_redirige_vers_app_sans_formulaire_auth(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert response.history and response.history[0].status_code == 307
    assert str(response.url).endswith("/app")
    assert 'id="api-key"' not in response.text
    assert 'type="password"' not in response.text
    assert 'id="content"' in response.text
    assert client.get("/static/vistara-sidebar.svg").status_code == 200
    assert client.get("/static/echarts.min.js").status_code == 200
    assert client.get("/static/gsap.min.js").status_code == 200


def test_landing_page_and_copilot_routes_are_separate(client):
    landing = client.get("/")
    copilot = client.get("/app")

    assert landing.status_code == 200
    assert 'data-phase="sunset"' in landing.text
    assert 'data-phase="twilight"' in landing.text
    assert 'data-phase="night"' in landing.text
    assert 'href="/app"' in landing.text
    assert copilot.status_code == 200
    assert 'id="content"' in copilot.text


def test_monitoring_status_reports_real_readiness_probe_results(client, monkeypatch):
    from app import main

    class ReadyResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    calls = []

    def fake_urlopen(url, timeout):
        calls.append((url, timeout))
        if "grafana" in url:
            raise OSError("not running")
        return ReadyResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    response = client.get("/monitoring/status")

    assert response.status_code == 200
    assert response.json()["components"]["prometheus"]["status"] == "operationnel"
    assert response.json()["components"]["grafana"]["status"] == "indisponible"
    assert len(calls) == 2


def test_monitoring_summary_uses_fixed_prometheus_queries_and_marks_missing_series(client, monkeypatch):
    import json

    calls = []

    class QueryResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({"data": {"result": [{"value": ["1", "7"]}]}}).encode()

    def fake_urlopen(request, timeout):
        calls.append((request.full_url, timeout))
        return QueryResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    response = client.get("/monitoring/summary")

    assert response.status_code == 200
    assert response.json()["status"] == "operationnel"
    assert response.json()["values"]["http_requests_total"] == 7.0
    assert len(calls) == 6
    assert all("query=" in url for url, _ in calls)
