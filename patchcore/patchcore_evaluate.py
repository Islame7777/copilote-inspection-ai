
import csv
import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from sklearn.metrics import (
    roc_auc_score,
    precision_score,
    recall_score,
    f1_score,
    roc_curve
)

from patchcore_resnet18 import (
    load_model,
    extract_features,
    TRANSFORM,
    DEVICE,
    IMAGE_SIZE,
    CORESET_PATH
)

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "data" / "raw" / "mvtec-ad" / "metal_nut"

TEST_DIR = DATASET / "test"
MASK_DIR = DATASET / "ground_truth"

OUTPUT_DIR = Path(__file__).resolve().parent / "models" / "evaluation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CATEGORIES = ["good", "bent", "color", "flip", "scratch"]
EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp"}


def predict(model, coreset, image_path):
    image = Image.open(image_path).convert("RGB")
    tensor = TRANSFORM(image).unsqueeze(0).to(DEVICE)

    start = time.perf_counter()

    with torch.no_grad():
        patches = extract_features(model, tensor)
        distances = torch.cdist(patches, coreset)
        minimum = distances.min(dim=1).values

        anomaly_map = minimum.reshape(1, 1, 32, 32)
        anomaly_map = F.interpolate(
            anomaly_map,
            size=(IMAGE_SIZE, IMAGE_SIZE),
            mode="bilinear",
            align_corners=False
        )

    latency = (time.perf_counter() - start) * 1000
    anomaly_map = anomaly_map.squeeze().cpu().numpy()

    return anomaly_map, latency


def get_mask(category, image_path):
    if category == "good":
        return np.zeros((IMAGE_SIZE, IMAGE_SIZE), dtype=np.uint8)

    mask_path = MASK_DIR / category / f"{image_path.stem}_mask.png"

    if not mask_path.exists():
        raise FileNotFoundError(f"Masque manquant : {mask_path}")

    mask = Image.open(mask_path).convert("L")
    mask = mask.resize(
        (IMAGE_SIZE, IMAGE_SIZE),
        Image.Resampling.NEAREST
    )

    return (np.asarray(mask) > 0).astype(np.uint8)


def main():
    model = load_model()

    coreset = torch.load(
        CORESET_PATH,
        map_location=DEVICE,
        weights_only=True
    )

    image_scores = []
    image_labels = []
    pixel_scores = []
    pixel_labels = []
    latencies = []
    rows = []

    for category in CATEGORIES:
        folder = TEST_DIR / category

        if not folder.exists():
            raise FileNotFoundError(f"Catégorie absente : {folder}")

        images = sorted(
            p for p in folder.iterdir()
            if p.suffix.lower() in EXTENSIONS
        )

        print(f"\n{category}: {len(images)} images")

        for image_path in images:
            anomaly_map, latency = predict(
                model, coreset, image_path
            )

            mask = get_mask(category, image_path)
            score = float(anomaly_map.max())
            label = 0 if category == "good" else 1

            image_scores.append(score)
            image_labels.append(label)

            pixel_scores.append(anomaly_map.ravel())
            pixel_labels.append(mask.ravel())
            latencies.append(latency)

            rows.append({
                "image": image_path.name,
                "category": category,
                "label": label,
                "score": score,
                "latency_ms": latency
            })

            print(f"{image_path.name}: score={score:.4f}")

    image_scores = np.asarray(image_scores)
    image_labels = np.asarray(image_labels)
    pixel_scores = np.concatenate(pixel_scores)
    pixel_labels = np.concatenate(pixel_labels)

    image_auc = roc_auc_score(image_labels, image_scores)
    pixel_auc = roc_auc_score(pixel_labels, pixel_scores)

    fpr, tpr, thresholds = roc_curve(
        image_labels, image_scores
    )

    threshold = float(thresholds[np.argmax(tpr - fpr)])
    predictions = (image_scores >= threshold).astype(int)

    precision = precision_score(
        image_labels, predictions, zero_division=0
    )
    recall = recall_score(
        image_labels, predictions, zero_division=0
    )
    f1 = f1_score(
        image_labels, predictions, zero_division=0
    )

    results = {
        "model": "PatchCore ResNet18",
        "dataset": "MVTec AD metal_nut",
        "images_evaluated": len(image_scores),
        "coreset_size": int(coreset.shape[0]),
        "image_AUROC": float(image_auc),
        "pixel_AUROC": float(pixel_auc),
        "precision": float(precision),
        "recall": float(recall),
        "F1": float(f1),
        "threshold": threshold,
        "mean_latency_ms": float(np.mean(latencies))
    }

    with open(
        OUTPUT_DIR / "patchcore_metrics.json",
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(results, f, indent=4)

    with open(
        OUTPUT_DIR / "patchcore_image_results.csv",
        "w",
        newline="",
        encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print("\n========== PATCHCORE EVALUATION ==========")
    for key, value in results.items():
        print(f"{key}: {value}")

    print(f"\nRésultats : {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
