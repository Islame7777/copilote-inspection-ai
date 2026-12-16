"""Extraction deterministe des commandes vocales supportees par les modeles installes."""
from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict


class VoiceCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["detecter", "question_image", "afficher_heatmap", "resumer", "arreter", "inconnue"]
    classe: str | None = None
    zone: Literal["gauche", "droite", "superieure", "inferieure", "pres_de_soudure"] | None = None
    supportee: bool
    confirmation_requise: bool
    raison: str
    methode: Literal["regles"] = "regles"
    confiance: None = None  # Aucun score de confiance n'est calibre pour ces regles.


def _normaliser(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


# Aliases seulement lorsque la classe YOLO est bien presente dans vision.CLASS_NAMES.
CLASSES_YOLO = {
    "crazing": ("craquelure", "craquelures", "fissuration en reseau", "crazing"),
    "inclusion": ("inclusion", "inclusions"),
    "patches": ("patches", "taches de surface", "tache", "taches", "decoloration", "decolorations", "marque", "marques", "spot"),
    "pitted_surface": ("surface piquee", "piqures", "pitted surface", "trou", "trous", "porosite", "cavite"),
    "rolled-in_scale": ("calamine", "rolled in scale", "oxyde de laminage"),
    "scratches": ("rayure", "rayures", "griffure", "griffures", "eraflure", "eraflures", "strie", "stries", "scratches"),
}
CLASSE_NON_SUPPORT: dict[str, tuple[str, ...]] = {
    "corrosion": ("corrosion", "rouille", "oxydation", "oxyde", "piqure de corrosion"),
    "fissure": ("fissure", "fissures", "felure", "felures", "fendillement", "crevasse", "crack", "cracks"),
}
CONCEPTS_APPROXIMATIFS = {
    "fissure": {"classe": "crazing", "termes": CLASSE_NON_SUPPORT["fissure"], "approximation": True},
    "craquelure": {"classe": "crazing", "termes": ("craquelure", "craquelures", "fissuration en reseau"), "approximation": False},
    "rayure": {"classe": "scratches", "termes": ("rayure", "rayures", "griffure", "griffures", "eraflure", "strie"), "approximation": False},
    "corrosion": {"classe": None, "termes": CLASSE_NON_SUPPORT["corrosion"], "approximation": False},
    "trou": {"classe": "pitted_surface", "termes": ("trou", "trous", "piqure", "piqures", "porosite", "cavite"), "approximation": True},
    "tache": {"classe": "patches", "termes": ("tache", "taches", "marque", "decoloration", "spot"), "approximation": True},
}
EXEMPLES_COMMANDES = [
    {"phrase": "Cherche les rayures sur la partie gauche.", "attendu": "YOLO11: scratches; filtre boites dont le centre est a gauche; confirmation requise."},
    {"phrase": "Verifie les craquelures en haut.", "attendu": "YOLO11: crazing; filtre la moitie superieure; confirmation requise."},
    {"phrase": "Cherche la corrosion pres de la soudure.", "attendu": "Refus: corrosion absente des classes YOLO et soudure non localisee."},
    {"phrase": "Affiche la carte de chaleur des anomalies.", "attendu": "Afficher une heatmap deja calculee pour une inspection PatchCore; ne pas en simuler."},
    {"phrase": "Resume les anomalies detectees.", "attendu": "Resume des resultats persistes; aucune nouvelle inference."},
    {"phrase": "Vérifie les fissures.", "attendu": "Refus: la classe fissure n'existe pas dans le modele YOLO11 actuel."},
]


def extraire_commande(transcription: str) -> VoiceCommand:
    text = _normaliser(transcription)
    if not text:
        return VoiceCommand(action="inconnue", supportee=False,
                             confirmation_requise=False, raison="transcription_vide")
    concept = prochain_concept_image(text)
    demande_question = any(marker in text for marker in (
        "est ce que", "y a t il", "y a-t-il", "est ce qu il y a", "est ce qu il existe",
        "cette image", "sur cette image", "dans l image", "sur la photo", "voit on", "as tu vu",
    ))
    if concept and demande_question:
        mapping = CONCEPTS_APPROXIMATIFS[concept]
        classe = mapping["classe"]
        raison = (f"correspondance approximative {concept} vers {classe}"
                  if mapping["approximation"] else
                  f"question sur l'image pour {concept}, classe {classe}")
        return VoiceCommand(action="question_image", classe=classe,
                             supportee=True, confirmation_requise=False,
                             raison=raison)
    if any(term in text for term in ("carte de chaleur", "heatmap", "carte thermique")):
        return VoiceCommand(action="afficher_heatmap", supportee=True,
                             confirmation_requise=True,
                             raison="la heatmap est disponible uniquement pour les inspections PatchCore")
    if any(term in text for term in ("resume", "resume moi", "quels defauts", "quelles anomalies")):
        return VoiceCommand(action="resumer", supportee=True,
                             confirmation_requise=False, raison="resume des resultats deja enregistres")
    if any(term in text for term in ("arrete l analyse", "arreter l analyse", "stop analyse", "stopper l analyse")):
        return VoiceCommand(action="arreter", supportee=True,
                             confirmation_requise=False, raison="arret du traitement live demande par l operateur")
    if any(term in text for term in ("recommence l analyse", "relance l analyse", "refais l analyse")):
        return VoiceCommand(action="detecter", confirmation_requise=True,
                             supportee=True, raison="relancer toutes les classes YOLO11 sur l image persistante")

    if any(text.startswith(prefix) for prefix in ("je remarque ", "je vois ", "il y a ", "on voit ")):
        return VoiceCommand(action="inconnue", supportee=False,
                             confirmation_requise=False,
                             raison="observation declarative: elle est fusionnee comme voix, sans etre executee comme commande")

    detection_requested = any(term in text for term in
                              ("cherche", "chercher", "detecte", "detecter", "verifie",
                               "verifier", "inspecte", "inspecter", "analyse", "analyser",
                               "recherche", "rechercher"))
    zone = None
    if re.search(r"\b(gauche|gauchee|a gauche)\b", text):
        zone = "gauche"
    elif re.search(r"\b(droite|a droite)\b", text):
        zone = "droite"
    elif re.search(r"\b(superieure?|en haut|partie haute)\b", text):
        zone = "superieure"
    elif re.search(r"\b(inferieure?|en bas|partie basse)\b", text):
        zone = "inferieure"
    elif "soudure" in text:
        zone = "pres_de_soudure"

    for class_name, aliases in CLASSES_YOLO.items():
        if any(alias in text for alias in aliases):
            return VoiceCommand(action="detecter", classe=class_name, zone=zone,
                                supportee=True, confirmation_requise=True,
                                raison="classe presente dans le modele YOLO11; commande a confirmer")
    for class_name, aliases in CLASSE_NON_SUPPORT.items():
        if any(alias in text for alias in aliases):
            return VoiceCommand(action="detecter", classe=class_name, zone=zone,
                                supportee=False, confirmation_requise=False,
                                raison=f"la classe {class_name} n'est pas exposee par le modele YOLO11 actuel")
    if detection_requested:
        if zone and zone != "pres_de_soudure":
            return VoiceCommand(action="detecter", zone=zone, supportee=True,
                                confirmation_requise=True,
                                raison="toutes les classes YOLO11 seront recherchees dans la moitie de l image indiquee")
        return VoiceCommand(action="detecter", zone=zone, supportee=False,
                            confirmation_requise=False,
                            raison="aucune classe compatible identifiee dans le modele YOLO11")
    return VoiceCommand(action="inconnue", supportee=False,
                        confirmation_requise=False, raison="intention ambigue ou non reconnue")


def prochain_concept_image(text: str) -> str | None:
    normalized = _normaliser(text)
    for concept, mapping in CONCEPTS_APPROXIMATIFS.items():
        if any(alias in normalized for alias in mapping["termes"]):
            return concept
    return None


def repondre_question_image(transcription: str, defauts: list[dict]) -> dict:
    """Répond avec les détections persistées, sans inférence ni score inventé."""
    text = _normaliser(transcription)
    concept = prochain_concept_image(text)
    if not concept:
        return {"statut": "concept_inconnu", "reponse": "Je n'ai pas identifié le défaut demandé; précisez le concept ou vérifiez l'image visuellement.", "detections": []}
    mapping = CONCEPTS_APPROXIMATIFS[concept]
    classe = mapping["classe"]
    found = [item for item in defauts if classe and item.get("classe") == classe]
    if found:
        score = lambda item: item.get("confiance")
        result = {"statut": "detections_trouvees", "classe_modele": classe,
                  "concept_demande": concept, "correspondance_approximative": mapping["approximation"],
                  "detections": found,
                  "reponse": f"{len(found)} détection(s) de classe {classe}; les scores affichés sont bruts. Vérifiez les zones surlignées."}
    else:
        result = {"statut": "aucune_detection", "classe_modele": classe,
                  "concept_demande": concept, "correspondance_approximative": mapping["approximation"],
                  "detections": [],
                  "reponse": (f"Aucune détection pour {concept} dans la classe disponible ({classe}); à vérifier visuellement."
                              if classe else f"Aucune classe du modèle ne correspond directement à {concept}; à vérifier visuellement.")}
    return result


def filtrer_detections(defauts: list[dict], classe: str | None,
                       zone: str | None, largeur: int, hauteur: int) -> list[dict]:
    """Filtre les boites YOLO en coordonnees absolues de l'image source."""
    result = defauts
    if classe:
        result = [item for item in result if item.get("classe") == classe]
    if zone == "pres_de_soudure":
        return []  # L'image n'inclut pas de localisation de soudure exploitable.
    result = [item for item in result if isinstance(item.get("boite"), list)
              and len(item["boite"]) == 4]
    def centre(item):
        b = item["boite"]
        return ((b[0] + b[2]) / 2 / max(largeur, 1),
                (b[1] + b[3]) / 2 / max(hauteur, 1))
    if zone == "gauche":
        return [item for item in result if centre(item)[0] < 0.5]
    if zone == "droite":
        return [item for item in result if centre(item)[0] >= 0.5]
    if zone == "superieure":
        return [item for item in result if centre(item)[1] < 0.5]
    if zone == "inferieure":
        return [item for item in result if centre(item)[1] >= 0.5]
    return result
