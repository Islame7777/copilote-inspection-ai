"""Comparaison baseline classique / YOLO11 PyTorch / YOLO11 ONNX sur le jeu de validation NEU-DET.

Lancement (depuis le conteneur backend) :
  python -m app.compare_detectors --limit 20     # test rapide
  python -m app.compare_detectors                 # évaluation complète (360 images)

Protocole identique pour les trois méthodes : IoU 0,5, confiance 0,25 (YOLO), taille 640 (YOLO).
- "detection" : une prédiction est correcte si sa boîte recouvre un défaut réel (IoU >= 0,5), sans tenir compte de la classe.
  C'est la seule comparaison possible avec la baseline, qui ne classe pas les défauts.
- "avec_classe" (YOLO seulement) : la classe prédite doit aussi être la bonne.
La latence mesure la détection à partir d'une image déjà chargée en mémoire (lecture du fichier exclue).
Les résultats sont écrits dans un fichier horodaté : aucun ancien JSON n'est écrasé.
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

IMAGE_DIR = Path("/data/yolo/images/val")
LABEL_DIR = Path("/data/yolo/labels/val")
MODEL_PT = Path("/data/best.pt")
MODEL_ONNX = Path("/data/best.onnx")
SORTIE_DIR = Path("/data")

IOU_THRESHOLD = 0.50
CONF = 0.25
IMAGE_SIZE = 640
N_WARMUP = 3          # inférences "à vide" avant de chronométrer (évite une latence initiale gonflée)


def detecter_baseline(gray, aire_min=80, flou=25):
    fond = cv2.GaussianBlur(gray, (0, 0), flou)
    diff = cv2.absdiff(gray, fond)
    diff = cv2.GaussianBlur(diff, (5, 5), 0)

    _, masque = cv2.threshold(
        diff, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    noyau = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (5, 5)
    )
    masque = cv2.morphologyEx(masque, cv2.MORPH_OPEN, noyau)
    masque = cv2.morphologyEx(
        masque, cv2.MORPH_CLOSE, noyau, iterations=2
    )

    contours, _ = cv2.findContours(
        masque, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    boxes = []
    for contour in contours:
        if cv2.contourArea(contour) >= aire_min:
            x, y, w, h = cv2.boundingRect(contour)
            boxes.append([x, y, x + w, y + h])

    return boxes


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])

    inter = max(0, x2 - x1) * max(0, y2 - y1)

    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])

    union = area_a + area_b - inter
    return inter / union if union else 0


def compter_resultats(predictions, ground_truth, pred_classes=None, gt_classes=None):
    """Appariement glouton par IoU décroissant. Si les classes sont fournies, elles doivent aussi coïncider."""
    couples = []

    for pi, pred in enumerate(predictions):
        for gi, gt in enumerate(ground_truth):
            if pred_classes is not None and pred_classes[pi] != gt_classes[gi]:
                continue
            score = iou(pred, gt)
            if score >= IOU_THRESHOLD:
                couples.append((score, pi, gi))

    couples.sort(reverse=True)

    pred_utilisees = set()
    gt_utilises = set()

    for _, pi, gi in couples:
        if pi not in pred_utilisees and gi not in gt_utilises:
            pred_utilisees.add(pi)
            gt_utilises.add(gi)

    tp = len(pred_utilisees)
    fp = len(predictions) - tp
    fn = len(ground_truth) - tp

    return tp, fp, fn


def charger_annotations(label_path, width, height):
    """Retourne les boîtes (pixels) et les classes du fichier label YOLO."""
    boxes, classes = [], []

    for line in label_path.read_text().splitlines():
        values = line.split()

        if len(values) != 5:
            continue

        cls, xc, yc, bw, bh = map(float, values)

        boxes.append([
            (xc - bw / 2) * width,
            (yc - bh / 2) * height,
            (xc + bw / 2) * width,
            (yc + bh / 2) * height
        ])
        classes.append(int(cls))

    return boxes, classes


def detecter_yolo(model, image):
    """Inférence YOLO (PyTorch ou ONNX) sur une image déjà chargée. Retourne boîtes et classes."""
    resultats = model.predict(
        source=image,
        conf=CONF,
        imgsz=IMAGE_SIZE,
        verbose=False
    )

    boxes = resultats[0].boxes

    if boxes is None or len(boxes) == 0:
        return [], []

    return (
        boxes.xyxy.cpu().numpy().tolist(),
        boxes.cls.cpu().numpy().astype(int).tolist()
    )


def calculer_metriques(tp, fp, fn, images_evaluees):
    precision = tp / (tp + fp) if tp + fp else 0
    rappel = tp / (tp + fn) if tp + fn else 0

    f1 = (
        2 * precision * rappel / (precision + rappel)
        if precision + rappel else 0
    )

    return {
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "precision": round(precision, 4),
        "rappel": round(rappel, 4),
        "F1": round(f1, 4),
        "fausses_alertes_par_image": (
            round(fp / images_evaluees, 2)
            if images_evaluees else 0
        )
    }


def resume_latence(temps):
    if not temps:
        return {"moyenne": 0, "mediane": 0, "p95": 0}
    return {
        "moyenne": round(float(np.mean(temps)), 2),
        "mediane": round(float(np.median(temps)), 2),
        "p95": round(float(np.percentile(temps, 95)), 2)
    }


def evaluer(limit=None):
    for chemin in (MODEL_PT, MODEL_ONNX):
        if not chemin.exists():
            raise FileNotFoundError(f"Modèle introuvable : {chemin}")

    if not IMAGE_DIR.exists() or not LABEL_DIR.exists():
        raise FileNotFoundError(
            "Dossier des images ou des annotations introuvable."
        )

    modeles = {
        "yolo_pytorch": YOLO(str(MODEL_PT)),
        "yolo_onnx": YOLO(str(MODEL_ONNX), task="detect")
    }

    images = sorted(
        p for p in IMAGE_DIR.iterdir()
        if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    if limit:
        images = images[:limit]

    noms = ["baseline", "yolo_pytorch", "yolo_onnx"]
    comptes = {n: {"detection": [0, 0, 0], "avec_classe": [0, 0, 0]} for n in noms}
    temps = {n: [] for n in noms}

    # Échauffement (non chronométré) sur la première image lisible
    for p in images:
        premiere = cv2.imread(str(p))
        if premiere is not None:
            for modele in modeles.values():
                for _ in range(N_WARMUP):
                    detecter_yolo(modele, premiere)
            break

    images_evaluees = 0

    for path in images:
        label = LABEL_DIR / f"{path.stem}.txt"
        image = cv2.imread(str(path))

        if image is None or not label.exists():
            continue

        height, width = image.shape[:2]
        gt, gt_classes = charger_annotations(label, width, height)

        # Baseline : conversion en gris incluse dans la mesure, comme le prétraitement de YOLO
        start = time.perf_counter()
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        pred_base = detecter_baseline(gray)
        temps["baseline"].append((time.perf_counter() - start) * 1000)

        predictions = {"baseline": (pred_base, None)}
        for nom, modele in modeles.items():
            start = time.perf_counter()
            boites, classes = detecter_yolo(modele, image)
            temps[nom].append((time.perf_counter() - start) * 1000)
            predictions[nom] = (boites, classes)

        for nom, (boites, classes) in predictions.items():
            tp, fp, fn = compter_resultats(boites, gt)
            for i, v in enumerate((tp, fp, fn)):
                comptes[nom]["detection"][i] += v

            if classes is not None:
                tp, fp, fn = compter_resultats(boites, gt, classes, gt_classes)
                for i, v in enumerate((tp, fp, fn)):
                    comptes[nom]["avec_classe"][i] += v

        images_evaluees += 1

    rapport = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "images": images_evaluees,
        "iou": IOU_THRESHOLD,
        "confidence": CONF,
        "image_size": IMAGE_SIZE,
        "echauffement": N_WARMUP,
    }

    for nom in noms:
        entree = {
            "detection": calculer_metriques(*comptes[nom]["detection"], images_evaluees),
            "latence_ms": resume_latence(temps[nom])
        }
        if nom != "baseline":
            entree["avec_classe"] = calculer_metriques(*comptes[nom]["avec_classe"], images_evaluees)
        rapport[nom] = entree

    print(json.dumps(rapport, indent=2, ensure_ascii=False))

    nom_fichier = f"comparaison_baseline_yolo_{datetime.now():%Y%m%d_%H%M%S}.json"
    if limit:
        nom_fichier = nom_fichier.replace(".json", f"_test{limit}.json")
    chemin = SORTIE_DIR / nom_fichier
    chemin.write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nRésultats enregistrés : {chemin}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None, help="n'évaluer que les N premières images (test rapide)")
    evaluer(parser.parse_args().limit)
