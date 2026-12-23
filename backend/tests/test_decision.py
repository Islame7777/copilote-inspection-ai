from app import decision


def yolo_defaut(score=0.91):
    return {"detector": "YOLO11", "confidence_threshold": 0.25,
            "results": {"n_defauts": 1,
                        "defauts": [{"classe": "scratches", "confiance": score,
                                     "boite": [10, 20, 40, 50]}]}}


def declaration(types=None, absence=False):
    return {"absence": absence, "types": types or [], "positions": []}


def test_decision_inspection_coherente_garde_scores_bruts_non_calibres():
    result = decision.analyser(
        yolo_defaut(), "Rayure observée.",
        {"statut": "coherent", "conflit": False,
         "declare": declaration(["scratches"]), "raisons": []},
        {"statut": "ok", "confiance": {"probabilite_langue": 0.98}},
        {"statut": "aucune_source", "sources": []}, "Pompe P-12",
    )
    assert result["anomalie_observee"] is True
    assert result["types_anomalie"] == ["scratches"]
    assert result["modalites"] == ["vision_yolo", "voix", "fusion"]
    assert result["gravite"] is None
    assert result["scores_disponibles"][0]["calibre"] is False
    assert result["verification_humaine_requise"] is True


def test_decision_contradictoire_signale_divergence():
    result = decision.analyser(
        yolo_defaut(), "Aucun défaut.",
        {"statut": "conflit", "conflit": True, "declare": declaration(absence=True),
         "raisons": [{"code": "ABSENCE_VS_DETECTION"}]},
    )
    assert result["statut"] == "contradictoire"
    assert result["contradictions"][0]["code"] == "ABSENCE_VS_DETECTION"


def test_decision_anomalie_visuelle_seule():
    result = decision.analyser(yolo_defaut(), rag={"statut": "aucune_source", "sources": []})
    assert result["anomalie_observee"] is True
    assert result["modalites"] == ["vision_yolo"]
    assert "observation vocale exploitable" in result["informations_manquantes"]
    assert result["recommandation"]["origine"] == "analyse_automatique_non_documentee"


def test_decision_anomalie_vocale_seule():
    result = decision.analyser(
        {"results": {"defauts": []}}, "Fissure signalée.",
        {"statut": "conflit", "conflit": True,
         "declare": declaration(["autre"]), "raisons": [{"code": "VOIX_SANS_DETECTION"}]},
    )
    assert result["anomalie_visuelle"] is False
    assert result["anomalie_vocale_declaree"] is True
    assert result["anomalie_observee"] is True
    assert result["statut"] == "contradictoire"


def test_decision_score_visuel_proche_seuil_est_incertain():
    result = decision.analyser({"is_anomaly": True, "image_score": 4.2, "threshold": 4.346})
    assert result["statut"] == "incertain"
    assert "score_patchcore_proche_seuil" in result["incertitudes"]


def test_decision_transcription_incertaine_ne_devient_pas_certitude():
    result = decision.analyser(
        yolo_defaut(), "Rayure.",
        {"statut": "coherent", "conflit": False,
         "declare": declaration(["scratches"]), "raisons": []},
        {"statut": "incertain", "incertitudes": ["langue_peu_probable"]},
    )
    assert result["statut"] == "incertain"
    assert result["incertitudes"] == ["langue_peu_probable"]


def test_decision_sans_information_exploitable():
    result = decision.analyser({})
    assert result["statut"] == "incertain"
    assert result["anomalie_observee"] is None
    assert "résultat visuel exploitable" in result["informations_manquantes"]
    assert result["verification_humaine_requise"] is True


def test_resultat_visuel_mal_forme_demeure_incertain():
    result = decision.analyser({"results": {"defauts": ["bad-item"]}})
    assert result["anomalie_observee"] is None
    assert result["statut"] == "incertain"
    assert "resultats_yolo_mal_formes" in result["incertitudes"]


def test_decision_absence_documentaire_et_erreur_rag_sont_distinctes():
    no_sources = decision.analyser(yolo_defaut(), rag={"statut": "aucune_source", "sources": []})
    failed = decision.analyser(yolo_defaut(), rag={"statut": "erreur", "sources": [], "message": "index indisponible"})
    assert no_sources["recherche_documentaire"]["statut"] == "aucune_source"
    assert "pas une procédure industrielle" in no_sources["recommandation"]["justification"]
    assert failed["recherche_documentaire"]["statut"] == "erreur"
    assert failed["recherche_documentaire"]["message"] == "index indisponible"


def test_construction_requete_combine_vision_et_voix():
    query = decision.construire_requete(
        yolo_defaut(), "Craquelure côté gauche.",
        {"declare": declaration(["crazing"] , False) | {"positions": ["gauche"]}},
    )
    assert "scratches" in query
    assert "crazing" in query
    assert "gauche" in query
    assert "Craquelure côté gauche." in query


def test_description_operateur_alimente_rag_et_synthese_multimodale():
    description = "Rayure pr?s de la soudure, c?t? gauche."
    query = decision.construire_requete(yolo_defaut(), None, None, description)
    result = decision.analyser(
        yolo_defaut(), rag={"statut": "aucune_source", "sources": []},
        observation_textuelle=description,
    )

    assert description in query
    assert "description_operateur" in result["modalites"]
    assert "observation vocale exploitable" not in result["informations_manquantes"]
