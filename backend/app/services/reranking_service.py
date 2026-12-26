from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from math import isfinite
from threading import Lock
from typing import TYPE_CHECKING

import requests

from app.config import settings
from app.services.retrieval_service import RetrievedChunk

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


class RerankingServiceError(RuntimeError):
    pass


_model_cache: dict[str, CrossEncoder] = {}
_model_lock = Lock()


def _load_model(model_name: str) -> CrossEncoder:
    with _model_lock:
        if model_name not in _model_cache:
            try:
                from sentence_transformers import CrossEncoder

                _model_cache[model_name] = CrossEncoder(model_name, device="cpu")
            except (
                ImportError,
                OSError,
                RuntimeError,
                ValueError,
                requests.RequestException,
            ) as exc:
                raise RerankingServiceError(
                    f"Unable to load local reranker '{model_name}'. Check model "
                    "availability and network access for its first download."
                ) from exc
        return _model_cache[model_name]


def rerank_chunks(
    query: str,
    chunks: Sequence[RetrievedChunk],
    top_k: int = 8,
) -> list[RetrievedChunk]:
    if not query.strip():
        raise ValueError("Query must not be empty")
    if top_k < 1:
        raise ValueError("top_k must be greater than zero")
    if not chunks:
        return []

    try:
        scores = _load_model(settings.reranker_model_name).predict(
            [(query, chunk.content) for chunk in chunks],
            show_progress_bar=False,
            convert_to_numpy=True,
        )
    except RerankingServiceError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise RerankingServiceError("Local chunk reranking failed.") from exc

    if len(scores) != len(chunks) or any(
        not isfinite(float(score)) for score in scores
    ):
        raise RerankingServiceError("The reranker returned invalid scores.")

    ranked = sorted(
        enumerate(zip(chunks, scores)),
        key=lambda item: (-float(item[1][1]), item[0]),
    )
    return [
        replace(chunk, score=float(score))
        for _, (chunk, score) in ranked[:top_k]
    ]
