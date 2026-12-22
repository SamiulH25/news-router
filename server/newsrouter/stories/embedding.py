"""Sentence embeddings from a small English model that runs locally on the CPU."""

import threading
from collections.abc import Sequence
from functools import cache

import numpy as np

from newsrouter.config import settings

MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384

_lock = threading.Lock()


@cache
def _model():
    from fastembed import TextEmbedding  # slow to import, and the API never needs it

    return TextEmbedding(MODEL, cache_dir=settings.model_dir, threads=settings.embed_threads)


def load() -> None:
    """Fetch the model on first use (about 70 MB) and bring it into memory."""
    with _lock:
        _model()


def embed(texts: Sequence[str]) -> np.ndarray:
    """One unit-length row per text."""
    with _lock:
        rows = np.array(list(_model().embed(list(texts), batch_size=32)), dtype=np.float32)
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)
