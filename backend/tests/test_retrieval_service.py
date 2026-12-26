import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.database import Base
from app.database.models import Document, DocumentChunk
from app.services import retrieval_service, vector_service
from app.services.chunk_service import TextChunk
from app.services.retrieval_service import hybrid_search, semantic_search
from app.services.vector_service import index_document


@pytest.fixture
def retrieval_session(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = Session(engine)
    monkeypatch.setattr(vector_service.settings, "chroma_persist_directory", tmp_path)

    def fake_embeddings(texts):
        return [
            [1.0, 0.0] if "blue" in text.casefold() else [0.0, 1.0]
            for text in texts
        ]

    monkeypatch.setattr(vector_service, "embed_texts", fake_embeddings)
    monkeypatch.setattr(retrieval_service, "embed_texts", fake_embeddings)

    blue_document = Document(
        id="doc-blue",
        filename="blue.pdf",
        stored_filename="blue-safe-name.pdf",
        sha256="a" * 64,
        status="ready",
        chunks=[
            DocumentChunk(
                chunk_index=0,
                page_number=4,
                start_char=0,
                content="Blue whales swim in the ocean.",
            )
        ],
    )
    forest_document = Document(
        id="doc-forest",
        filename="forest.pdf",
        stored_filename="forest-safe-name.pdf",
        sha256="b" * 64,
        status="ready",
        chunks=[
            DocumentChunk(
                chunk_index=0,
                page_number=2,
                start_char=10,
                content="Forest birds live among trees.",
            )
        ],
    )
    db.add_all([blue_document, forest_document])
    db.commit()

    index_document(
        blue_document.id,
        blue_document.filename,
        [TextChunk(0, 4, 0, "Blue whales swim in the ocean.")],
    )
    index_document(
        forest_document.id,
        forest_document.filename,
        [TextChunk(0, 2, 10, "Forest birds live among trees.")],
    )

    yield db
    db.close()
    engine.dispose()


def test_semantic_search_returns_document_and_page_metadata(retrieval_session) -> None:
    results = semantic_search("blue whale", retrieval_session, top_k=2)

    assert results
    assert results[0].document_id == "doc-blue"
    assert results[0].filename == "blue.pdf"
    assert results[0].page_number == 4


def test_hybrid_search_respects_document_filter(retrieval_session) -> None:
    results = hybrid_search(
        "blue whale",
        retrieval_session,
        document_ids=["doc-forest"],
        top_k=5,
    )

    assert results
    assert {result.document_id for result in results} == {"doc-forest"}


def test_hybrid_search_fuses_keyword_match_with_vector_ranking(retrieval_session) -> None:
    results = hybrid_search("ocean", retrieval_session, top_k=2)

    assert results[0].document_id == "doc-blue"


def test_retrieval_rejects_empty_query_and_empty_filter(retrieval_session) -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        hybrid_search("  ", retrieval_session)

    assert hybrid_search("blue", retrieval_session, document_ids=[]) == []


def test_hybrid_search_excludes_deleting_document_even_if_vector_is_ready(
    retrieval_session,
) -> None:
    document = retrieval_session.get(Document, "doc-blue")
    assert document is not None
    document.status = "deleting"
    retrieval_session.commit()

    results = hybrid_search("blue whale", retrieval_session, top_k=5)

    assert results == []
