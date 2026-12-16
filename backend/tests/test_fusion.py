import io

import pytest
from PIL import Image

from app import fusion, main


def image_png():
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), color="white").save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


def yolo(classe, boite):
    return {"results": {"defauts": [{"classe": classe, "confiance": 0.9, "boite": boite}]}}


VIDE = {"results": {"defauts": []}}
TAILLE = (200, 200)


# Sortie BRUTE de vision.detecter (main.py l'enveloppe dans {"results": ...})
def yolo_brut(classe, boite):
    return {"modele": "test.onnx", "n_defauts": 1,
            "defauts": [{"classe": classe, "confiance": 0.9, "boite": boite}]}


VIDE_BRUT = {"modele": "test.onnx", "n_defauts": 0, "defauts": []}


# ---------- Logique de croisement (sans API) ----------

@pytest.mark.parametrize(
    "voix, detections, piece, attendu",
    [
        ("Rayure profonde près du bord supérieur.", yolo("scratches", [80, 5, 120, 40]), "surface_acier", "coherent"),
        ("Rayure profonde près du bord supérieur.", yolo("crazing", [80, 5, 120, 40]), "surface_acier", "conflit"),
        ("Craquelure visible, côté gauche.", yolo("crazing", [150, 80, 190, 120]), "surface_acier", "conflit"),
        ("Craquelure visible, côté gauche.", yolo("crazing", [10, 80, 50, 120]), "surface_acier", "coherent"),
        ("Aucun défaut visible sur cette pièce.", yolo("crazing", [10, 80, 50, 120]), "surface_acier", "conflit"),
        ("Aucun défaut visible sur cette pièce.", VIDE, "surface_acier", "coherent"),
        ("Inclusion détectée au centre de la tôle.", VIDE, "surface_acier", "conflit"),
        ("Pas de rayure mais une craquelure.", yolo("crazing", [10, 80, 50, 120]), "surface_acier", "coherent"),
        ("Fissure près de la soudure, côté gauche.", VIDE, "surface_acier", "conflit"),
        ("Bonjour, ça va ?", VIDE, "surface_acier", "voix_non_exploitable"),
        ("", VIDE, "surface_acier", "pas_de_voix"),
        ("Rayure fine sur le filetage de l'écrou.", {"is_anomaly": False}, "metal_nut", "conflit"),
        ("Écrou plié, déformation sur le côté gauche.", {"is_anomaly": True}, "metal_nut", "coherent"),
        ("Aucun défaut visible sur cette pièce.", {"is_anomaly": True}, "metal_nut", "conflit"),
    ],
)
def test_croiser(voix, detections, piece, attendu):
    assert fusion.croiser(voix, detections, piece, TAILLE)["statut"] == attendu


def test_commande_vocale_expose_les_limites_du_detecteur_actuel():
    result = fusion.extraire_commande("Cherche corrosion pres de la soudure a gauche")
    assert result["intention"] == "search_visual_concept"
    assert result["executee"] is False
    assert result["concepts_non_supportes"] == ["autre"]
    assert "recherche_regionale_non_executee_par_le_detecteur_actuel" in result["limites"]


def test_commande_comparer_historique_ne_pretend_pas_etre_executee():
    result = fusion.extraire_commande("Compare avec la derniere inspection")
    assert result["intention"] == "compare_last_inspection"
    assert result["executee"] is False
    assert "comparaison_historique_non_implementee" in result["limites"]


def test_extraire_ignore_les_negations():
    declare = fusion.extraire("Pas de rayure mais une craquelure.", "surface_acier")
    assert declare["types"] == ["crazing"]


def test_defaut_visuel_sans_note_est_conserve():
    resultat = fusion.croiser("", yolo("scratches", [10, 10, 50, 50]), "surface_acier", TAILLE)
    assert resultat["statut"] == "information_visuelle_seule"
    assert resultat["sources"]["image"] == "defaut_detecte"
    assert resultat["sources"]["voix"] is None


def test_type_vocal_non_comparable_signale_l_incertitude():
    resultat = fusion.croiser(
        "Fissure près de la soudure.", yolo("scratches", [10, 10, 50, 50]),
        "surface_acier", TAILLE,
    )
    assert resultat["statut"] == "incertain"
    assert resultat["conflit"] is False
    assert "type ne peut pas être comparé" in resultat["message"]


def test_defaut_vocal_seul_est_identifie():
    resultat = fusion.croiser("Rayure sur la pièce.", VIDE, "surface_acier", TAILLE)
    assert resultat["statut"] == "conflit"
    assert resultat["modalite"] == "information_vocale_seule"
    assert resultat["conflit"] is True
    assert resultat["sources"]["image"] == "aucun_defaut_detecte"


# ---------- Intégration avec l'API (transcription simulée) ----------

def faux_transcrire(texte):
    return lambda *a, **k: {"texte": texte, "latence_s": 0.1, "langue": "fr", "modele": "test"}


def post_avec_audio(client, piece_type):
    return client.post(
        "/inspections",
        files={
            "image": ("test.png", image_png(), "image/png"),
            "audio": ("note.m4a", b"faux-audio", "audio/mp4"),
        },
        data={"piece_type": piece_type},
    )


def test_api_voix_coherente(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **k: yolo_brut("scratches", [10, 10, 50, 50]))
    monkeypatch.setattr(main.voice, "transcrire", faux_transcrire("Rayure profonde, côté gauche."))

    response = post_avec_audio(client, "surface_acier")

    assert response.status_code == 200
    body = response.json()
    assert body["transcript"] == "Rayure profonde, côté gauche."
    assert body["conflict"] is False
    assert body["fusion"]["statut"] == "coherent"


def test_api_transcription_incertaine_transmise_a_la_fusion(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **k: yolo_brut("scratches", [10, 10, 50, 50]))
    monkeypatch.setattr(main.voice, "transcrire", lambda *a, **k: {
        "texte": "Rayure détectée.", "statut": "incertain", "modele": "small",
        "langue": "fr", "probabilite_langue": 0.42, "latence_s": 0.1,
        "duree_audio_s": 1.0, "segments": [{"texte": "Rayure détectée."}],
        "confiance": {"probabilite_langue": 0.42},
        "incertitudes": ["langue_peu_probable"],
    })

    response = post_avec_audio(client, "surface_acier")

    assert response.status_code == 200
    body = response.json()
    assert body["transcript"] == "Rayure détectée."
    assert body["voice"]["statut"] == "incertain"
    assert body["voice"]["segments"] == [{"texte": "Rayure détectée."}]
    assert body["fusion"]["statut"] == "coherent"
    assert body["fusion"]["incertitudes_voix"] == ["langue_peu_probable"]
    fetched = client.get(f"/inspections/{body['id']}").json()
    assert fetched["detections"]["voice"]["segments"] == [{"texte": "Rayure détectée."}]


def test_api_conflit_enregistre(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **k: yolo_brut("scratches", [10, 10, 50, 50]))
    monkeypatch.setattr(main.voice, "transcrire", faux_transcrire("Craquelure visible sur l'acier."))

    created = post_avec_audio(client, "surface_acier")

    assert created.status_code == 200
    assert created.json()["conflict"] is True
    codes = [r["code"] for r in created.json()["fusion"]["raisons"]]
    assert "TYPE_DIFFERENT" in codes

    fetched = client.get(f"/inspections/{created.json()['id']}")
    assert fetched.json()["conflict"] is True
    assert fetched.json()["transcript"] == "Craquelure visible sur l'acier."


def test_api_voix_rattrape_defaut_manque_par_patchcore(client, monkeypatch):
    monkeypatch.setattr(
        main.patchcore,
        "detect_anomalies",
        lambda *a, **k: {"image_score": 3.9, "threshold": 4.3461, "is_anomaly": False,
                         "prediction": "normal", "anomaly_map_path": "x.png"},
    )
    monkeypatch.setattr(main.voice, "transcrire", faux_transcrire("Rayure fine sur le filetage de l'écrou."))

    response = post_avec_audio(client, "metal_nut")

    assert response.status_code == 200
    body = response.json()
    assert body["conflict"] is True
    assert body["fusion"]["raisons"][0]["code"] == "VOIX_SANS_DETECTION"


def test_api_voix_indisponible_ne_bloque_pas_l_inspection(client, monkeypatch):
    def indisponible(*a, **k):
        raise main.voice.VoixIndisponible("faster-whisper absent")

    monkeypatch.setattr(main.vision, "detecter", lambda **k: VIDE_BRUT)
    monkeypatch.setattr(main.voice, "transcrire", indisponible)

    response = post_avec_audio(client, "surface_acier")

    assert response.status_code == 200
    body = response.json()
    assert body["voice"]["statut"] == "indisponible"
    assert body["transcript"] is None
    assert body["conflict"] is False


def test_api_audio_invalide(client, monkeypatch):
    def illisible(*a, **k):
        raise main.voice.AudioInvalide("fichier illisible")

    monkeypatch.setattr(main.vision, "detecter", lambda **k: VIDE_BRUT)
    monkeypatch.setattr(main.voice, "transcrire", illisible)

    response = post_avec_audio(client, "surface_acier")

    assert response.status_code == 400
    assert "Audio invalide" in response.json()["detail"]


def test_api_sans_audio_pas_de_fusion(client, monkeypatch):
    monkeypatch.setattr(main.vision, "detecter", lambda **k: VIDE_BRUT)

    response = client.post(
        "/inspections",
        files={"image": ("test.png", image_png(), "image/png")},
        data={"piece_type": "surface_acier"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["fusion"] is None
    assert body["conflict"] is False
