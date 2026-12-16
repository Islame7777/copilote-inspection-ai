
import json
import random
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch.utils.data import Dataset, DataLoader
from torchvision.models import resnet18, ResNet18_Weights
from torchvision import transforms


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_ROOT = PROJECT_ROOT / "data" / "raw" / "mvtec-ad" / "metal_nut"

TRAIN_DIR = DATASET_ROOT / "train" / "good"
MODEL_DIR = Path(__file__).resolve().parent / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

BACKBONE_PATH = MODEL_DIR / "resnet18_backbone.pt"
CORESET_PATH = MODEL_DIR / "metal_nut_coreset_10000_random_seed42.pt"
CONFIG_PATH = MODEL_DIR / "patchcore_config.json"

IMAGE_SIZE = 256
BATCH_SIZE = 16
CORESET_SIZE = 10_000
SEED = 42

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


class NormalImageDataset(Dataset):
    def __init__(self, paths):
        self.paths = paths
        self.transform = transforms.Compose([
            transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225]
            )
        ])

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, index):
        image = Image.open(self.paths[index]).convert("RGB")
        return self.transform(image)


def main():
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)

    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(SEED)

    if not TRAIN_DIR.exists():
        raise FileNotFoundError(f"Dossier introuvable : {TRAIN_DIR}")

    extensions = {".png", ".jpg", ".jpeg", ".bmp"}
    image_paths = sorted(
        p for p in TRAIN_DIR.iterdir()
        if p.suffix.lower() in extensions
    )

    if not image_paths:
        raise RuntimeError("Aucune image normale trouvée.")

    print(f"Device : {DEVICE}")
    print(f"Images normales : {len(image_paths)}")

    dataset = NormalImageDataset(image_paths)
    loader = DataLoader(
        dataset,
        batch_size=BATCH_SIZE,
        shuffle=False,
        num_workers=0
    )

    backbone = resnet18(weights=ResNet18_Weights.DEFAULT)
    backbone.eval().to(DEVICE)
    torch.save(backbone.state_dict(), BACKBONE_PATH)

    features = {}

    def hook_layer2(module, inputs, output):
        features["layer2"] = output

    def hook_layer3(module, inputs, output):
        features["layer3"] = output

    h2 = backbone.layer2.register_forward_hook(hook_layer2)
    h3 = backbone.layer3.register_forward_hook(hook_layer3)

    memory_batches = []

    with torch.no_grad():
        for i, images in enumerate(loader):
            images = images.to(DEVICE)
            backbone(images)

            layer2 = features["layer2"]
            layer3 = F.interpolate(
                features["layer3"],
                size=layer2.shape[-2:],
                mode="bilinear",
                align_corners=False
            )

            combined = torch.cat([layer2, layer3], dim=1)
            patches = combined.permute(0, 2, 3, 1).reshape(-1, 384)

            memory_batches.append(patches.cpu().contiguous())
            print(f"Batch {i + 1}/{len(loader)} terminé")

    h2.remove()
    h3.remove()

    memory_bank = torch.cat(memory_batches, dim=0)

    if memory_bank.shape[0] < CORESET_SIZE:
        raise RuntimeError("Memory bank insuffisant pour créer le coreset.")

    torch.manual_seed(SEED)
    indices = torch.randperm(memory_bank.shape[0])[:CORESET_SIZE]
    coreset = memory_bank[indices].contiguous()

    torch.save(coreset, CORESET_PATH)

    config = {
        "dataset": "MVTec AD - metal_nut",
        "backbone": "ResNet18 ImageNet pretrained",
        "layers": ["layer2", "layer3"],
        "input_size": IMAGE_SIZE,
        "feature_dimension": 384,
        "feature_map_size": [32, 32],
        "coreset_method": "Random sampling",
        "coreset_size": CORESET_SIZE,
        "seed": SEED,
        "normal_training_images": len(image_paths),
        "memory_bank_patches": int(memory_bank.shape[0]),
        "image_score": "maximum anomaly map value",
        "anomaly_map_smoothing": None,
        "distance": "Euclidean distance"
    }

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

    print("\nEntraînement terminé.")
    print(f"Memory bank : {tuple(memory_bank.shape)}")
    print(f"Coreset : {tuple(coreset.shape)}")
    print(f"Modèles et configuration : {MODEL_DIR}")


if __name__ == "__main__":
    main()
