from collections.abc import Sequence
from pathlib import Path
from threading import Lock

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import ChromaError

from app.config import BACKEND_DIR, settings
from app.services.chunk_service import TextChunk
from app.services.embedding_service import embed_texts


COLLECTION_NAME = "intellidocs_chunks"
BATCH_SIZE = 500


class VectorStoreError(RuntimeError):
    pass


def _resolve_persist_directory(directory: Path | str | None) -> Path:
    path = (
        Path(directory)
        if directory is not None
        else settings.chroma_persist_directory
    )
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return path


_clients: dict[str, chromadb.PersistentClient] = {}
_client_lock = Lock()


def _get_client(directory: str) -> chromadb.PersistentClient:
    with _client_lock:
        if directory not in _clients:
            try:
                Path(directory).mkdir(parents=True, exist_ok=True)
                _clients[directory] = chromadb.PersistentClient(
                    path=directory,
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
            except (ChromaError, OSError, ValueError) as exc:
                raise VectorStoreError(
                    "Could not open the local Chroma database."
                ) from exc
        return _clients[directory]


def get_chunk_collection(
    persist_directory: Path | str | None = None,
) -> chromadb.Collection:
    directory = str(_resolve_persist_directory(persist_directory))
    try:
        return _get_client(directory).get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    except (ChromaError, OSError, ValueError) as exc:
        raise VectorStoreError("Could not open the local Chroma collection.") from exc


def index_document(
    document_id: str,
    filename: str,
    chunks: Sequence[TextChunk],
) -> int:
    if not chunks:
        raise VectorStoreError("A document must contain at least one text chunk.")

    embeddings = embed_texts([chunk.content for chunk in chunks])
    try:
        collection = get_chunk_collection()
        for start in range(0, len(chunks), BATCH_SIZE):
            batch_chunks = chunks[start : start + BATCH_SIZE]
            base_metadata = [
                {
                    "document_id": document_id,
                    "filename": filename,
                    "page_number": chunk.page_number,
                    "chunk_index": chunk.chunk_index,
                    "start_char": chunk.start_char,
                }
                for chunk in batch_chunks
            ]
            collection.upsert(
                ids=[f"{document_id}:{chunk.chunk_index}" for chunk in batch_chunks],
                embeddings=embeddings[start : start + BATCH_SIZE],
                documents=[chunk.content for chunk in batch_chunks],
                metadatas=[
                    {**metadata, "document_status": "indexing"}
                    for metadata in base_metadata
                ],
            )

        for start in range(0, len(chunks), BATCH_SIZE):
            batch_chunks = chunks[start : start + BATCH_SIZE]
            collection.update(
                ids=[f"{document_id}:{chunk.chunk_index}" for chunk in batch_chunks],
                metadatas=[
                    {
                        "document_id": document_id,
                        "filename": filename,
                        "page_number": chunk.page_number,
                        "chunk_index": chunk.chunk_index,
                        "start_char": chunk.start_char,
                        "document_status": "ready",
                    }
                    for chunk in batch_chunks
                ],
            )
    except (ChromaError, OSError, ValueError) as exc:
        raise VectorStoreError(
            "Could not persist document vectors in ChromaDB."
        ) from exc

    return len(chunks)


def delete_document_vectors(document_id: str) -> None:
    try:
        get_chunk_collection().delete(where={"document_id": document_id})
    except (ChromaError, OSError, ValueError) as exc:
        raise VectorStoreError(
            "Could not remove document vectors from ChromaDB."
        ) from exc
