"""Synthèse explicable des modalités; aucun score n'est une gravité calibrée."""


def construire_requete(detections: dict, transcription: str | None,
                       fusion: dict | None,
                       observation_textuelle: str | None = None) -> str:
    termes = []
    resultats = detections.get("results") or {}
    for item in resultats.get("defauts", []):
        classe = item.get("classe")
        if classe:
            termes.append(str(classe))
    if detections.get("is_anomaly"):
        termes.append("anomalie PatchCore")
    declaration = (fusion or {}).get("declare") or {}
    termes.extend(str(value) for value in declaration.get("types", []))
    termes.extend(str(value) for value in declaration.get("positions", []))
    if transcription and transcription.strip():
        termes.append(transcription.strip())
    if observation_textuelle and observation_textuelle.strip():
        termes.append(observation_textuelle.strip())
    return " ".join(dict.fromkeys(termes))


def analyser(detections: dict | None, transcription: str | None = None,
             fusion: dict | None = None, voice: dict | None = None,
             rag: dict | None = None, equipment_name: str | None = None,
             observation_textuelle: str | None = None) -> dict:
    detections = detections or {}
    voice = voice or detections.get("voice") or {}
    fusion = fusion or detections.get("fusion")
    rag = rag or {"statut": "aucune_source", "sources": [], "proposition": None}
    visual = detections.get("results") or {}
    yolo_defects = visual.get("defauts")

    if isinstance(yolo_defects, list):
        invalid_items = any(not isinstance(item, dict) for item in yolo_defects)
        valid_items = [item for item in yolo_defects if isinstance(item, dict)]
        visual_anomaly = None if invalid_items and not valid_items else bool(valid_items)
        defect_types = list(dict.fromkeys(
            item.get("classe") for item in valid_items if item.get("classe")
        ))
        locations = [item.get("boite") for item in valid_items if item.get("boite")]
        modalities = ["vision_yolo"]
        raw_scores = [{"type": "score_detection_yolo", "valeur": item.get("confiance"),
                       "classe": item.get("classe"), "calibre": False}
                      for item in valid_items if item.get("confiance") is not None]
        threshold = detections.get("confidence_threshold")
        if threshold is not None and any(
            item.get("confiance") is not None
            and item["confiance"] <= float(threshold) + 0.05
            for item in valid_items
        ):
            visual_uncertainty = ["score_yolo_proche_seuil"]
        else:
            visual_uncertainty = []
        if invalid_items:
            visual_uncertainty.append("resultats_yolo_mal_formes")
    elif "is_anomaly" in detections:
        raw_anomaly = detections.get("is_anomaly")
        visual_anomaly = raw_anomaly if isinstance(raw_anomaly, bool) else None
        defect_types = []
        locations = []
        modalities = ["vision_patchcore"]
        raw_scores = [{"type": "score_anomalie_patchcore",
                       "valeur": detections.get("image_score"),
                       "seuil": detections.get("threshold"), "calibre": False}]
        score, threshold = detections.get("image_score"), detections.get("threshold")
        if score is not None and threshold not in (None, 0) and abs(float(score) - float(threshold)) / abs(float(threshold)) <= 0.05:
            visual_uncertainty = ["score_patchcore_proche_seuil"]
        else:
            visual_uncertainty = []
        if visual_anomaly is None:
            visual_uncertainty.append("resultat_patchcore_invalide")
    else:
        visual_anomaly = None
        defect_types, locations, modalities, raw_scores = [], [], [], []
        visual_uncertainty = []

    text = (transcription or "").strip()
    observation = (observation_textuelle or "").strip()
    if text:
        modalities.append("voix")
    if observation:
        modalities.append("description_operateur")
    if fusion and fusion.get("statut"):
        modalities.append("fusion")
    if rag.get("sources"):
        modalities.append("documentation")

    if text and isinstance(voice.get("confiance"), dict):
        raw_scores.append({"type": "confiance_transcription",
                           "valeurs": voice["confiance"], "calibre": False})
    declaration = (fusion or {}).get("declare") or {}
    vocal_types = declaration.get("types") or []
    vocal_anomaly = bool(vocal_types) and not declaration.get("absence", False)
    anomaly = True if visual_anomaly is True or vocal_anomaly else visual_anomaly
    all_types = list(dict.fromkeys(defect_types + vocal_types))
    contradictions = (fusion or {}).get("raisons", [])
    uncertain = list(visual_uncertainty)
    uncertain.extend(voice.get("incertitudes") or [])
    uncertain.extend((fusion or {}).get("incertitudes_voix") or [])
    if fusion and fusion.get("statut") == "incertain":
        uncertain.append("fusion_incertaine")

    missing = []
    if visual_anomaly is None:
        missing.append("résultat visuel exploitable")
    if not text and not observation:
        missing.append("observation vocale exploitable")
    if not equipment_name:
        missing.append("identifiant ou nom de l'équipement")
    if not rag.get("sources"):
        missing.append("procédure documentaire pertinente")
    if anomaly and not locations:
        missing.append("localisation visuelle précise")

    if contradictions:
        status = "contradictoire"
        recommendation = (
            "Vérifier manuellement les observations visuelles et vocales, puis documenter "
            "la divergence avant toute action."
        )
    elif uncertain or anomaly is None or (not text and anomaly is None):
        status = "incertain"
        recommendation = (
            "Compléter l'inspection avec des observations fiables; les éléments disponibles "
            "ne permettent pas une conclusion automatique."
        )
    elif anomaly:
        status = "anomalie_a_verifier"
        recommendation = (
            "Faire vérifier l'anomalie observée par un technicien et consulter les sources "
            "documentaires disponibles avant de décider d'une intervention."
        )
    else:
        status = "aucune_anomalie_detectee"
        recommendation = (
            "Aucune anomalie n'a été détectée par les modalités disponibles; poursuivre "
            "selon les pratiques de l'établissement et faire valider l'inspection."
        )

    sources = rag.get("sources") or []
    if sources:
        justification = (
            f"La synthèse combine {', '.join(modalities)}. "
            f"{len(sources)} passage(s) documentaire(s) sont cités; leur applicabilité "
            "doit être vérifiée par le technicien."
        )
    else:
        justification = (
            f"La synthèse combine {', '.join(modalities) or 'aucune modalité exploitable'}. "
            "Aucune source documentaire pertinente n'a été retrouvée; la recommandation "
            "est une suggestion d'analyse, pas une procédure industrielle."
        )

    confidence_limits = (
        "Les scores YOLO et PatchCore sont des sorties de détection non calibrées pour la "
        "gravité. La confiance Whisper concerne la transcription, pas la réalité ni la "
        "sévérité de l'anomalie."
    )
    return {
        "statut": status,
        "anomalie_observee": anomaly,
        "anomalie_visuelle": visual_anomaly,
        "anomalie_vocale_declaree": vocal_anomaly if declaration else None,
        "types_anomalie": all_types,
        "localisations": locations,
        "modalites": modalities,
        "scores_disponibles": raw_scores,
        "gravite": None,
        "limites_confiance": confidence_limits,
        "incertitudes": list(dict.fromkeys(uncertain)),
        "contradictions": contradictions,
        "informations_manquantes": missing,
        "recherche_documentaire": {
            "statut": rag.get("statut", "erreur"), "sources": sources,
            "proposition": rag.get("proposition"),
            "message": rag.get("message"),
        },
        "recommandation": {
            "texte": recommendation,
            "origine": "analyse_automatique_non_documentee" if not sources else "analyse_et_sources",
            "justification": justification,
            "references": [
                {key: source.get(key) for key in ("document_id", "document", "page", "section", "chunk_id")}
                for source in sources
            ],
        },
        "verification_humaine_requise": True,
        "validation": {"statut": "pending", "valide_par": None},
    }
