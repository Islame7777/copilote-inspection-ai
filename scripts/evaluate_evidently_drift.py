"""Create an explicitly retrospective drift report from real inspection cohorts."""
import argparse
import csv
import json
import os
import urllib.request
from datetime import date
from pathlib import Path

FEATURES = ("status", "conflict", "detector", "defect_count", "decision")


def fetch_inspections(base_url: str, api_key: str) -> list[dict]:
    headers = {"X-API-Key": api_key} if api_key else {}
    request = urllib.request.Request(
        base_url.rstrip("/") + "/inspections?limit=500", headers=headers
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response).get("inspections", [])


def make_features(rows: list[dict]) -> list[dict]:
    output = []
    for row in rows:
        if row.get("provenance") != "non_verifiee":
            continue
        output.append({
            "created_at": str(row.get("created_at", ""))[:10],
            "status": row.get("status") or "missing",
            "conflict": str(bool(row.get("conflict"))).lower(),
            "detector": row.get("detector") or "missing",
            "defect_count": len(row.get("defects") or []),
            "decision": row.get("decision") or "missing",
        })
    return output


def partition(rows: list[dict], reference_end: date) -> tuple[list[dict], list[dict]]:
    reference, current = [], []
    for row in rows:
        try:
            observed = date.fromisoformat(row["created_at"])
        except (KeyError, ValueError):
            continue
        (reference if observed < reference_end else current).append(row)
    if len(reference) < 2 or len(current) < 2:
        raise ValueError(
            f"Cohortes insuffisantes autour de {reference_end}: "
            f"reference={len(reference)}, current={len(current)}."
        )
    return reference, current


def save_snapshot(rows: list[dict], path: Path) -> dict:
    features = make_features(rows)
    if not features:
        raise ValueError("Aucune inspection non_verifiee disponible pour l’analyse rétrospective.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("created_at", *FEATURES))
        writer.writeheader()
        writer.writerows(features)
    return {"rows": len(features), "path": str(path)}


def read_snapshot(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["defect_count"] = int(row["defect_count"])
    return rows


def run_report(rows: list[dict], reference_end: date,
               json_path: Path, html_path: Path) -> dict:
    import pandas as pd
    from evidently import Report
    from evidently.presets import DataDriftPreset

    reference, current = partition(rows, reference_end)
    reference_data = pd.DataFrame(reference, columns=("created_at", *FEATURES)).drop(
        columns=["created_at"]
    )
    current_data = pd.DataFrame(current, columns=("created_at", *FEATURES)).drop(
        columns=["created_at"]
    )
    snapshot = Report([DataDriftPreset()]).run(
        reference_data=reference_data, current_data=current_data
    )
    json_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot.save_json(str(json_path))
    snapshot.save_html(str(html_path))
    summary = {
        "analysis_type": "retrospective_temporal_comparison",
        "provenance_filter": "non_verifiee",
        "reference_dates": f"before {reference_end.isoformat()}",
        "current_dates": f"on_or_after {reference_end.isoformat()}",
        "reference_count": len(reference),
        "current_count": len(current),
        "features": list(FEATURES),
        "evidently_version": __import__("evidently").__version__,
        "model_quality_or_accuracy_claimed": False,
        "limitations": [
            "Retrospective, not production monitoring; rows are unverified inspection records.",
            "Small and imbalanced cohorts; drift flags are exploratory only.",
            "No ground-truth labels; this does not measure model accuracy or concept drift.",
        ],
        "report_json": str(json_path),
        "report_html": str(html_path),
    }
    json_path.with_name(json_path.stem + "-manifest.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-api", action="store_true")
    parser.add_argument("--input", type=Path, default=Path(
        "reports/evidently/inspection-cohorts-2026-12-22.csv"))
    parser.add_argument("--reference-end", type=date.fromisoformat,
                        default=date.fromisoformat("2026-12-07"))
    parser.add_argument("--json", type=Path, default=Path(
        "reports/evidently/inspection-drift-2026-12-22.json"))
    parser.add_argument("--html", type=Path, default=Path(
        "reports/evidently/inspection-drift-2026-12-22.html"))
    args = parser.parse_args()
    if args.snapshot_api:
        rows = fetch_inspections(os.getenv("API_BASE_URL", "http://127.0.0.1:8000"),
                                 os.getenv("API_KEY", "").strip())
        print(json.dumps(save_snapshot(rows, args.input), ensure_ascii=False))
        return
    print(json.dumps(run_report(read_snapshot(args.input), args.reference_end,
                                args.json, args.html), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
