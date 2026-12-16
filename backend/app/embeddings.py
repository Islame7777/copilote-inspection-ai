"""Embeddings français locaux. Le chargement ne déclenche aucun téléchargement."""
import os
from functools import lru_cache
from pathlib import Path

import numpy as np


EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL", "paraphrase-multilingual-MiniLM-L12-v2"
)
EMBEDDING_DIR = Path(os.getenv("EMBEDDING_DIR", "/data/models/embeddings"))
EMBEDDING_DEVICE = os.getenv("EMBEDDING_DEVICE", "cpu")


class EmbeddingIndisponible(RuntimeError):
    """Le paquet ou le modèle d'embeddings local est absent ou inutilisable."""


def _model_path() -> Path:
    path = EMBEDDING_DIR / EMBEDDING_MODEL
    if not path.is_dir():
        raise EmbeddingIndisponible(
            f"Modèle d'embeddings local absent : {path}. "
            "Installez explicitement le modèle avant d'importer des documents."
        )
    required = ("modules.json", "config.json", "tokenizer.json")
    missing = [name for name in required if not (path / name).is_file()]
    weights = any((path / name).is_file() for name in ("model.safetensors", "pytorch_model.bin"))
    if missing or not weights:
        raise EmbeddingIndisponible(
            f"Bundle d'embeddings incomplet dans {path}; fichiers absents : "
            f"{', '.join(missing + ([] if weights else ['poids du modèle']))}."
        )
    return path


@lru_cache(maxsize=1)
def _load_model():
    path = _model_path()
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise EmbeddingIndisponible(
            "sentence-transformers n'est pas installé dans le backend."
        ) from exc
    try:
        return SentenceTransformer(str(path), device=EMBEDDING_DEVICE)
    except Exception as exc:
        raise EmbeddingIndisponible(f"Impossible de charger le modèle local : {exc}") from exc


def encoder(textes: list[str]) -> list[list[float]]:
    if not textes:
        return []
    model = _load_model()
    try:
        vecteurs = model.encode(
            textes,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
            batch_size=16,
        )
    except Exception as exc:
        raise EmbeddingIndisponible(f"Échec de vectorisation locale : {exc}") from exc
    return np.asarray(vecteurs, dtype=np.float32).tolist()
