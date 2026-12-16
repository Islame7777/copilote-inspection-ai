from pathlib import Path
from collections import defaultdict

import cv2
from app.vision import detecter

IMAGE_DIR = Path("/data/yolo/images/val")
LABEL_DIR = Path("/data/yolo/labels/val")
CONF = 0.25
IOU_THRESHOLD = 0.50

stats = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})


def iou(box_a, box_b):
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)

    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0


images = sorted(
    p for p in IMAGE_DIR.iterdir()
    if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
)

for image_path in images:
    label_path = LABEL_DIR / f"{image_path.stem}.txt"
    image = cv2.imread(str(image_path))

    if image is None or not label_path.exists():
        continue

    height, width = image.shape[:2]
    ground_truth = []

    for line in label_path.read_text().splitlines():
        values = line.split()
        if len(values) != 5:
            continue

        cls, xc, yc, bw, bh = map(float, values)
        x1 = (xc - bw / 2) * width
        y1 = (yc - bh / 2) * height
        x2 = (xc + bw / 2) * width
        y2 = (yc + bh / 2) * height

        ground_truth.append({
            "class": int(cls),
            "box": [x1, y1, x2, y2],
            "matched": False
        })

    predictions = detecter(str(image_path), conf=CONF)["defauts"]
    predictions.sort(key=lambda p: p["confiance"], reverse=True)

    for pred in predictions:
        cls = next(
            k for k, v in {
                0: "crazing",
                1: "inclusion",
                2: "patches",
                3: "pitted_surface",
                4: "rolled-in_scale",
                5: "scratches"
            }.items() if v == pred["classe"]
        )

        best_gt = None
        best_iou = 0

        for gt in ground_truth:
            if gt["class"] != cls or gt["matched"]:
                continue

            score = iou(pred["boite"], gt["box"])

            if score > best_iou:
                best_iou = score
                best_gt = gt

        if best_gt is not None and best_iou >= IOU_THRESHOLD:
            stats[cls]["tp"] += 1
            best_gt["matched"] = True
        else:
            stats[cls]["fp"] += 1

    for gt in ground_truth:
        if not gt["matched"]:
            stats[gt["class"]]["fn"] += 1

names = {
    0: "crazing",
    1: "inclusion",
    2: "patches",
    3: "pitted_surface",
    4: "rolled-in_scale",
    5: "scratches"
}

print(f"\nImages évaluées : {len(images)}")
print(f"Confiance : {CONF} | IoU : {IOU_THRESHOLD}")
print("\nCLASSE              TP    FP    FN   PRECISION   RAPPEL")

total = {"tp": 0, "fp": 0, "fn": 0}

for cls in range(6):
    s = stats[cls]
    total["tp"] += s["tp"]
    total["fp"] += s["fp"]
    total["fn"] += s["fn"]

    precision = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 0
    recall = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 0

    print(
        f"{names[cls]:19} "
        f"{s['tp']:4} {s['fp']:5} {s['fn']:5} "
        f"{precision:10.3f} {recall:9.3f}"
    )

precision = total["tp"] / (total["tp"] + total["fp"]) if total["tp"] + total["fp"] else 0
recall = total["tp"] / (total["tp"] + total["fn"]) if total["tp"] + total["fn"] else 0
f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0

print("\nTOTAL")
print(total)
print(f"Precision globale : {precision:.4f}")
print(f"Rappel global     : {recall:.4f}")
print(f"F1-score          : {f1:.4f}")
