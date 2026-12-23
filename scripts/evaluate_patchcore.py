"""Evaluate PatchCore image-level scores on the real MVTec metal_nut test split."""
import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

from app import patchcore


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rank_auc(scores: list[float], labels: list[int]) -> float:
    positives, negatives = sum(labels), len(labels) - sum(labels)
    if not positives or not negatives:
        raise ValueError("AUROC needs both normal and anomalous images.")
    order = sorted(range(len(scores)), key=lambda index: scores[index])
    rank_sum = 0.0
    index = 0
    while index < len(order):
        end = index + 1
        while end < len(order) and scores[order[end]] == scores[order[index]]:
            end += 1
        average_rank = (index + 1 + end) / 2
        rank_sum += average_rank * sum(labels[order[pos]] for pos in range(index, end))
        index = end
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def evaluate(root: Path) -> dict:
    test_dir = root / "test"
    image_paths = sorted(path for path in test_dir.rglob("*.png") if path.is_file())
    if not image_paths:
        raise ValueError(f"No test PNG files in {test_dir}")
    patchcore.OUTPUT_DIR = Path("/tmp/vistara-patchcore-evaluation")
    patchcore.load_patchcore.cache_clear()
    scores, labels, timings, rows = [], [], [], []
    for image in image_paths:
        label = int(image.parent.name != "good")
        started = time.perf_counter()
        prediction = patchcore.detect_anomalies(str(image))
        elapsed = time.perf_counter() - started
        score = float(prediction["image_score"])
        scores.append(score)
        labels.append(label)
        timings.append(elapsed * 1000)
        rows.append({"image": image.relative_to(root).as_posix(),
                     "label_anomaly": label, "score": score,
                     "threshold": float(prediction["threshold"])})
    threshold = float(rows[0]["threshold"])
    predicted = [int(score >= threshold) for score in scores]
    tp = sum(p == 1 and y == 1 for p, y in zip(predicted, labels))
    fp = sum(p == 1 and y == 0 for p, y in zip(predicted, labels))
    fn = sum(p == 0 and y == 1 for p, y in zip(predicted, labels))
    tn = sum(p == 0 and y == 0 for p, y in zip(predicted, labels))
    backbone_sha = sha256_file(patchcore.BACKBONE_PATH)
    coreset_sha = sha256_file(patchcore.CORESET_PATH)
    return {
        "evaluation": "PatchCore image-level score evaluation",
        "dataset": "MVTec AD metal_nut test split",
        "split": "test",
        "sample_count": len(rows),
        "normal_count": labels.count(0),
        "anomaly_count": labels.count(1),
        "image_auroc": rank_auc(scores, labels),
        "threshold": threshold,
        "accuracy_at_configured_threshold": (tp + tn) / len(labels),
        "precision_at_configured_threshold": tp / max(tp + fp, 1),
        "recall_at_configured_threshold": tp / max(tp + fn, 1),
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "latency_ms_mean": statistics.mean(timings),
        "latency_ms_median": statistics.median(timings),
        "model": "PatchCore metal_nut",
        "backbone_sha256": backbone_sha,
        "coreset_sha256": coreset_sha,
        "rows": rows,
        "limitations": [
            "Image-level labels are derived from MVTec test category folders.",
            "No pixel-level AUROC or segmentation score is calculated.",
            "The threshold is the existing configured threshold, not retuned on test data.",
            "MVTec test results do not establish industrial field performance.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "sample_count", "normal_count", "anomaly_count", "image_auroc",
        "accuracy_at_configured_threshold", "precision_at_configured_threshold",
        "recall_at_configured_threshold", "latency_ms_mean", "latency_ms_median",
        "backbone_sha256", "coreset_sha256")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
