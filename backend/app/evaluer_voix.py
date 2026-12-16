"""Évaluation de la transcription : WER brut contre WER avec lexique métier.

Usage (dans le conteneur) :
    python -m app.evaluer_voix --limit 3          # test rapide
    python -m app.evaluer_voix                     # évaluation complète

Entrées : /data/voix/references.csv (séparateur ;, colonnes
fichier;texte_reference) et les fichiers audio dans /data/voix/.
Sortie  : /data/evaluation_voix_AAAAMMJJ_HHMMSS.json (rien n'est écrasé).
"""
import argparse
import csv
import json
import re
import statistics
from datetime import datetime
from pathlib import Path

from app import voice


def normaliser(texte: str) -> list:
    texte = texte.lower().replace("’", "'")
    texte = re.sub(r"[^\w'\-\s]", " ", texte)
    return texte.split()


def aligner(ref: list, hyp: list) -> list:
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cout = 0 if ref[i - 1] == hyp[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cout)
    ops, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1):
            ops.append(("ok" if ref[i - 1] == hyp[j - 1] else "sub", ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            ops.append(("del", ref[i - 1], None))
            i -= 1
        else:
            ops.append(("ins", None, hyp[j - 1]))
            j -= 1
    ops.reverse()
    return ops


def evaluer_mode(echantillons, utiliser_lexique, modele, mots_metier):
    resultats, latences = [], []
    erreurs_metier = erreurs_courants = total_metier = total_courants = 0
    sub = dele = ins = total_ref = 0
    exemples_erreurs = []

    # échauffement : le premier appel charge le modèle et fausserait la latence
    voice.transcrire(echantillons[0][0], utiliser_lexique, modele)

    for chemin, reference in echantillons:
        sortie = voice.transcrire(chemin, utiliser_lexique, modele)
        ref, hyp = normaliser(reference), normaliser(sortie["texte"])
        ops = aligner(ref, hyp)
        s = sum(1 for o in ops if o[0] == "sub")
        dl = sum(1 for o in ops if o[0] == "del")
        it = sum(1 for o in ops if o[0] == "ins")
        wer = (s + dl + it) / max(len(ref), 1)
        sub, dele, ins, total_ref = sub + s, dele + dl, ins + it, total_ref + len(ref)
        for typ, r, h in ops:
            if r is None:
                continue
            est_metier = r in mots_metier
            total_metier += est_metier
            total_courants += not est_metier
            if typ in ("sub", "del"):
                erreurs_metier += est_metier
                erreurs_courants += not est_metier
                exemples_erreurs.append({"fichier": chemin.name, "type": typ,
                                         "attendu": r, "obtenu": h, "mot_metier": est_metier})
        latences.append(sortie["latence_s"])
        resultats.append({"fichier": chemin.name, "reference": reference,
                          "transcription": sortie["texte"], "wer": round(wer, 4),
                          "latence_s": sortie["latence_s"]})

    return {
        "wer_global": round((sub + dele + ins) / max(total_ref, 1), 4),
        "wer_moyen_echantillons": round(statistics.mean(r["wer"] for r in resultats), 4),
        "substitutions": sub, "suppressions": dele, "insertions": ins,
        "mots_reference": total_ref,
        "taux_erreur_mots_metier": round(erreurs_metier / max(total_metier, 1), 4),
        "taux_erreur_mots_courants": round(erreurs_courants / max(total_courants, 1), 4),
        "latence_mediane_s": round(statistics.median(latences), 3),
        "details": resultats,
        "erreurs": exemples_erreurs,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dossier", default="/data/voix")
    parser.add_argument("--modele", default=None)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    dossier = Path(args.dossier)
    csv_path = dossier / "references.csv"
    if not csv_path.exists():
        raise SystemExit(f"references.csv introuvable dans {dossier}")

    echantillons = []
    avertissements = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        lecteur = csv.DictReader(f, delimiter=";")
        colonnes = set(lecteur.fieldnames or [])
        if not {"fichier", "texte_reference"}.issubset(colonnes):
            raise SystemExit("Le CSV doit contenir les colonnes fichier et texte_reference.")
        for numero, ligne in enumerate(lecteur, start=2):
            nom_fichier = (ligne.get("fichier") or "").strip()
            reference = (ligne.get("texte_reference") or "").strip()
            if not nom_fichier:
                avertissements.append(f"Référence absente (nom de fichier vide, ligne {numero}).")
                if not reference:
                    avertissements.append(f"Référence textuelle absente (ligne {numero}).")
                continue
            audio = dossier / nom_fichier
            if not reference:
                avertissements.append(f"Référence textuelle absente : {audio.name} (ligne {numero}).")
            if not audio.exists():
                avertissements.append(f"Audio manquant : {audio.name} (ligne {numero}).")
            if not audio.exists() or not reference:
                continue
            echantillons.append((audio, reference))
    for avertissement in avertissements:
        print(f"AVERTISSEMENT : {avertissement}")
    if args.limit:
        echantillons = echantillons[: args.limit]
    if not echantillons:
        raise SystemExit("Aucun échantillon utilisable (audio + référence).")
    print(f"{len(echantillons)} échantillons, modèle {args.modele or voice.WHISPER_MODEL}")

    lexique = voice.charger_lexique()
    mots_metier = {m for t in lexique["termes"] for m in normaliser(t)}

    rapport = {"date": datetime.now().isoformat(timespec="seconds"),
               "modele": args.modele or voice.WHISPER_MODEL,
               "nb_echantillons": len(echantillons)}
    for nom, utiliser in (("brut", False), ("lexique", True)):
        print(f"--- mode {nom} ---")
        rapport[nom] = evaluer_mode(echantillons, utiliser, args.modele, mots_metier)
        r = rapport[nom]
        print(f"{'Fichier':40} {'WER':>8} {'Latence (s)':>12}")
        for detail in r["details"]:
            print(f"{detail['fichier'][:40]:40} {detail['wer']:>8.2%} {detail['latence_s']:>12.3f}")
        print(f"{'MOYENNE PAR FICHIER':40} {r['wer_moyen_echantillons']:>8.2%} {r['latence_mediane_s']:>12.3f}")
        print(f"WER global pondéré par les mots : {r['wer_global']:.2%}")
        print(f"Taux erreur mots métier : {r['taux_erreur_mots_metier']:.2%} | "
              f"mots courants : {r['taux_erreur_mots_courants']:.2%}")

    sortie = Path("/data") / f"evaluation_voix_{datetime.now():%Y%m%d_%H%M%S}.json"
    sortie.write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Rapport : {sortie}")


if __name__ == "__main__":
    main()
