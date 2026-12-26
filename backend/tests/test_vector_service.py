import pytest

from app.services import vector_service
from app.services.chunk_service import TextChunk
from app.services.vector_service import (
    VectorStoreError,
    delete_document_vectors,
    get_chunk_collection,
    index_document,
)


def test_index_document_persists_vector_text_and_source_metadata(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(vector_service.settings, "chroma_persist_directory", tmp_path)
    monkeypatch.setattr(
        vector_service, "embed_texts", lambda texts: [[0.1, 0.2] for _ in texts]
    )
    chunks = [
        TextChunk(
            chunk_index=0,
            page_number=3,
            start_char=12,
            content="Relevant local content.",
        )
    ]

    count = index_document("doc-123", "guide.pdf", chunks)

    assert count == 1
    result = get_chunk_collection().get(
        ids=["doc-123:0"],
        include=["documents", "metadatas"],
    )
    assert result["documents"] == ["Relevant local content."]
    assert result["metadatas"] == [
        {
            "document_id": "doc-123",
            "filename": "guide.pdf",
            "page_number": 3,
            "chunk_index": 0,
            "start_char": 12,
            "document_status": "ready",
        }
    ]


def test_index_document_rejects_no_chunks() -> None:
    with pytest.raises(VectorStoreError, match="at least one"):
        index_document("doc-123", "guide.pdf", [])


def test_delete_document_vectors_preserves_other_documents(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(vector_service.settings, "chroma_persist_directory", tmp_path)
    collection = get_chunk_collection()
    collection.upsert(
        ids=["doc-1:0", "doc-2:0"],
        embeddings=[[0.1, 0.2], [0.2, 0.3]],
        documents=["first document", "second document"],
        metadatas=[
            {"document_id": "doc-1", "document_status": "ready"},
            {"document_id": "doc-2", "document_status": "ready"},
        ],
    )

    delete_document_vectors("doc-1")
    delete_document_vectors("missing-document")

    remaining = collection.get(include=["metadatas"])
    assert remaining["ids"] == ["doc-2:0"]
