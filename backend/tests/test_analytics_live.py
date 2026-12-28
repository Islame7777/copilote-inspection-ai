import io
import json
from PIL import Image
import pytest

from app import main


def _png_bytes():
    output = io.BytesIO()
    Image.new("RGB", (64, 48), "white").save(output, format="PNG")
    return output.getvalue()


def _inspection(client, monkeypatch, defects=None):
    result = {"modele": "fixture.onnx", "n_defauts": len(defects or []),
              "defauts": defects or []}
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: result)
    response = client.post("/inspections", files={
        "image": ("sample.png", _png_bytes(), "image/png")
    }, data={"piece_type": "surface_acier", "equipment_name": "P-7", "provenance": "reelle"})
    assert response.status_code == 200
    return response.json()


def test_analytics_et_evenements_reposent_sur_inspections_persistantes(client, monkeypatch):
    created = _inspection(client, monkeypatch, [
        {"classe": "scratches", "confiance": .8, "boite": [1, 2, 20, 30]}
    ])
    overview = client.get("/analytics/overview").json()
    assert overview["total_inspections"] == 1
    assert overview["non_verified_excluded"] is True
    assert overview["total_defects"] == 1
    assert overview["defects_by_class"] == {"scratches": 1}
    assert overview["inspections_by_equipment"] == {"P-7": 1}
    assert overview["average_vision_ms"] is not None
    events = client.get(f"/inspections/{created['id']}/events").json()["events"]
    assert {e["type"] for e in events} >= {
        "image_received", "vision_inference", "rag_search", "decision_created",
        "report_draft_created",
    }
    csv_response = client.get("/analytics/export.csv")
    assert csv_response.status_code == 200
    assert "inspection_id,created_at,equipment" in csv_response.text


def test_correlation_id_http_est_conserve_dans_les_evenements(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {"modele": "fixture.onnx", "defauts": []})
    response = client.post("/inspections", headers={"X-Correlation-ID": "audit-correlation-42"},
                           files={"image": ("sample.png", _png_bytes(), "image/png")},
                           data={"provenance": "reelle"})
    assert response.status_code == 200
    assert response.headers["x-correlation-id"] == "audit-correlation-42"
    events = client.get(f"/inspections/{response.json()['id']}/events").json()["events"]
    assert events
    assert {event["correlation_id"] for event in events} == {"audit-correlation-42"}


def test_filtres_inspection_et_dashboard(client, monkeypatch):
    _inspection(client, monkeypatch, [])
    assert client.get("/inspections?equipment=absent").json()["count"] == 0
    assert client.get("/inspections?status=pending").json()["count"] == 1
    assert client.get("/analytics/overview?equipment=P-7").json()["total_inspections"] == 1


def test_analytics_exclut_par_defaut_les_inspections_non_verifiees(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {
        "modele": "fixture.onnx", "n_defauts": 0, "defauts": []
    })
    response = client.post("/inspections", files={
        "image": ("sample.png", _png_bytes(), "image/png")
    })
    assert response.status_code == 200
    assert response.json()["provenance"] == "non_verifiee"
    assert client.get("/analytics/overview").json()["total_inspections"] == 0
    assert client.get("/analytics/overview?provenance=toutes").json()["total_inspections"] == 1
    assert client.get(f"/inspections/{response.json()['id']}").json()["provenance"] == "non_verifiee"


def test_demo_neu_det_est_badgee_exclue_par_defaut_et_filtrable(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {
        "modele": "fixture.onnx", "n_defauts": 2,
        "defauts": [
            {"classe": "crazing", "confiance": .8, "boite": [1, 2, 20, 30]},
            {"classe": "scratches", "confiance": .7, "boite": [22, 2, 40, 30]},
        ],
    })
    response = client.post("/inspections", files={
        "image": ("neu_det_validation.jpg", _png_bytes(), "image/jpeg")
    }, data={"piece_type": "surface_acier", "equipment_name": "NEU-DET validation",
             "provenance": "demo", "image_source": "dataset_demo",
             "dataset_label": "NEU-DET", "dataset_split": "validation"})
    assert response.status_code == 200
    assert response.json()["dataset_source"]["label"] == "Dataset public NEU-DET (exécution réelle du pipeline)"
    assert client.get("/analytics/overview?provenance=toutes").json()["total_inspections"] == 0
    included = client.get("/analytics/overview?provenance=toutes&include_neu_det=true")
    assert included.json()["total_inspections"] == 1
    assert included.json()["defects_by_class"] == {"crazing": 1, "scratches": 1}
    filtered = client.get("/analytics/overview?provenance=toutes&include_neu_det=true&defect=crazing")
    assert filtered.json()["total_inspections"] == 1
    assert filtered.json()["defects_by_class"] == {"crazing": 1}


def test_archivage_selectif_est_reversible_et_les_inspections_sont_conservees(client, monkeypatch):
    first = _inspection(client, monkeypatch, [])["id"]
    second = _inspection(client, monkeypatch, [])["id"]
    response = client.post("/inspections/archive", json={
        "inspection_ids": [first], "archive": True,
    })
    assert response.status_code == 200
    assert response.json()["changed_ids"] == [first]
    active = client.get("/inspections?limit=500").json()["inspections"]
    assert [row["id"] for row in active] == [second]
    archived = client.get("/inspections?include_archived=true&limit=500").json()["inspections"]
    assert {row["id"] for row in archived} == {first, second}
    assert client.get("/analytics/overview?provenance=toutes").json()["total_inspections"] == 1
    restored = client.post("/inspections/archive", json={
        "inspection_ids": [first], "archive": False,
    })
    assert restored.json()["changed_ids"] == [first]
    assert client.get("/inspections?limit=500").json()["count"] == 2


def test_commande_vocale_execute_yolo_apres_confirmation_et_journalise(client, monkeypatch):
    created = _inspection(client, monkeypatch, [])["id"]
    inference_calls = []

    def detect(path, **kwargs):
        inference_calls.append({"path": path, **kwargs})
        return {"modele": "fixture.onnx", "defauts": [
            {"classe": "scratches", "confiance": .77, "boite": [1, 1, 20, 20]},
            {"classe": "scratches", "confiance": .81, "boite": [80, 1, 99, 20]},
        ]}

    monkeypatch.setattr(main.vision, "detecter", detect)
    base = {"transcription": "Cherche les rayures sur la partie gauche"}
    pending = client.post(f"/inspections/{created}/voice-command", json=base)
    assert pending.status_code == 200
    assert pending.json()["statut"] == "confirmation_requise"
    assert inference_calls == []
    executed = client.post(f"/inspections/{created}/voice-command",
                           json={**base, "confirmer": True})
    assert executed.status_code == 200
    assert executed.json()["statut"] == "execute"
    assert executed.json()["n_detections"] == 1
    assert executed.json()["detections"][0]["boite"] == [1, 1, 20, 20]
    repeated = client.post(f"/inspections/{created}/voice-command",
                           json={**base, "confirmer": True})
    assert repeated.status_code == 200
    assert repeated.json()["statut"] == "deja_executee"
    assert len(inference_calls) == 1
    detail = client.get(f"/inspections/{created}").json()
    assert detail["detections"]["voice_command_result"]["score_calibre"] is False
    events = client.get(f"/inspections/{created}/events").json()["events"]
    assert any(event["type"] == "voice_command_vision_executed" for event in events)


def test_commande_vocale_de_classe_inconnue_ne_declenche_pas_yolo(client, monkeypatch):
    created = _inspection(client, monkeypatch, [])["id"]
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: pytest.fail("YOLO ne doit pas etre appele"))
    response = client.post(f"/inspections/{created}/voice-command", json={
        "transcription": "Cherche la corrosion", "confirmer": True,
    })
    assert response.status_code == 200
    assert response.json()["statut"] == "commande_non_supportee"


def test_alerte_anomalie_peut_etre_acquittee_et_auditee(client, monkeypatch):
    created = _inspection(client, monkeypatch, [
        {"classe": "crazing", "confiance": .91, "boite": [2, 3, 18, 20]}
    ])
    alerts = client.get("/alerts").json()["alerts"]
    assert alerts and alerts[0]["inspection_id"] == created["id"]
    form = {"technicien": "tech-test"}
    ack = client.post(f"/alerts/{alerts[0]['id']}/acknowledge", data=form)
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    assert client.get("/alerts?status=acknowledged").json()["alerts"][0]["acknowledged_by"] == "tech-test"


def test_assistant_sans_source_ne_genere_pas_de_reponse(client, monkeypatch):
    created = _inspection(client, monkeypatch, [])
    result = client.post(f"/assistant/inspections/{created['id']}/ask",
                         json={"question": "Quelle procédure appliquer ?"})
    assert result.status_code == 200
    assert result.json()["status"] == "aucune_source_pertinente"
    assert result.json()["answer"] is None
    assert result.json()["sources"] == []


def test_assistant_ollama_utilise_inspection_et_citations_retrouvees(client, monkeypatch):
    monkeypatch.setattr(main.rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    imported = client.post("/documents", files={
        "file": ("guide_test.txt", b"Verifier visuellement la zone detectee avant toute action.", "text/plain")
    }).json()
    created = _inspection(client, monkeypatch, [])
    import urllib.request

    def fake_urlopen(request, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        if url.endswith("/api/tags"):
            return io.BytesIO(json.dumps({"models": [{"name": "local-test"}]}).encode())
        payload = json.loads(request.data)
        assert "sorties_modele" in payload["prompt"]
        assert "I1" in payload["prompt"]
        assert "guide_test.txt" in payload["prompt"]
        return io.BytesIO(json.dumps({"response": "Vérifier la zone [D1]."}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    response = client.post(f"/assistant/inspections/{created['id']}/ask",
                           json={"question": "Que vérifier visuellement ?"})
    assert response.status_code == 200
    assert response.json()["status"] == "answer_generated"
    assert response.json()["model"] == "local-test"
    assert response.json()["sources"][0]["document_id"] == imported["document_id"]


def test_assistant_rejette_une_citation_ollama_inconnue(client, monkeypatch):
    monkeypatch.setattr(main.rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    client.post("/documents", files={"file": ("guide_test.txt", b"Inspection visuelle requise.", "text/plain")})
    created = _inspection(client, monkeypatch, [])
    import urllib.request

    def fake_urlopen(request, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        content = ({"models": [{"name": "local-test"}]} if url.endswith("/api/tags")
                   else {"response": "Suivre la procédure [D9]."})
        return io.BytesIO(json.dumps(content).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    response = client.post(f"/assistant/inspections/{created['id']}/ask",
                           json={"question": "Inspection visuelle requise ?"})
    assert response.status_code == 200
    assert response.json()["status"] == "citation_validation_failed"
    assert response.json()["answer"] is None


def test_mode_live_limite_une_inference_et_retourne_les_metriques(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter_image", lambda frame: {
        "modele": "fixture.onnx", "n_defauts": 1,
        "defauts": [{"classe": "scratches", "confiance": .8,
                     "boite": [1, 2, 20, 30]}],
    })
    with client.websocket_connect(
        "/ws/live?fps=3",
        headers={"Host": "127.0.0.1:8000", "Origin": "http://127.0.0.1:8000"},
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_bytes(_png_bytes())
        response = ws.receive_json()
        assert response["type"] == "result"
        assert response["detections"]["defauts"][0]["classe"] == "scratches"
        assert response["frames_analysed"] == 1
        assert response["inference_ms"] >= 0
        assert response["processing_fps"] > 0


def test_statut_composants_est_derive_de_controles_reels(client):
    response = client.get("/system/status")
    assert response.status_code == 200
    components = response.json()["components"]
    assert components["postgresql"]["status"] == "operationnel"
    assert components["yolo"]["status"] in {"disponible", "indisponible"}
    assert components["ollama"]["status"] in {"operationnel", "indisponible"}
