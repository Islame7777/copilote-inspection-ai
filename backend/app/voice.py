"""Transcription vocale avec faster-whisper et lexique métier.

Deux modes :
- brut      : Whisper seul (référence de comparaison) ;
- lexique   : Whisper guidé par un vocabulaire métier (initial_prompt)
              puis corrections de mots issues de l'analyse d'erreurs.

Le modèle est chargé à la première utilisation (le backend démarre même
si faster-whisper ou le modèle sont absents).
"""
import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
WHISPER_DIR = os.getenv("WHISPER_DIR", "/data/models/whisper")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
LEXIQUE_PATH = Path(os.getenv("LEXIQUE_PATH", "/data/lexique_metier.json"))
FORMATS_AUDIO = {".wav", ".mp3", ".m4a", ".mp4", ".flac", ".ogg", ".opus", ".webm", ".aac"}
FICHIERS_MODELE_REQUIS = {
    "model.bin", "config.json", "tokenizer.json", "vocabulary.txt"
}
PROBABILITE_LANGUE_MIN = 0.5
PROBABILITE_SILENCE_MAX = 0.5
LOGPROB_MOYEN_MIN = -1.0

LEXIQUE_DEFAUT = {
    "termes": [
        "fissure", "soudure", "corrosion", "rayure", "craquelure",
        "inclusion", "piqûre", "écaille", "laminage", "oxydation",
        "tôle", "acier", "bride", "boulon", "palier", "roulement",
        "fuite", "usure", "déformation", "côté gauche", "côté droit",
    ],
    # À remplir APRÈS l'analyse d'erreurs : {"mot mal transcrit": "mot correct"}
    "corrections": {},
}


class VoixIndisponible(RuntimeError):
    """faster-whisper ou le modèle n'est pas utilisable."""


class AudioInvalide(ValueError):
    """Le fichier audio est introuvable ou illisible."""


def charger_lexique() -> dict:
    if LEXIQUE_PATH.exists():
        try:
            data = json.loads(LEXIQUE_PATH.read_text(encoding="utf-8"))
            return {
                "termes": data.get("termes", []),
                "corrections": data.get("corrections", {}),
            }
        except (OSError, json.JSONDecodeError) as exc:
            raise VoixIndisponible(f"Lexique illisible : {exc}") from exc
    return LEXIQUE_DEFAUT


@lru_cache(maxsize=2)
def _charger_modele(nom: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise VoixIndisponible("faster-whisper n'est pas installé") from exc

    modele_local = _resoudre_modele_local(nom)
    try:
        return WhisperModel(
            str(modele_local), device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
        )
    except Exception as exc:
        raise VoixIndisponible(f"Échec du chargement du modèle local {modele_local} : {exc}") from exc


def _resoudre_modele_local(nom: str) -> Path:
    """Résout un bundle local faster-whisper sans déclencher de téléchargement."""
    racine = Path(WHISPER_DIR)
    candidats = [Path(nom), racine / nom]

    # Prend en charge le cache Hugging Face créé par faster-whisper.
    snapshots = racine / f"models--Systran--faster-whisper-{nom}" / "snapshots"
    if snapshots.is_dir():
        candidats.extend(sorted(snapshots.iterdir(), reverse=True))

    for candidat in candidats:
        if candidat.is_dir() and all((candidat / nom_fichier).is_file()
                                     for nom_fichier in FICHIERS_MODELE_REQUIS):
            return candidat.resolve()

    attendu = racine / nom
    raise VoixIndisponible(
        f"Modèle Whisper '{nom}' absent ou incomplet. Placez son bundle local dans "
        f"{attendu} (fichiers requis : {', '.join(sorted(FICHIERS_MODELE_REQUIS))}). "
        "Aucun téléchargement automatique n'a été tenté."
    )


def appliquer_corrections(texte: str, corrections: dict) -> str:
    for faux, juste in corrections.items():
        motif = r"(?<!\w)" + re.escape(faux) + r"(?!\w)"
        texte = re.sub(motif, juste, texte, flags=re.IGNORECASE)
    return texte


def transcrire(chemin, utiliser_lexique: bool = True, modele: str = None,
               langue: str = "fr") -> dict:
    chemin = Path(chemin)
    if not chemin.exists():
        raise AudioInvalide(f"Fichier audio introuvable : {chemin}")
    if not chemin.is_file():
        raise AudioInvalide("Le chemin audio doit désigner un fichier.")
    if chemin.suffix.lower() not in FORMATS_AUDIO:
        raise AudioInvalide(
            f"Format audio non pris en charge : {chemin.suffix or '(sans extension)'}"
        )
    if chemin.stat().st_size == 0:
        raise AudioInvalide("Le fichier audio est vide.")

    whisper = _charger_modele(modele or WHISPER_MODEL)
    lexique = charger_lexique() if utiliser_lexique else None
    prompt = None
    if lexique and lexique["termes"]:
        prompt = "Inspection industrielle : " + ", ".join(lexique["termes"]) + "."

    debut = time.perf_counter()
    try:
        segments_generateur, info = whisper.transcribe(
            str(chemin),
            language=langue,
            beam_size=5,
            initial_prompt=prompt,
            vad_filter=True,
        )
        segments = list(segments_generateur)
    except Exception as exc:
        raise AudioInvalide(f"Audio illisible : {exc}") from exc
    latence = time.perf_counter() - debut

    segments_info = []
    textes = []
    incertitudes = []
    for segment in segments:
        texte_segment = segment.text.strip()
        textes.append(texte_segment)
        detail = {"debut_s": round(segment.start, 3),
                  "fin_s": round(segment.end, 3), "texte": texte_segment}
        for nom in ("avg_logprob", "no_speech_prob", "compression_ratio"):
            valeur = getattr(segment, nom, None)
            if valeur is not None:
                detail[nom] = round(float(valeur), 4)
        segments_info.append(detail)

    texte = " ".join(t for t in textes if t).strip()
    probabilite_langue = float(getattr(info, "language_probability", 0.0) or 0.0)
    if not texte:
        statut = "vide"
        incertitudes.append("transcription_vide")
    else:
        if probabilite_langue < PROBABILITE_LANGUE_MIN:
            incertitudes.append("langue_peu_probable")
        if any(s.get("no_speech_prob", 0) > PROBABILITE_SILENCE_MAX for s in segments_info):
            incertitudes.append("probabilite_silence_elevee")
        if any(s.get("avg_logprob", 0) < LOGPROB_MOYEN_MIN for s in segments_info):
            incertitudes.append("confiance_segment_faible")
        statut = "incertain" if incertitudes else "ok"

    if lexique and lexique["corrections"]:
        texte = appliquer_corrections(texte, lexique["corrections"])

    return {
        "texte": texte,
        "langue": info.language,
        "probabilite_langue": round(probabilite_langue, 3),
        "duree_audio_s": round(info.duration, 2),
        "latence_s": round(latence, 3),
        "mode": "lexique" if utiliser_lexique else "brut",
        "modele": modele or WHISPER_MODEL,
        "statut": statut,
        "incertitudes": incertitudes,
        "segments": segments_info,
        "confiance": {
            "probabilite_langue": round(probabilite_langue, 3),
            "avg_logprob_moyen": round(
                sum(s["avg_logprob"] for s in segments_info if "avg_logprob" in s)
                / max(sum("avg_logprob" in s for s in segments_info), 1), 4
            ),
        },
    }
