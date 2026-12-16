
import argparse
import os
from pathlib import Path

import torch
import torch.nn.functional as F
import numpy as np
from PIL import Image
from torchvision.models import resnet18
from torchvision import transforms


MODEL_DIR = Path(os.getenv("PATCHCORE_MODEL_DIR", "/models"))
BACKBONE_PATH = Path(os.getenv(
    "PATCHCORE_BACKBONE",
    str(MODEL_DIR / "resnet18_backbone.pt")
))
CORESET_PATH = Path(os.getenv(
    "PATCHCORE_CORESET",
    str(MODEL_DIR / "metal_nut_coreset_10000_random_seed42.pt")
))
OUTPUT_DIR = Path(os.getenv("PATCHCORE_OUTPUT", "/data/anomaly_maps"))

IMAGE_SIZE = 256
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

TRANSFORM = transforms.Compose([
    transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
    transforms.ToTensor(),
    transforms.Normalize(
        mean=[0.485, 0.456, 0.406],
        std=[0.229, 0.224, 0.225]
    )
])


def load_model():
    model = resnet18(weights=None)
    state = torch.load(
        BACKBONE_PATH,
        map_location=DEVICE,
        weights_only=True
    )
    model.load_state_dict(state)
    model.eval().to(DEVICE)
    return model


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

    combined = torch.cat([layer2, layer3], dim=1)

    return combined.permute(0, 2, 3, 1).reshape(-1, 384)


def detect_anomalies(image_path):
    if not BACKBONE_PATH.is_file():
        raise FileNotFoundError(f"Backbone introuvable : {BACKBONE_PATH}")

    if not CORESET_PATH.is_file():
        raise FileNotFoundError(f"Coreset introuvable : {CORESET_PATH}")

    image_path = Path(image_path)
    if not image_path.is_file():
        raise FileNotFoundError(f"Image introuvable : {image_path}")

    model = load_model()

    coreset = torch.load(
        CORESET_PATH,
        map_location=DEVICE,
        weights_only=True
    )

    image = Image.open(image_path).convert("RGB")
    image_tensor = TRANSFORM(image).unsqueeze(0).to(DEVICE)

    with torch.no_grad():
        patches = extract_features(model, image_tensor)
        distances = torch.cdist(patches, coreset)
        min_distances = distances.min(dim=1).values

        anomaly_map = min_distances.reshape(1, 1, 32, 32)
        anomaly_map = F.interpolate(
            anomaly_map,
            size=(IMAGE_SIZE, IMAGE_SIZE),
            mode="bilinear",
            align_corners=False
        ).squeeze().cpu().numpy()

    image_score = float(anomaly_map.max())

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / f"{image_path.stem}_anomaly_map.png"

    normalized = anomaly_map - anomaly_map.min()
    if normalized.max() > 0:
        normalized /= normalized.max()

    heatmap = (normalized * 255).astype(np.uint8)
    Image.fromarray(heatmap).save(output_path)

    np.save(
        OUTPUT_DIR / f"{image_path.stem}_anomaly_map.npy",
        anomaly_map
    )

    return {
        "image_score": image_score,
        "anomaly_map_path": str(output_path),
        "map_min": float(anomaly_map.min()),
        "map_max": float(anomaly_map.max()),
        "map_mean": float(anomaly_map.mean())
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    args = parser.parse_args()

    result = detect_anomalies(args.image)

    print("\n========== PATCHCORE RESULTS ==========")
    print(f"Image score : {result['image_score']:.6f}")
    print(f"Map min : {result['map_min']:.6f}")
    print(f"Map max : {result['map_max']:.6f}")
    print(f"Map mean : {result['map_mean']:.6f}")
    print(f"Results : {result['anomaly_map_path']}")


if __name__ == "__main__":
    main()
