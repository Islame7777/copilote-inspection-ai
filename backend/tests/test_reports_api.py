from app import main


def make_inspection(client, monkeypatch, result):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: result)
    response = client.post(
        "/inspections",
        files={"image": ("inspection.png", b"image-bytes", "image/png")},
        data={"piece_type": "surface_acier", "equipment_name": "P-12"},
    )
    assert response.status_code == 200
    return response.json()


def test_creation_et_consultation_rapport_brouillon(client, monkeypatch):
    created = make_inspection(
        client, monkeypatch,
        {"modele": "test.onnx", "n_defauts": 1,
         "defauts": [{"classe": "scratches", "confiance": 0.9, "boite": [1, 2, 8, 9]}]},
    )
    assert created["decision"]["anomalie_observee"] is True
    assert created["rag"]["statut"] == "aucune_source"
    report = client.get(f"/inspections/{created['id']}/report")
    assert report.status_code == 200
    body = report.json()
    assert body["equipement"]["nom"] == "P-12"
    assert body["validation"]["statut"] == "draft"
    assert body["documents_rag"]["sources"] == []
    listed = client.get("/reports").json()["reports"]
    assert listed[0]["report_id"] == created["report_id"]


def test_validation_rapport_enregistre_technicien_et_commentaire(client, monkeypatch):
    created = make_inspection(client, monkeypatch, {"modele": "test.onnx", "defauts": []})
    report_id = created["report_id"]
    reviewed = client.post(f"/reports/{report_id}/review", json={
        "statut": "validated", "technicien": "tech-1", "commentaire": "Vérifié sur site"
    })
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "validated"
    report = client.get(f"/reports/{report_id}").json()
    assert report["validation"]["valide_par"] == "tech-1"
    assert report["validation"]["commentaire"] == "Vérifié sur site"
    assert client.get(f"/inspections/{created['id']}").json()["status"] == "validated"


def test_rejet_rapport_et_inspection(client, monkeypatch):
    created = make_inspection(client, monkeypatch, {"modele": "test.onnx", "defauts": []})
    response = client.post(
        f"/inspections/{created['id']}/reject",
        params={"technicien": "tech-2", "comment": "Informations insuffisantes"},
    )
    assert response.status_code == 200
    report = client.get(f"/inspections/{created['id']}/report").json()
    assert report["validation"]["statut"] == "rejected"
    assert report["validation"]["commentaire"] == "Informations insuffisantes"


def test_ordre_de_travail_cree_uniquement_en_brouillon_et_lie(client, monkeypatch):
    created = make_inspection(
        client, monkeypatch,
        {"modele": "test.onnx", "defauts": [{"classe": "crazing", "confiance": 0.8,
                                              "boite": [1, 2, 8, 9]}]},
    )
    assert "decision" in created["detections"]
    saved_before = client.get(f"/inspections/{created['id']}").json()
    assert saved_before["detections"]["decision"]["anomalie_observee"] is True
    response = client.post(f"/inspections/{created['id']}/work-orders", json={})
    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    assert response.json()["inspection_id"] == created["id"]
    listing = client.get(f"/inspections/{created['id']}/work-orders").json()
    assert listing["work_orders"][0]["status"] == "draft"


def test_aucun_ordre_de_travail_si_aucune_anomalie(client, monkeypatch):
    created = make_inspection(client, monkeypatch, {"modele": "test.onnx", "defauts": []})
    response = client.post(f"/inspections/{created['id']}/work-orders", json={})
    assert response.status_code == 409


def test_document_import_api_signale_modele_embedding_absent(client, monkeypatch):
    def no_model(_texts):
        from app.embeddings import EmbeddingIndisponible
        raise EmbeddingIndisponible("modèle embedding absent")

    monkeypatch.setattr(main.rag.embeddings, "encoder", no_model)
    response = client.post(
        "/documents", files={"file": ("procedure.txt", "Texte à indexer".encode("utf-8"), "text/plain")}
    )
    assert response.status_code == 503
    assert "modèle embedding absent" in response.json()["detail"]


def test_document_import_et_liste_api_avec_embedding_simule(client, monkeypatch):
    monkeypatch.setattr(main.rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    response = client.post(
        "/documents", files={"file": ("manuel.md", b"# Montage\n\nVerifier le boulon.", "text/markdown")}
    )
    assert response.status_code == 201
    listed = client.get("/documents").json()["documents"]
    assert listed[0]["nom"] == "manuel.md"
    found = client.post("/documents/search", json={"query": "inspection boulon"})
    assert found.status_code == 200
    assert found.json()["sources"][0]["document"] == "manuel.md"


def test_document_desactive_est_retenu_mais_exclu_des_recherches(client, monkeypatch):
    monkeypatch.setattr(main.rag.embeddings, "encoder", lambda texts: [[1.0, 0.0] for _ in texts])
    imported = client.post("/documents", data={"version": "v1"}, files={
        "file": ("procedure.txt", b"Verifier le serrage du boulon.", "text/plain")
    }).json()
    assert client.get("/documents").json()["documents"][0]["version"] == "v1"
    disabled = client.delete(f"/documents/{imported['document_id']}")
    assert disabled.status_code == 200
    assert client.get("/documents").json()["documents"] == []
    found = client.post("/documents/search", json={"query": "serrage boulon"})
    assert found.json()["statut"] == "aucune_source"


def test_interface_web_est_servie(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Copilote d’inspection industrielle" in response.text


def test_logo_vistara_officiel_est_servi_depuis_le_fichier_existant(client):
    response = client.get("/brand/logo.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_erreur_rag_ne_bloque_pas_l_inspection(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **kwargs: {"modele": "test.onnx", "defauts": []})

    def erreur_rag(*args, **kwargs):
        raise RuntimeError("index déconnecté")

    monkeypatch.setattr(main.rag, "rechercher", erreur_rag)
    response = client.post(
        "/inspections",
        files={"image": ("inspection.png", b"image-bytes", "image/png")},
        data={"piece_type": "surface_acier"},
    )
    assert response.status_code == 200
    assert response.json()["rag"]["statut"] == "erreur"
    assert response.json()["decision"]["verification_humaine_requise"] is True
