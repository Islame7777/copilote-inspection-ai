
import os
import uuid
from pathlib import Path
from functools import lru_cache

import numpy as np
import torch
import torch.nn.functional as F

from PIL import Image
from torchvision.models import resnet18
from torchvision import transforms


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

MODEL_DIR = Path(os.getenv("PATCHCORE_MODEL_DIR", "/models"))

BACKBONE_PATH = Path(
    os.getenv(
        "PATCHCORE_BACKBONE",
        str(MODEL_DIR / "resnet18_backbone.pt")
    )
)

CORESET_PATH = Path(
    os.getenv(
        "PATCHCORE_CORESET",
        str(MODEL_DIR / "metal_nut_coreset_10000_random_seed42.pt")
    )
)

OUTPUT_DIR = Path(
    os.getenv("PATCHCORE_OUTPUT", "/data/anomaly_maps")
)

IMAGE_SIZE = 256
FEATURE_DIMENSION = 384
FEATURE_MAP_SIZE = 32

THRESHOLD = 4.3460845947265625

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

TRANSFORM = transforms.Compose([
    transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
    transforms.ToTensor(),
    transforms.Normalize(
        mean=[0.485, 0.456, 0.406],
        std=[0.229, 0.224, 0.225]
    )
])


# --------------------------------------------------
# CHARGEMENT DU MODELE ET DU CORESet
# --------------------------------------------------

@lru_cache(maxsize=1)
def load_patchcore():
    if not BACKBONE_PATH.is_file():
        raise FileNotFoundError(
            f"Backbone introuvable : {BACKBONE_PATH}"
        )

    if not CORESET_PATH.is_file():
        raise FileNotFoundError(
            f"Coreset introuvable : {CORESET_PATH}"
        )

    model = resnet18(weights=None)

    state = torch.load(
        BACKBONE_PATH,
        map_location=DEVICE,
        weights_only=True
    )

    model.load_state_dict(state)
    model.eval().to(DEVICE)

    coreset = torch.load(
        CORESET_PATH,
        map_location=DEVICE,
        weights_only=True
    )

    coreset = coreset.float()

    if coreset.ndim != 2:
        raise ValueError(
            "Le coreset doit être une matrice 2D."
        )

    if coreset.shape[1] != FEATURE_DIMENSION:
        raise ValueError(
            f"Dimension du coreset incorrecte : {coreset.shape}"
        )

    return model, coreset


# --------------------------------------------------
# EXTRACTION DES CARACTERISTIQUES
# --------------------------------------------------

def extract_features(model, image_tensor):
    features = {}

    def hook_layer2(module, inputs, output):
        features["layer2"] = output

    def hook_layer3(module, inputs, output):
        features["layer3"] = output

    h2 = model.layer2.register_forward_hook(hook_layer2)
    h3 = model.layer3.register_forward_hook(hook_layer3)

    try:
        with torch.no_grad():
            model(image_tensor)
    finally:
        h2.remove()
        h3.remove()

    layer2 = features["layer2"]
    layer3 = features["layer3"]

    layer3 = F.interpolate(
        layer3,
        size=layer2.shape[-2:],
        mode="bilinear",
        align_corners=False
    )

    combined = torch.cat(
        [layer2, layer3],
        dim=1
    )

    patches = combined.permute(
        0, 2, 3, 1
    ).reshape(-1, FEATURE_DIMENSION)

    return patches


# --------------------------------------------------
# DETECTION DES ANOMALIES
# --------------------------------------------------

def detect_anomalies(image_path):
    image_path = Path(image_path)

    if not image_path.is_file():
        raise FileNotFoundError(
            f"Image introuvable : {image_path}"
        )

    model, coreset = load_patchcore()

    try:
        image = Image.open(image_path).convert("RGB")
    except Exception as exc:
        raise ValueError(
            f"Impossible de lire l'image : {exc}"
        ) from exc

    image_tensor = TRANSFORM(image).unsqueeze(0).to(DEVICE)

    with torch.no_grad():
        patches = extract_features(
            model,
            image_tensor
        )

        distances = torch.cdist(
            patches,
            coreset,
            p=2
        )

        min_distances = distances.min(dim=1).values

        anomaly_map = min_distances.reshape(
            1, 1, FEATURE_MAP_SIZE, FEATURE_MAP_SIZE
        )

        anomaly_map = F.interpolate(
            anomaly_map,
            size=(IMAGE_SIZE, IMAGE_SIZE),
            mode="bilinear",
            align_corners=False
        )

        anomaly_map = anomaly_map.squeeze().cpu().numpy()

    image_score = float(anomaly_map.max())

    is_anomaly = image_score >= THRESHOLD

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    unique_name = (
        f"{image_path.stem}_{uuid.uuid4().hex[:8]}"
    )

    anomaly_map_path = (
        OUTPUT_DIR / f"{unique_name}_anomaly_map.png"
    )

    anomaly_array_path = (
        OUTPUT_DIR / f"{unique_name}_anomaly_map.npy"
    )

    normalized = anomaly_map - anomaly_map.min()

    if normalized.max() > 0:
        normalized = normalized / normalized.max()

    heatmap = (
        normalized * 255
    ).astype(np.uint8)

    Image.fromarray(heatmap).save(
        anomaly_map_path
    )

    np.save(
        anomaly_array_path,
        anomaly_map
    )

    return {
        "image_score": image_score,
        "threshold": THRESHOLD,
        "is_anomaly": bool(is_anomaly),
        "prediction": (
            "anomaly" if is_anomaly else "normal"
        ),
        "anomaly_map_path": str(anomaly_map_path),
        "map_min": float(anomaly_map.min()),
        "map_max": float(anomaly_map.max()),
        "map_mean": float(anomaly_map.mean())
    }
