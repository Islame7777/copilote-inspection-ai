"""Track and promote existing ONNX weights without copying them into MLflow."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

import mlflow
import onnxruntime as ort
from mlflow.tracking import MlflowClient
from mlflow.exceptions import MlflowException


def resolve_source(uri: str) -> Path:
    parsed = urlparse(uri)
    path = Path(unquote(parsed.path)) if parsed.scheme == "file" else Path(uri)
    if not path.is_file():
        raise FileNotFoundError(f"Registry source is not a local file: {uri}")
    return path


def verify_onnx(path: Path) -> dict:
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    return {"inputs": [value.name for value in session.get_inputs()],
            "outputs": [value.name for value in session.get_outputs()],
            "providers": session.get_providers()}


def client_for(uri: str) -> MlflowClient:
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    return MlflowClient(tracking_uri=uri, registry_uri=uri)


def register_candidate(model_path: Path, model_name: str, tracking_uri: str,
                       metrics: dict[str, float] | None = None,
                       dataset_version: str = "local-unversioned; no dataset copied into MLflow") -> dict:
    model_path = model_path.resolve()
    compatibility = verify_onnx(model_path)
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    client = client_for(tracking_uri)
    experiment = mlflow.set_experiment("vision-industria-model-evaluation")
    manifest = {"name": model_name, "format": "onnx", "sha256": digest,
                "source_uri": model_path.as_uri(), "compatibility": compatibility,
                "dataset_version": dataset_version}
    with mlflow.start_run(experiment_id=experiment.experiment_id,
                          run_name=f"register-{model_name}") as run:
        mlflow.log_params({"model_name": model_name, "format": "onnx",
                           "sha256": digest, "dataset_version": manifest["dataset_version"]})
        for key, value in (metrics or {}).items():
            if not math.isfinite(value):
                raise ValueError(f"Metric {key} is not finite")
            mlflow.log_metric(key, value)
        mlflow.log_dict(manifest, "model_manifest.json")
        try:
            client.get_registered_model(model_name)
        except MlflowException:
            client.create_registered_model(model_name)
        version = client.create_model_version(
            name=model_name,
            source=model_path.as_uri(),
            run_id=run.info.run_id,
            description=f"SHA-256 {digest}; verified ONNX CPU inputs/outputs.",
        )
        client.set_registered_model_alias(model_name, "candidate", version.version)
    return {"model": model_name, "version": version.version,
            "run_id": run.info.run_id, "sha256": digest,
            "source_uri": model_path.as_uri(), "compatibility": compatibility}


def promote(model_name: str, version: str, tracking_uri: str, alias: str = "champion",
            required_metrics: list[str] | None = None) -> dict:
    client = client_for(tracking_uri)
    model_version = client.get_model_version(model_name, version)
    source = resolve_source(model_version.source)
    compatibility = verify_onnx(source)
    run_metrics = client.get_run(model_version.run_id).data.metrics
    missing = [name for name in (required_metrics or []) if name not in run_metrics]
    if missing:
        raise ValueError(f"Promotion blocked; required metrics absent: {', '.join(missing)}")
    client.set_registered_model_alias(model_name, alias, version)
    return {"model": model_name, "version": str(version), "alias": alias,
            "verified_source": str(source), "compatibility": compatibility,
            "verified_metrics": {name: run_metrics[name] for name in (required_metrics or [])}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tracking-uri", default=os.getenv(
        "MLFLOW_TRACKING_URI", "sqlite:////workspace/.mlflow/mlflow.db"))
    sub = parser.add_subparsers(dest="command", required=True)
    register = sub.add_parser("register")
    register.add_argument("model_path", type=Path)
    register.add_argument("--name", default="vision-industria-yolo11-onnx")
    register.add_argument("--metric", action="append", default=[], metavar="NAME=VALUE")
    register.add_argument("--dataset-version", default="local-unversioned; no dataset copied into MLflow")
    promote_parser = sub.add_parser("promote")
    promote_parser.add_argument("--name", default="vision-industria-yolo11-onnx")
    promote_parser.add_argument("--version", required=True)
    promote_parser.add_argument("--alias", default="champion")
    promote_parser.add_argument("--require-metric", action="append", default=[])
    rollback_parser = sub.add_parser("rollback", help="restore an explicitly selected model version")
    rollback_parser.add_argument("--name", default="vision-industria-yolo11-onnx")
    rollback_parser.add_argument("--version", required=True)
    rollback_parser.add_argument("--alias", default="champion")
    args = parser.parse_args()
    if args.command == "register":
        metrics = {}
        for item in args.metric:
            key, value = item.split("=", 1)
            metrics[key] = float(value)
        result = register_candidate(args.model_path, args.name, args.tracking_uri, metrics,
                                    args.dataset_version)
    elif args.command == "promote":
        result = promote(args.name, args.version, args.tracking_uri, args.alias,
                         args.require_metric)
    else:
        result = promote(args.name, args.version, args.tracking_uri, args.alias)
        result["operation"] = "rollback to explicitly selected version"
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
