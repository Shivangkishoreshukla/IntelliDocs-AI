from __future__ import annotations

from collections.abc import Sequence
from math import isfinite
from threading import Lock
from typing import TYPE_CHECKING

import requests

from app.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


class EmbeddingServiceError(RuntimeError):
    pass


_model_cache: dict[str, SentenceTransformer] = {}
_model_lock = Lock()


def _load_model(model_name: str) -> SentenceTransformer:
    with _model_lock:
        if model_name not in _model_cache:
            try:
                from sentence_transformers import SentenceTransformer

                _model_cache[model_name] = SentenceTransformer(model_name, device="cpu")
            except (
                ImportError,
                OSError,
                RuntimeError,
                ValueError,
                requests.RequestException,
            ) as exc:
                raise EmbeddingServiceError(
                    f"Unable to load embedding model '{model_name}'. Check local "
                    "model availability and network access for its first download."
                ) from exc
        return _model_cache[model_name]


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    if not texts:
        return []
    if any(not text.strip() for text in texts):
        raise ValueError("Embedding input must not contain empty text")

    try:
        vectors = _load_model(settings.embedding_model_name).encode(
            list(texts),
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
    except EmbeddingServiceError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise EmbeddingServiceError("Local embedding generation failed.") from exc

    results = vectors.tolist()
    if len(results) != len(texts) or any(
        not vector or not all(isfinite(value) for value in vector)
        for vector in results
    ):
        raise EmbeddingServiceError("The embedding model returned invalid vectors.")

    return results
