"""Evaluate the existing ONNX detector against its real YOLO validation labels."""
import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from app import vision


def digest_files(paths: list[Path], root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        digest.update(b"\0")
    return digest.hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_targets(image: Path, label: Path) -> list[tuple[int, list[float]]]:
    from PIL import Image
    width, height = Image.open(image).size
    output = []
    if not label.exists():
        return output
    for line in label.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"Invalid YOLO label row in {label.name}")
        class_id = int(values[0])
        cx, cy, box_width, box_height = map(float, values[1:])
        output.append((class_id, [(cx - box_width / 2) * width,
                                  (cy - box_height / 2) * height,
                                  (cx + box_width / 2) * width,
                                  (cy + box_height / 2) * height]))
    return output


def iou(first: list[float], second: list[float]) -> float:
    x1, y1 = max(first[0], second[0]), max(first[1], second[1])
    x2, y2 = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    area_b = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    return intersection / max(area_a + area_b - intersection, 1e-12)


def average_precision(predictions, targets, threshold: float) -> tuple[float, int, int]:
    ground_truth = {}
    for image_id, rows in targets.items():
        ground_truth[image_id] = [box for box in rows]
    total = sum(len(boxes) for boxes in ground_truth.values())
    if not total:
        return float("nan"), 0, len(predictions)
    matched = {image_id: set() for image_id in ground_truth}
    ordered = sorted(predictions, key=lambda row: row[0], reverse=True)
    tp, fp = [], []
    for _, image_id, box in ordered:
        boxes = ground_truth.get(image_id, [])
        candidates = [(iou(box, target), index) for index, target in enumerate(boxes)
                      if index not in matched.get(image_id, set())]
        overlap, index = max(candidates, default=(0.0, -1))
        if overlap >= threshold:
            matched[image_id].add(index)
            tp.append(1.0)
            fp.append(0.0)
        else:
            tp.append(0.0)
            fp.append(1.0)
    if not ordered:
        return 0.0, 0, total
    cumulative_tp = np.cumsum(tp)
    cumulative_fp = np.cumsum(fp)
    recall = cumulative_tp / total
    precision = cumulative_tp / np.maximum(cumulative_tp + cumulative_fp, 1e-12)
    recall = np.concatenate(([0.0], recall, [1.0]))
    precision = np.concatenate(([0.0], precision, [0.0]))
    for index in range(len(precision) - 2, -1, -1):
        precision[index] = max(precision[index], precision[index + 1])
    points = np.where(recall[1:] != recall[:-1])[0]
    ap = float(np.sum((recall[points + 1] - recall[points]) * precision[points + 1]))
    return ap, int(cumulative_tp[-1]), total


def evaluate(images_dir: Path, labels_dir: Path, model: Path,
             confidence: float = 0.001) -> dict:
    image_paths = sorted(path for path in images_dir.iterdir()
                         if path.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if not image_paths:
        raise ValueError(f"No images in {images_dir}")
    vision.MODEL_PATH = str(model.resolve())
    vision._charger_modele.cache_clear()
    targets_by_class = {class_id: {} for class_id in vision.CLASS_NAMES}
    predictions_by_class = {class_id: [] for class_id in vision.CLASS_NAMES}
    labels = []
    timings = []
    for image_id, image_path in enumerate(image_paths):
        label_path = labels_dir / f"{image_path.stem}.txt"
        gt = load_targets(image_path, label_path)
        labels.append(label_path)
        for class_id, box in gt:
            targets_by_class[class_id].setdefault(image_id, []).append(box)
        started = time.perf_counter()
        result = vision.detecter(str(image_path), conf=confidence, imgsz=640)
        timings.append((time.perf_counter() - started) * 1000)
        for detection in result["defauts"]:
            class_id = next(key for key, value in vision.CLASS_NAMES.items()
                            if value == detection["classe"])
            predictions_by_class[class_id].append((
                float(detection["confiance"]), image_id, list(map(float, detection["boite"]))
            ))

    thresholds = [round(0.5 + 0.05 * index, 2) for index in range(10)]
    per_class = {}
    ap50, ap5095 = [], []
    total_tp, total_gt, total_predictions = 0, 0, 0
    for class_id, name in vision.CLASS_NAMES.items():
        class_targets = targets_by_class[class_id]
        positives = sum(len(boxes) for boxes in class_targets.values())
        class_predictions = predictions_by_class[class_id]
        if positives == 0:
            continue
        ap_values = [average_precision(class_predictions, class_targets, threshold)[0]
                     for threshold in thresholds]
        tp, _ = average_precision(class_predictions, class_targets, 0.5)[1:]
        per_class[name] = {"targets": positives, "predictions": len(class_predictions),
                           "ap50": ap_values[0], "ap50_95": statistics.mean(ap_values)}
        ap50.append(ap_values[0])
        ap5095.append(statistics.mean(ap_values))
        total_tp += tp
        total_gt += positives
        total_predictions += len(class_predictions)

    image_root = images_dir.parent.parent
    report_paths = image_paths + labels
    return {
        "evaluation": "YOLO ONNX custom AP evaluation at IoU 0.50:0.95",
        "dataset": "NEU-DET-derived local YOLO validation split",
        "split": "validation",
        "image_count": len(image_paths),
        "label_file_count": sum(path.is_file() for path in labels),
        "confidence_floor": confidence,
        "nms_iou": 0.45,
        "iou_thresholds": thresholds,
        "map50": statistics.mean(ap50),
        "map50_95": statistics.mean(ap5095),
        "precision_at_confidence_floor": total_tp / max(total_predictions, 1),
        "recall_at_confidence_floor": total_tp / max(total_gt, 1),
        "ground_truth_boxes": total_gt,
        "predicted_boxes": total_predictions,
        "vision_latency_ms_mean": statistics.mean(timings),
        "vision_latency_ms_median": statistics.median(timings),
        "model": str(model.name),
        "model_sha256": sha256_file(model),
        "dataset_manifest_sha256": digest_files(report_paths, image_root),
        "per_class": per_class,
        "limitations": [
            "Custom confidence floor and OpenCV NMS; compare only with identical protocol.",
            "Validation split is reused for evaluation and is not an independent test set.",
            "This report is not a claim about field performance.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confidence", type=float, default=0.001)
    args = parser.parse_args()
    result = evaluate(args.images, args.labels, args.model, args.confidence)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "image_count", "ground_truth_boxes", "map50", "map50_95",
        "precision_at_confidence_floor", "recall_at_confidence_floor",
        "vision_latency_ms_mean", "vision_latency_ms_median",
        "model_sha256", "dataset_manifest_sha256")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
