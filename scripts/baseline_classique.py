"""Baseline classique (sans apprentissage) pour NEU-DET : seuillage + morphologie + contours.

Pour une comparaison équitable avec YOLO11, évaluer uniquement sur le jeu de validation :
  python baseline_classique.py --images data/raw/neu-det/images --annotations data/raw/neu-det/annotations --val_dir data/yolo/images/val

Sans --val_dir, toutes les images annotées sont évaluées.
"""
import argparse, json, time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
import cv2
import numpy as np

EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp")


def lire_xml(chemin):
    racine = ET.parse(chemin).getroot()
    boites = []
    for obj in racine.findall("object"):
        bb = obj.find("bndbox")
        coords = [int(float(bb.find(k).text)) for k in ("xmin", "ymin", "xmax", "ymax")]
        boites.append((obj.find("name").text, coords))
    return boites


def detecter(gris, aire_min=80, flou=25):
    """Retourne une liste de boîtes (x1, y1, x2, y2)."""
    fond = cv2.GaussianBlur(gris, (0, 0), flou)                # éclairage de fond
    diff = cv2.absdiff(gris, fond)                            # ce qui s'écarte du fond
    diff = cv2.GaussianBlur(diff, (5, 5), 0)
    _, masque = cv2.threshold(diff, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    noyau = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    masque = cv2.morphologyEx(masque, cv2.MORPH_OPEN, noyau)
    masque = cv2.morphologyEx(masque, cv2.MORPH_CLOSE, noyau, iterations=2)
    contours, _ = cv2.findContours(masque, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boites = []
    for c in contours:
        if cv2.contourArea(c) >= aire_min:
            x, y, w, h = cv2.boundingRect(c)
            boites.append((x, y, x + w, y + h))
    return boites


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--images", required=True, help="dossier des images NEU-DET d'origine")
    p.add_argument("--annotations", required=True, help="dossier des XML NEU-DET")
    p.add_argument("--val_dir", default=None, help="dossier des images de validation (ex. data/yolo/images/val)")
    p.add_argument("--sortie", default="data/baseline_out")
    p.add_argument("--seuil_iou", type=float, default=0.5)
    p.add_argument("--n_visuels", type=int, default=30)
    a = p.parse_args()

    images = {f.stem: f for f in Path(a.images).rglob("*") if f.suffix.lower() in EXTENSIONS}

    # Restriction au jeu de validation
    if a.val_dir:
        val = {f.stem for f in Path(a.val_dir).rglob("*") if f.suffix.lower() in EXTENSIONS}
        if not val:
            raise SystemExit(f"Aucune image trouvée dans {a.val_dir}")
        images = {s: f for s, f in images.items() if s in val}
        print(f"Jeu de validation : {len(val)} images demandées, {len(images)} retrouvées dans --images")

    sortie = Path(a.sortie); sortie.mkdir(parents=True, exist_ok=True)

    vrais = defaultdict(int)       # défauts réels par classe
    trouves = defaultdict(int)     # défauts réels retrouvés par classe
    n_pred, n_pred_ok, temps, n_img = 0, 0, [], 0

    for xml in sorted(Path(a.annotations).rglob("*.xml")):
        if xml.stem not in images:
            continue
        gris = cv2.imread(str(images[xml.stem]), cv2.IMREAD_GRAYSCALE)
        if gris is None:
            continue
        gt = lire_xml(xml)
        t0 = time.perf_counter()
        pred = detecter(gris)
        temps.append((time.perf_counter() - t0) * 1000)
        n_img += 1

        utilises = set()
        for classe, boite in gt:
            vrais[classe] += 1
            meilleur, idx = 0.0, None
            for i, pb in enumerate(pred):
                if i in utilises:
                    continue
                v = iou(boite, pb)
                if v > meilleur:
                    meilleur, idx = v, i
            if idx is not None and meilleur >= a.seuil_iou:
                trouves[classe] += 1
                utilises.add(idx)
        n_pred += len(pred)
        n_pred_ok += len(utilises)

        if n_img <= a.n_visuels:
            vis = cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)
            for _, b in gt:
                cv2.rectangle(vis, (b[0], b[1]), (b[2], b[3]), (0, 200, 0), 2)    # vert = réel
            for b in pred:
                cv2.rectangle(vis, (b[0], b[1]), (b[2], b[3]), (0, 0, 255), 1)    # rouge = prédit
            cv2.imwrite(str(sortie / f"{xml.stem}.png"), vis)

    if n_img == 0:
        raise SystemExit("Aucune image traitée : vérifie --images, --annotations et --val_dir.")

    tv, tt = sum(vrais.values()), sum(trouves.values())
    rappel = tt / tv if tv else 0.0
    precision = n_pred_ok / n_pred if n_pred else 0.0
    fausses = (n_pred - n_pred_ok) / n_img
    latence = float(np.mean(temps))

    print(f"Images évaluées : {n_img}")
    print(f"{'classe':<18}{'défauts':>8}{'trouvés':>9}{'rappel':>8}")
    for c in sorted(vrais):
        print(f"{c:<18}{vrais[c]:>8}{trouves[c]:>9}{trouves[c] / vrais[c]:>8.2f}")
    print(f"{'TOTAL':<18}{tv:>8}{tt:>9}{rappel:>8.2f}")
    print(f"Précision (boîtes correctes / boîtes prédites) : {precision:.2f}")
    print(f"Fausses alertes par image : {fausses:.1f}")
    print(f"Latence moyenne : {latence:.1f} ms/image")

    # Sauvegarde des résultats pour le rapport
    resultats = {
        "jeu": "val" if a.val_dir else "toutes les images",
        "images": n_img, "seuil_iou": a.seuil_iou,
        "rappel_total": round(rappel, 4), "precision": round(precision, 4),
        "fausses_alertes_par_image": round(fausses, 2), "latence_ms": round(latence, 1),
        "rappel_par_classe": {c: round(trouves[c] / vrais[c], 4) for c in sorted(vrais)},
    }
    (sortie / "resultats_baseline.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Résultats enregistrés : {sortie / 'resultats_baseline.json'}")


if __name__ == "__main__":
    main()