"""Isolated PatchCore memories trained from operator-approved normal photos."""
import json
import io
import re
import shutil
import tempfile
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torchvision.models import resnet18

from . import patchcore


OBJECT_ROOT = Path("/data/patchcore/objects")
STAGING_ROOT = Path("/data/patchcore/staging")


def object_id_for(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")[:40]
    if not slug:
        raise ValueError("Le nom de la pièce doit contenir des lettres ou des chiffres.")
    return slug


def image_quality(payload: bytes) -> dict:
    import cv2
    array = np.frombuffer(payload, dtype=np.uint8)
    frame = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if frame is None or frame.shape[0] < 160 or frame.shape[1] < 160:
        return {"accepted": False, "reason": "Image illisible ou trop petite."}
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    focus = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    reasons = []
    if focus < 60:
        reasons.append("image potentiellement floue")
    if brightness < 42:
        reasons.append("image trop sombre")
    if brightness > 222:
        reasons.append("image surexposée")
    return {"accepted": not reasons, "reason": ", ".join(reasons) if reasons else None,
            "focus_score": round(focus, 2), "brightness": round(brightness, 2),
            "width": int(frame.shape[1]), "height": int(frame.shape[0])}


@lru_cache(maxsize=1)
def _backbone():
    if not patchcore.BACKBONE_PATH.is_file():
        raise FileNotFoundError(f"Backbone PatchCore absent : {patchcore.BACKBONE_PATH}")
    model = resnet18(weights=None)
    weights = torch.load(patchcore.BACKBONE_PATH, map_location=patchcore.DEVICE, weights_only=True)
    model.load_state_dict(weights)
    model.eval().to(patchcore.DEVICE)
    return model


def _features(model, image_path: Path) -> torch.Tensor:
    image = Image.open(image_path).convert("RGB")
    tensor = patchcore.TRANSFORM(image).unsqueeze(0).to(patchcore.DEVICE)
    return patchcore.extract_features(model, tensor).float()


def _anomaly_map(model, coreset: torch.Tensor, image_path: Path) -> np.ndarray:
    patches = _features(model, image_path)
    nearest = torch.cdist(patches.unsqueeze(0), coreset.unsqueeze(0), p=2).amin(dim=2)
    spatial = nearest.reshape(1, 1, patchcore.FEATURE_MAP_SIZE, patchcore.FEATURE_MAP_SIZE)
    return F.interpolate(spatial, size=(patchcore.IMAGE_SIZE, patchcore.IMAGE_SIZE),
                         mode="bilinear", align_corners=False).squeeze().cpu().numpy()


def train_object(name: str, object_id: str, image_paths: list[str], stage_dir: str) -> dict:
    if not 1 <= len(image_paths) <= 20:
        raise ValueError("L’apprentissage requiert entre 1 et 20 photos acceptées.")
    stage = Path(stage_dir)
    final = OBJECT_ROOT / object_id
    if final.exists():
        raise FileExistsError("Cette mémoire PatchCore existe déjà; elle ne sera pas remplacée.")
    model = _backbone()
    per_photo = []
    photo_features = []
    for path in image_paths:
        features = _features(model, Path(path))
        grid = features.reshape(patchcore.FEATURE_MAP_SIZE, patchcore.FEATURE_MAP_SIZE, -1)
        sampled = grid[::4, ::4].reshape(-1, patchcore.FEATURE_DIMENSION).detach().cpu()
        per_photo.append(sampled)
        photo_features.append(sampled)
    memory = torch.cat(per_photo, dim=0).contiguous()
    calibration_scores = []
    if len(photo_features) > 1:
        for index, features in enumerate(photo_features):
            other_memory = torch.cat(photo_features[:index] + photo_features[index + 1:], dim=0)
            distances = torch.cdist(features.to(patchcore.DEVICE).unsqueeze(0),
                                    other_memory.to(patchcore.DEVICE).unsqueeze(0), p=2)
            calibration_scores.append(float(distances.amin(dim=2).amax().cpu()))
        threshold_method = "leave_one_photo_out_max_patch_distance"
    else:
        distances = torch.cdist(memory, memory, p=2)
        distances.fill_diagonal_(float("inf"))
        calibration_scores.append(float(distances.amin(dim=1).amax()))
        threshold_method = "leave_one_patch_out_max_neighbor_distance_single_photo"
    threshold = max(calibration_scores) + 1e-6

    stage.mkdir(parents=True, exist_ok=True)
    model_path = stage / "coreset.pt"
    torch.save(memory, model_path)
    for index, path in enumerate(image_paths):
        target_dir = stage / "memory"
        target_dir.mkdir(exist_ok=True)
        target = target_dir / f"photo-{index + 1:02d}{Path(path).suffix.lower()}"
        if not target.exists():
            import shutil
            shutil.copy2(path, target)
    manifest = {"name": name.strip(), "object_id": object_id, "model": "PatchCore ResNet18",
                "memory_photos": len(image_paths), "calibration_photos": 0,
                "threshold_method": threshold_method, "patches": int(memory.shape[0]),
                "threshold": threshold, "calibration_scores": calibration_scores,
                "score_kind": "raw_patch_distance_max", "status": "ready"}
    (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    final.parent.mkdir(parents=True, exist_ok=True)
    final.mkdir(exist_ok=False)
    import shutil
    for item in stage.iterdir():
        destination = final / item.name
        if item.is_dir():
            shutil.copytree(item, destination, dirs_exist_ok=False)
        else:
            shutil.copy2(item, destination)
    return manifest


def list_objects() -> list[dict]:
    rows = []
    if not OBJECT_ROOT.is_dir():
        return rows
    for manifest_path in OBJECT_ROOT.glob("*/manifest.json"):
        try:
            row = json.loads(manifest_path.read_text(encoding="utf-8"))
            if row.get("status") == "ready" and (manifest_path.parent / "coreset.pt").is_file():
                rows.append(row)
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(rows, key=lambda row: row.get("name", "").casefold())


def delete_object_memory(object_id: str) -> bool:
    if not re.fullmatch(r"[a-z0-9-]{1,50}", object_id):
        raise ValueError("Identifiant de mémoire invalide.")
    root = OBJECT_ROOT.resolve()
    target = root / object_id
    if target.is_symlink():
        raise ValueError("La mémoire ne peut pas être un lien symbolique.")
    try:
        target.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError("La mémoire doit rester dans le dossier PatchCore.") from exc
    if not target.is_dir() or not (target / "manifest.json").is_file():
        return False
    shutil.rmtree(target)
    return True


def inspect_object(image_bytes: bytes, object_id: str, output_dir: str) -> dict:
    if not re.fullmatch(r"[a-z0-9-]{1,50}", object_id):
        raise ValueError("Identifiant d’objet invalide.")
    object_dir = OBJECT_ROOT / object_id
    manifest_path = object_dir / "manifest.json"
    coreset_path = object_dir / "coreset.pt"
    if not manifest_path.is_file() or not coreset_path.is_file():
        raise FileNotFoundError("Mémoire PatchCore de cette pièce introuvable.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with tempfile.NamedTemporaryFile(suffix=".jpg") as temporary:
        temporary.write(image_bytes)
        temporary.flush()
        model = _backbone()
        coreset = torch.load(coreset_path, map_location=patchcore.DEVICE, weights_only=True).float()
        anomaly = _anomaly_map(model, coreset, Path(temporary.name))
        score = float(anomaly.max())
        normalized = anomaly - anomaly.min()
        if normalized.max() > 0:
            normalized = normalized / normalized.max()
        heatmap = (normalized * 255).astype(np.uint8)
        heatmap_stream = io.BytesIO()
        Image.fromarray(heatmap).save(heatmap_stream, format="PNG")
        return {"object_id": object_id, "object_name": manifest["name"], "score": score,
                "threshold": float(manifest["threshold"]),
                "verdict": "anomaly" if score >= float(manifest["threshold"]) else "normal",
                "heatmap_png": heatmap_stream.getvalue()}
