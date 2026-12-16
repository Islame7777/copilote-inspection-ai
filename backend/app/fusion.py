"""Arbitre image/voix.

Extrait de la transcription ce que le technicien déclare (type de défaut,
position, absence de défaut) puis le compare à la détection (YOLO ou
PatchCore). En cas de désaccord, le système SIGNALE le conflit : il ne
tranche jamais seul, c'est le technicien qui valide.

Approche volontairement simple et explicable (lexique + règles). Elle sert
de référence avant toute comparaison avec un LLM local.
"""
import re
import unicodedata

# ---- Vocabulaire : mot dicté -> classe -------------------------------------

TYPES_SURFACE = {
    "crazing": ["craquelure", "craquelures"],
    "inclusion": ["inclusion", "inclusions"],
    "patches": ["tache", "taches", "plaque", "plaques"],
    "pitted_surface": ["piqure", "piqures", "surface piquee"],
    "rolled-in_scale": ["ecaille", "ecailles", "ecaille de laminage"],
    "scratches": ["rayure", "rayures", "eraflure", "eraflures", "strie", "stries"],
}

TYPES_METAL_NUT = {
    "bent": ["plie", "plies", "pliee", "pliees", "tordu", "tordue", "deforme", "deformee", "deformation"],
    "flip": ["retourne", "retournee", "a l'envers", "mauvais sens"],
    "color": ["decoloration", "decolore", "decoloree", "couleur", "teinte"],
    "scratch": ["rayure", "rayures", "eraflure", "eraflures"],
}

# Mots de défaut qui ne correspondent à aucune classe du détecteur :
# le technicien déclare un défaut, mais son type n'est pas comparable.
AUTRES = ["fissure", "fissures", "defaut", "defauts", "anomalie", "anomalies",
          "casse", "fuite", "corrosion", "usure", "rouille"]

POSITIONS = {
    "gauche": ["gauche"],
    "droite": ["droit", "droite"],
    "haut": ["haut", "superieur", "superieure"],
    "bas": ["bas", "inferieur", "inferieure"],
    "centre": ["centre", "milieu", "central", "centrale"],
}

ABSENCE = [
    r"\b(?:aucun|aucune|pas de|sans)\s+(?:defaut|anomalie|probleme)s?\b",
    r"\brien a signaler\b",
    r"\bpiece conforme\b",
]

NEGATION = r"\b(?:pas d[e']\s*|aucun[e]?\s+|sans\s+)\w+"


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, apostrophes simples."""
    texte = (texte or "").lower().replace("’", "'")
    texte = unicodedata.normalize("NFD", texte)
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texte).strip()


def _contient(texte: str, mot: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(mot) + r"(?!\w)", texte) is not None


def extraire(transcription, piece_type: str = "surface_acier") -> dict:
    """Ce que dit le technicien : absence, types, positions."""
    texte = normaliser(transcription)
    vocabulaire = TYPES_METAL_NUT if piece_type == "metal_nut" else TYPES_SURFACE

    absence = any(re.search(p, texte) for p in ABSENCE)
    # on retire les négations ("pas de rayure") avant de chercher les types
    sans_negation = re.sub(NEGATION, " ", texte)

    types = [c for c, mots in vocabulaire.items()
             if any(_contient(sans_negation, m) for m in mots)]
    if not types and any(_contient(sans_negation, m) for m in AUTRES):
        types = ["autre"]
    positions = [p for p, mots in POSITIONS.items()
                 if any(_contient(sans_negation, m) for m in mots)]

    return {"absence": absence, "types": types, "positions": positions}


def extraire_commande(transcription: str | None, piece_type: str = "surface_acier") -> dict:
    """Extract a conservative voice intent; report unsupported visual requests explicitly."""
    texte = normaliser(transcription or "")
    declaration = extraire(texte, piece_type)
    compare = any(term in texte for term in ("compare avec", "comparer avec", "derniere inspection"))
    show = any(term in texte for term in ("montre", "affiche", "visualise")) and any(
        term in texte for term in ("anomalie", "defaut", "surface"))
    search = any(term in texte for term in ("cherche", "recherche", "verifie", "inspecte"))
    if compare:
        intent = "compare_last_inspection"
    elif show:
        intent = "show_anomalies"
    elif search:
        intent = "search_visual_concept"
    else:
        intent = "observation_only"

    supported_classes = set(TYPES_METAL_NUT if piece_type == "metal_nut" else TYPES_SURFACE)
    concepts = [value for value in declaration["types"] if value != "autre"]
    unsupported = [value for value in declaration["types"] if value == "autre"]
    part = "soudure" if "soudure" in texte else None
    can_execute = intent in {"observation_only", "show_anomalies"} and not unsupported and (
        not concepts or set(concepts).issubset(supported_classes)
    ) and part is None and not declaration["positions"]
    limitations = []
    if unsupported:
        limitations.append("concept_hors_classes_du_modele_actuel")
    if declaration["positions"] or part:
        limitations.append("recherche_regionale_non_executee_par_le_detecteur_actuel")
    if compare:
        limitations.append("comparaison_historique_non_implementee")
    return {
        "intention": intent,
        "concepts": concepts,
        "concepts_non_supportes": unsupported,
        "positions": declaration["positions"],
        "partie": part,
        "executee": can_execute,
        "limites": limitations,
        "note": "Extraction lexicale explicable; aucune détection visuelle supplémentaire n'est affirmée.",
    }


# ---- Position d'une boîte dans l'image ------------------------------------

def positions_boite(boite, taille_image):
    """Étiquettes de position d'une boîte [x1, y1, x2, y2] (pixels)."""
    largeur, hauteur = taille_image
    cx = (boite[0] + boite[2]) / 2 / largeur
    cy = (boite[1] + boite[3]) / 2 / hauteur
    h = "gauche" if cx < 0.4 else "droite" if cx > 0.6 else "centre"
    v = "haut" if cy < 0.4 else "bas" if cy > 0.6 else "centre"
    return h, v


def _position_compatible(declarees, h, v) -> bool:
    decl_h = {p for p in declarees if p in ("gauche", "droite")}
    decl_v = {p for p in declarees if p in ("haut", "bas")}
    if decl_h and h not in decl_h:
        return False
    if decl_v and v not in decl_v:
        return False
    if "centre" in declarees and "centre" not in (h, v):
        return False
    return True


# ---- Croisement -----------------------------------------------------------

def _raison(code, message):
    return {"code": code, "message": message}


def croiser(transcription, detections: dict, piece_type: str, taille_image=None) -> dict:
    """Compare la voix à la détection. Ne tranche jamais : signale."""
    if piece_type == "metal_nut":
        anomalie = bool(detections.get("is_anomaly"))
    else:
        defauts = (detections.get("results") or {}).get("defauts", [])
        anomalie = len(defauts) > 0

    source_image = "defaut_detecte" if anomalie else "aucun_defaut_detecte"
    if not transcription or not transcription.strip():
        statut = "information_visuelle_seule" if anomalie else "pas_de_voix"
        return {"statut": statut, "conflit": False, "raisons": [],
                "declare": None, "sources": {"image": source_image, "voix": None},
                "message": ("Défaut visuel détecté; aucune note vocale exploitable."
                            if anomalie else "Aucune note vocale exploitable.")}

    declare = extraire(transcription, piece_type)
    if not declare["absence"] and not declare["types"]:
        statut = "information_visuelle_seule" if anomalie else "voix_non_exploitable"
        return {"statut": statut, "conflit": False, "raisons": [],
                "declare": declare,
                "sources": {"image": source_image, "voix": "non_exploitable"},
                "message": "La note vocale ne contient aucun terme de défaut reconnu."
                + (" Le défaut visuel reste disponible." if anomalie else "")}

    raisons = []
    types_affiches = ", ".join(
        "défaut non précisé" if t == "autre" else t for t in declare["types"])
    type_comparable = bool(declare["types"]) and "autre" not in declare["types"]

    if piece_type == "metal_nut":
        classes_detectees = []
        boites = []
    else:
        defauts = (detections.get("results") or {}).get("defauts", [])
        classes_detectees = sorted({d["classe"] for d in defauts})
        boites = defauts

    if declare["absence"] and anomalie:
        raisons.append(_raison(
            "ABSENCE_VS_DETECTION",
            "La voix indique qu'il n'y a aucun défaut, mais la détection en signale."))

    if declare["types"] and not declare["absence"] and not anomalie:
        raisons.append(_raison(
            "VOIX_SANS_DETECTION",
            f"La voix annonce un défaut ({types_affiches}) que la "
            "détection n'a pas vu : défaut peut-être manqué."))

    if piece_type != "metal_nut" and anomalie and not declare["absence"]:
        if type_comparable and not set(declare["types"]) & set(classes_detectees):
            raisons.append(_raison(
                "TYPE_DIFFERENT",
                f"La voix annonce {types_affiches}, la détection voit "
                f"{', '.join(classes_detectees)}."))
        elif declare["positions"] and taille_image:
            a_comparer = [d for d in boites
                          if not type_comparable or d["classe"] in declare["types"]]
            if a_comparer and not any(
                    _position_compatible(declare["positions"], *positions_boite(d["boite"], taille_image))
                    for d in a_comparer):
                raisons.append(_raison(
                    "POSITION_DIFFERENTE",
                    f"La voix situe le défaut ({', '.join(declare['positions'])}) "
                    "ailleurs que la détection."))

    conflit = len(raisons) > 0
    if conflit:
        message = " ".join(r["message"] for r in raisons) + " Au technicien de trancher."
    else:
        message = "La voix et la détection sont cohérentes."
        if piece_type == "metal_nut" and type_comparable:
            message += f" Type déclaré par la voix : {types_affiches}."

    statut = "conflit" if conflit else "coherent"
    modalite = statut
    if not anomalie and declare["types"]:
        # Keep the established conflict status: the visual source missed a
        # defect claimed by the technician. The modality describes the source.
        modalite = "information_vocale_seule"
    elif anomalie and "autre" in declare["types"] and not conflit:
        statut = "incertain"
        modalite = statut
        message = ("Un défaut visuel est détecté, mais son type ne peut pas être "
                   "comparé à la déclaration vocale. Au technicien de vérifier.")

    return {"statut": statut, "modalite": modalite, "conflit": conflit,
            "raisons": raisons, "declare": declare,
            "sources": {"image": source_image, "voix": declare},
            "message": message}
