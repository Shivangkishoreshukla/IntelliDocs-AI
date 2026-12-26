import pytest

from app.services import reranking_service
from app.services.retrieval_service import RetrievedChunk


class FakeCrossEncoder:
    def predict(self, pairs, **kwargs):
        assert kwargs["show_progress_bar"] is False
        return [0.1, 0.9][: len(pairs)]


def test_rerank_chunks_sorts_by_cross_encoder_score(monkeypatch) -> None:
    monkeypatch.setattr(
        reranking_service, "_load_model", lambda model_name: FakeCrossEncoder()
    )
    chunks = [
        RetrievedChunk("doc-a", "a.pdf", 1, 0, 0, "low relevance", 0.9),
        RetrievedChunk("doc-b", "b.pdf", 3, 1, 10, "high relevance", 0.1),
    ]

    reranked = reranking_service.rerank_chunks("query", chunks, top_k=1)

    assert len(reranked) == 1
    assert reranked[0].document_id == "doc-b"
    assert reranked[0].score == 0.9


def test_rerank_chunks_validates_query() -> None:
    with pytest.raises(ValueError, match="Query must not be empty"):
        reranking_service.rerank_chunks(" ", [])
