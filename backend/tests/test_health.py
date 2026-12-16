def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_login_local_est_clair_sur_absence_auth_et_charge_le_logo_transparent(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert "authentification et les rôles ne sont pas configurés" in response.text
    assert "/static/vistara-login.svg" in response.text
    assert client.get("/static/echarts.min.js").status_code == 200
    assert client.get("/static/gsap.min.js").status_code == 200
