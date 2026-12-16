"""Détection de défauts industriels avec YOLO11 et ONNX Runtime."""

import os
from functools import lru_cache

import cv2
import numpy as np
import onnxruntime as ort


MODEL_PATH = os.getenv("MODEL_PATH", "/data/best.onnx")
IMAGE_SIZE = 640

CLASS_NAMES = {
    0: "crazing",
    1: "inclusion",
    2: "patches",
    3: "pitted_surface",
    4: "rolled-in_scale",
    5: "scratches",
}


@lru_cache(maxsize=1)
def _charger_modele():
    if not os.path.isfile(MODEL_PATH):
        raise FileNotFoundError(f"Modèle ONNX introuvable : {MODEL_PATH}")

    session = ort.InferenceSession(
        MODEL_PATH,
        providers=["CPUExecutionProvider"]
    )

    return session


def _pretraiter(image):
    hauteur, largeur = image.shape[:2]

    ratio = min(IMAGE_SIZE / largeur, IMAGE_SIZE / hauteur)
    nouvelle_largeur = int(round(largeur * ratio))
    nouvelle_hauteur = int(round(hauteur * ratio))

    image_redimensionnee = cv2.resize(
        image,
        (nouvelle_largeur, nouvelle_hauteur)
    )

    pad_x = (IMAGE_SIZE - nouvelle_largeur) / 2
    pad_y = (IMAGE_SIZE - nouvelle_hauteur) / 2

    gauche = int(round(pad_x - 0.1))
    droite = int(round(pad_x + 0.1))
    haut = int(round(pad_y - 0.1))
    bas = int(round(pad_y + 0.1))

    image_pad = cv2.copyMakeBorder(
        image_redimensionnee,
        haut,
        bas,
        gauche,
        droite,
        cv2.BORDER_CONSTANT,
        value=(114, 114, 114)
    )

    image_rgb = cv2.cvtColor(image_pad, cv2.COLOR_BGR2RGB)
    image_rgb = image_rgb.astype(np.float32) / 255.0

    tensor = np.transpose(image_rgb, (2, 0, 1))
    tensor = np.expand_dims(tensor, axis=0)

    return tensor, ratio, gauche, haut


def detecter(chemin_image: str, conf: float = 0.25, imgsz: int = 640) -> dict:
    """Détecte les défauts et retourne leurs boîtes en pixels originaux."""

    if imgsz != IMAGE_SIZE:
        raise ValueError("Ce modèle ONNX attend une image de 640 x 640.")

    image = cv2.imread(chemin_image)

    if image is None:
        raise ValueError(f"Impossible de lire l'image : {chemin_image}")

    return detecter_image(image, conf=conf, imgsz=imgsz)


def detecter_image(image: np.ndarray, conf: float = 0.25, imgsz: int = 640) -> dict:
    """Inférence ONNX sur une frame BGR déjà décodée (voie webcam)."""
    if imgsz != IMAGE_SIZE:
        raise ValueError("Ce modèle ONNX attend une image de 640 x 640.")
    if image is None or image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("Frame image invalide.")

    session = _charger_modele()
    input_name = session.get_inputs()[0].name

    tensor, ratio, pad_x, pad_y = _pretraiter(image)

    sorties = session.run(
        None,
        {input_name: tensor}
    )

    predictions = sorties[0][0].T

    boites = []
    scores = []
    classes = []

    for prediction in predictions:
        cx, cy, largeur, hauteur = prediction[:4]
        scores_classes = prediction[4:]

        classe_id = int(np.argmax(scores_classes))
        score = float(scores_classes[classe_id])

        if score < conf:
            continue

        x1 = (cx - largeur / 2 - pad_x) / ratio
        y1 = (cy - hauteur / 2 - pad_y) / ratio
        x2 = (cx + largeur / 2 - pad_x) / ratio
        y2 = (cy + hauteur / 2 - pad_y) / ratio

        h, w = image.shape[:2]

        x1 = float(np.clip(x1, 0, w))
        y1 = float(np.clip(y1, 0, h))
        x2 = float(np.clip(x2, 0, w))
        y2 = float(np.clip(y2, 0, h))

        if x2 <= x1 or y2 <= y1:
            continue

        boites.append([x1, y1, x2 - x1, y2 - y1])
        scores.append(score)
        classes.append(classe_id)

    indices_retenus = []

    for classe_id in set(classes):
        indices = [
            i for i, c in enumerate(classes)
            if c == classe_id
        ]

        boites_classe = [boites[i] for i in indices]
        scores_classe = [scores[i] for i in indices]

        indices_nms = cv2.dnn.NMSBoxes(
            boites_classe,
            scores_classe,
            conf,
            0.45
        )

        if len(indices_nms) > 0:
            indices_retenus.extend(
                indices[i] for i in np.array(indices_nms).flatten()
            )

    defauts = []

    for i in indices_retenus:
        x, y, largeur, hauteur = boites[i]

        defauts.append({
            "classe": CLASS_NAMES[classes[i]],
            "confiance": round(scores[i], 3),
            "boite": [
                round(x, 1),
                round(y, 1),
                round(x + largeur, 1),
                round(y + hauteur, 1)
            ]
        })

    return {
        "modele": os.path.basename(MODEL_PATH),
        "n_defauts": len(defauts),
        "defauts": defauts
    }
