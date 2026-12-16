from app.voice_commands import extraire_commande, filtrer_detections, repondre_question_image


def test_commande_rayures_zone_gauche_est_supportee_sans_confiance_calibree():
    result = extraire_commande("Cherche les rayures sur la partie gauche")
    assert result.action == "detecter"
    assert result.classe == "scratches"
    assert result.zone == "gauche"
    assert result.supportee is True
    assert result.confirmation_requise is True
    assert result.confiance is None


def test_commande_corrosion_est_refusee_parce_que_classe_absente_de_yolo():
    result = extraire_commande("Cherche la corrosion près de la soudure")
    assert result.action == "detecter"
    assert result.classe == "corrosion"
    assert result.zone == "pres_de_soudure"
    assert result.supportee is False
    assert "pas exposee" in result.raison


def test_classe_absente_ne_devient_pas_une_commande_de_detection():
    result = extraire_commande("Vérifie les fissures")
    assert result.supportee is False
    assert result.classe == "fissure"


def test_zone_soudure_demande_une_localisation_indisponible():
    result = extraire_commande("Cherche les rayures près de la soudure")
    detections = [{"classe": "scratches", "boite": [2, 2, 10, 10]}]
    assert filtrer_detections(detections, result.classe, result.zone, 100, 100) == []


def test_filtrage_spatial_utilise_le_centre_de_boite_en_pixels_source():
    detections = [
        {"classe": "scratches", "boite": [0, 10, 20, 30]},
        {"classe": "scratches", "boite": [80, 10, 100, 30]},
        {"classe": "crazing", "boite": [0, 10, 20, 30]},
    ]
    result = filtrer_detections(detections, "scratches", "gauche", 100, 100)
    assert result == [detections[0]]


def test_resume_ne_declenche_pas_une_inference():
    result = extraire_commande("Résume les anomalies détectées")
    assert result.action == "resumer"
    assert result.confirmation_requise is False


def test_question_image_fissure_mappee_avec_approximation_sur_crazing():
    result = extraire_commande("Est-ce que cette image a des fissures ?")
    assert result.action == "question_image"
    assert result.classe == "crazing"
    response = repondre_question_image("Est-ce que cette image a des fissures ?", [
        {"classe": "crazing", "confiance": 0.81, "boite": [1, 2, 30, 40]},
        {"classe": "scratches", "confiance": 0.64, "boite": [40, 2, 60, 20]},
    ])
    assert response["statut"] == "detections_trouvees"
    assert response["correspondance_approximative"] is True
    assert len(response["detections"]) == 1
    assert response["detections"][0]["confiance"] == 0.81


def test_question_image_sans_detection_demande_une_verification_visuelle():
    response = repondre_question_image("Y a-t-il des rayures sur la photo ?", [])
    assert response["statut"] == "aucune_detection"
    assert "vérifier visuellement" in response["reponse"]


def test_question_corrosion_explicite_absence_de_classe_directe():
    response = repondre_question_image("Est-ce que cette image montre de la corrosion ?", [])
    assert response["statut"] == "aucune_detection"
    assert response["classe_modele"] is None
    assert "aucune classe" in response["reponse"].lower()


def test_question_felure_reconnue_avec_approximation_crazing():
    result = extraire_commande("Est-ce que cette image montre une fêlure ?")
    assert result.action == "question_image"
    assert result.classe == "crazing"
    assert repondre_question_image("Est-ce que cette image montre une fêlure ?", [])["correspondance_approximative"] is True


def test_synonymes_industriels_francais_mappes_aux_classes_disponibles():
    cases = [
        ("Cherche une éraflure", "scratches"),
        ("Cherche la porosité", "pitted_surface"),
        ("Inspecte les décolorations", "patches"),
        ("Est-ce que cette image montre un fendillement ?", "crazing"),
    ]
    for phrase, expected in cases:
        result = extraire_commande(phrase)
        assert result.classe == expected
        assert result.supportee is True


def test_question_corrosion_ne_devient_pas_une_classe_pitted_surface():
    result = repondre_question_image("Cette image a-t-elle une piqûre de corrosion ?", [])
    assert result["statut"] == "aucune_detection"
    assert result["classe_modele"] is None
