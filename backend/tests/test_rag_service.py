import pytest

from app.services import rag_service
from app.services.rag_service import (
    RAGSource,
    build_context,
    extract_citation_labels,
    validate_citations,
)
from app.services.retrieval_service import RetrievedChunk


def make_chunk(
    document_id: str,
    filename: str,
    page_number: int,
    content: str,
) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=document_id,
        filename=filename,
        page_number=page_number,
        chunk_index=0,
        start_char=0,
        content=content,
        score=1.0,
    )


def test_build_context_limits_size_and_deduplicates_page_citations() -> None:
    chunks = [
        make_chunk("doc-1", "report.pdf", 1, "first passage"),
        make_chunk("doc-1", "report.pdf", 1, "second passage"),
        make_chunk("doc-1", "report.pdf", 2, "x" * 100),
    ]

    context = build_context("  question  ", chunks, max_context_chars=100)

    assert context.query == "question"
    assert context.sources == [RAGSource("S1", "doc-1", "report.pdf", 1)]
    assert len(context.chunks) == 2
    assert context.context_text.count("[S1]") == 2
    assert len(context.context_text) <= 100


def test_retrieve_rag_context_runs_hybrid_retrieval_then_reranking(
    monkeypatch,
) -> None:
    chunk = make_chunk("doc-1", "report.pdf", 4, "grounded passage")
    calls = []

    def fake_hybrid_search(query, db, document_ids, top_k):
        calls.append(("hybrid", query, document_ids, top_k))
        return [chunk]

    def fake_rerank(query, candidates, top_k):
        calls.append(("rerank", query, top_k))
        return candidates

    monkeypatch.setattr(rag_service, "hybrid_search", fake_hybrid_search)
    monkeypatch.setattr(rag_service, "rerank_chunks", fake_rerank)

    result = rag_service.retrieve_rag_context(
        "question", db=None, document_ids=["doc-1"]
    )

    assert result.sources == [RAGSource("S1", "doc-1", "report.pdf", 4)]
    assert "grounded passage" in result.context_text
    assert calls[0][0:3] == ("hybrid", "question", ["doc-1"])
    assert calls[1][0:2] == ("rerank", "question")


def test_build_context_rejects_empty_query() -> None:
    with pytest.raises(ValueError, match="Query must not be empty"):
        build_context(" ", [])


def test_build_context_returns_no_sources_when_retrieval_is_empty() -> None:
    context = build_context("question", [])

    assert context.context_text == ""
    assert context.sources == []


def test_extract_citation_labels_preserves_first_seen_order() -> None:
    assert extract_citation_labels(
        "The answer uses [S2], then [S1], and repeats [S2]."
    ) == ["[S2]", "[S1]"]


def test_validate_citations_keeps_valid_metadata() -> None:
    sources = [
        RAGSource("S1", "doc-1", "report.pdf", 4),
        RAGSource("S2", "doc-2", "appendix.pdf", 7),
    ]

    result = validate_citations("The result is [S1].", sources)

    assert result.answer == "The result is [S1]."
    assert result.valid_labels == ["[S1]"]
    assert result.invalid_labels == []
    assert result.valid_sources == [sources[0]]


def test_validate_citations_removes_unknown_labels_from_mixed_answer() -> None:
    sources = [RAGSource("S1", "doc-1", "report.pdf", 4)]

    result = validate_citations(
        "Use [S1] for support, but not [S99] or [S123].",
        sources,
    )

    assert result.answer == "Use [S1] for support, but not or."
    assert result.valid_labels == ["[S1]"]
    assert result.invalid_labels == ["[S99]", "[S123]"]
    assert result.valid_sources == [sources[0]]


def test_validate_citations_no_citations_returns_no_presented_sources() -> None:
    sources = [RAGSource("S1", "doc-1", "report.pdf", 4)]

    result = validate_citations("This answer has no source label.", sources)

    assert result.answer == "This answer has no source label."
    assert result.valid_labels == []
    assert result.invalid_labels == []
    assert result.valid_sources == []


def test_validate_citations_only_unknown_labels() -> None:
    sources = [RAGSource("S1", "doc-1", "report.pdf", 4)]

    result = validate_citations("Unsupported claim [S8].", sources)

    assert result.answer == "Unsupported claim."
    assert result.valid_labels == []
    assert result.invalid_labels == ["[S8]"]
    assert result.valid_sources == []


def test_validate_citations_empty_sources_removes_all_labels() -> None:
    result = validate_citations("No evidence [S1] [S2].", [])

    assert result.answer == "No evidence."
    assert result.valid_labels == []
    assert result.invalid_labels == ["[S1]", "[S2]"]
    assert result.valid_sources == []
