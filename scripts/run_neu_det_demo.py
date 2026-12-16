"""Run a balanced, reproducible NEU-DET validation subset through the live API.

Inside the running backend container:
  Get-Content scripts/run_neu_det_demo.py -Raw | docker compose exec -T backend python -
Only aggregate results are printed. Source images remain outside Git.
"""
from collections import Counter
from pathlib import Path
import json
import statistics

import httpx


DATASET = Path("/data/yolo/images/val")
BASE_URL = "http://127.0.0.1:8000"
CLASSES = ("crazing", "inclusion", "patches", "pitted_surface", "rolled-in_scale", "scratches")
PER_CLASS = 7  # 42 balanced images, approximately the requested 40.


def dataset_class(path: Path):
    return next((name for name in CLASSES if path.stem.startswith(name + "_")), None)


def main():
    if not DATASET.is_dir():
        raise SystemExit(f"NEU-DET validation folder not found: {DATASET}")
    candidates = {name: sorted(p for p in DATASET.glob("*.jpg") if dataset_class(p) == name)
                  for name in CLASSES}
    if any(len(paths) < PER_CLASS for paths in candidates.values()):
        raise SystemExit("The local validation split does not have at least seven images per class.")
    selected = [(name, path) for name in CLASSES for path in candidates[name][:PER_CLASS]]

    with httpx.Client(base_url=BASE_URL, timeout=180) as client:
        existing = client.get("/inspections", params={"limit": 500, "equipment": "NEU-DET validation"})
        existing.raise_for_status()
        completed = {item.get("dataset_source", {}).get("sample_id")
                     for item in existing.json().get("inspections", [])
                     if item.get("dataset_source", {}).get("dataset") == "NEU-DET"}
        detections_by_class = Counter()
        latencies = []
        created = skipped = 0
        for class_name, path in selected:
            if path.stem in completed:
                skipped += 1
                continue
            with path.open("rb") as image:
                response = client.post("/inspections", files={
                    "image": (path.name, image, "image/jpeg")
                }, data={
                    "piece_type": "surface_acier",
                    "equipment_name": "NEU-DET validation / " + class_name,
                    "provenance": "demo",
                    "image_source": "dataset_demo",
                    "dataset_label": "NEU-DET",
                    "dataset_split": "validation",
                })
            response.raise_for_status()
            result = response.json()
            source = result.get("dataset_source") or {}
            if source.get("dataset") != "NEU-DET" or source.get("detector") != "YOLO11":
                raise RuntimeError(f"Unexpected pipeline/source for {path.name}")
            found = result.get("detections", {}).get("results", {}).get("defauts", [])
            detections_by_class.update(item.get("classe") for item in found if item.get("classe"))
            latency = result.get("detections", {}).get("telemetry", {}).get("vision_inference_ms")
            if isinstance(latency, (int, float)):
                latencies.append(float(latency))
            created += 1

    summary = {
        "dataset": "NEU-DET",
        "split": "validation",
        "selection": {"per_class": PER_CLASS, "target": len(selected),
                      "created_this_run": created, "already_present": skipped},
        "pipeline": "YOLO11 live API inference; PatchCore omitted because its local coreset is trained for MVTec metal_nut",
        "new_detections_by_model_class": dict(sorted(detections_by_class.items())),
        "vision_latency_ms_mean": round(statistics.mean(latencies), 2) if latencies else None,
        "vision_latency_ms_median": round(statistics.median(latencies), 2) if latencies else None,
        "provenance": "demo / dataset_demo; each inspection retains the NEU-DET source badge",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
