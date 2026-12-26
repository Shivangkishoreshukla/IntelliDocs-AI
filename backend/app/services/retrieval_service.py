import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace

from chromadb.errors import ChromaError
from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Document, DocumentChunk
from app.services.embedding_service import embed_texts
from app.services.vector_service import VectorStoreError, get_chunk_collection


RRF_CONSTANT = 60
MAX_QUERY_LENGTH = 2000
MAX_TOP_K = 100


@dataclass(frozen=True)
class RetrievedChunk:
    document_id: str
    filename: str
    page_number: int
    chunk_index: int
    start_char: int
    content: str
    score: float

    @property
    def id(self) -> str:
        return f"{self.document_id}:{self.chunk_index}"


def _validate_query(query: str, top_k: int) -> tuple[str, list[str]]:
    normalized_query = query.strip()
    if not normalized_query:
        raise ValueError("Query must not be empty")
    if len(normalized_query) > MAX_QUERY_LENGTH:
        raise ValueError(f"Query must be {MAX_QUERY_LENGTH} characters or fewer")
    if top_k < 1 or top_k > MAX_TOP_K:
        raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}")

    tokens = re.findall(r"\w+", normalized_query.casefold(), flags=re.UNICODE)
    if not tokens:
        raise ValueError("Query must contain at least one searchable term")
    return normalized_query, tokens


def _load_eligible_chunks(
    db: Session,
    document_ids: Sequence[str] | None,
) -> list[RetrievedChunk]:
    if document_ids is not None and not document_ids:
        return []

    statement = (
        select(DocumentChunk, Document.filename)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.status == "ready")
    )
    if document_ids is not None:
        statement = statement.where(Document.id.in_(set(document_ids)))

    rows = db.execute(statement).all()
    return [
        RetrievedChunk(
            document_id=chunk.document_id,
            filename=filename,
            page_number=chunk.page_number,
            chunk_index=chunk.chunk_index,
            start_char=chunk.start_char,
            content=chunk.content,
            score=0.0,
        )
        for chunk, filename in rows
    ]


def _vector_where(document_ids: Sequence[str] | None) -> dict[str, object]:
    ready_filter: dict[str, object] = {"document_status": "ready"}
    if document_ids is None:
        return ready_filter
    return {
        "$and": [
            ready_filter,
            {"document_id": {"$in": list(set(document_ids))}},
        ]
    }


def _semantic_ranked(
    query: str,
    eligible_chunks: Sequence[RetrievedChunk],
    document_ids: Sequence[str] | None,
    limit: int,
) -> list[RetrievedChunk]:
    if not eligible_chunks:
        return []

    query_embedding = embed_texts([query])[0]
    chunks_by_id = {chunk.id: chunk for chunk in eligible_chunks}
    try:
        results = get_chunk_collection().query(
            query_embeddings=[query_embedding],
            n_results=min(limit, len(eligible_chunks)),
            where=_vector_where(document_ids),
            include=["distances"],
        )
    except VectorStoreError:
        raise
    except (ChromaError, OSError, ValueError) as exc:
        raise VectorStoreError("The local vector search request was invalid.") from exc

    ranked: list[RetrievedChunk] = []
    ids = results["ids"][0]
    distances = results["distances"][0] if results["distances"] else []
    for vector_id, distance in zip(ids, distances):
        chunk = chunks_by_id.get(vector_id)
        if chunk is not None:
            ranked.append(replace(chunk, score=1.0 - float(distance)))
    return ranked


def semantic_search(
    query: str,
    db: Session,
    document_ids: Sequence[str] | None = None,
    top_k: int = 10,
) -> list[RetrievedChunk]:
    normalized_query, _ = _validate_query(query, top_k)
    eligible_chunks = _load_eligible_chunks(db, document_ids)
    return _semantic_ranked(
        normalized_query,
        eligible_chunks,
        document_ids,
        top_k,
    )


def _bm25_ranked(
    query_tokens: Sequence[str],
    eligible_chunks: Sequence[RetrievedChunk],
    limit: int,
) -> list[RetrievedChunk]:
    if not eligible_chunks:
        return []

    tokenized_corpus = [
        re.findall(r"\w+", chunk.content.casefold(), flags=re.UNICODE)
        for chunk in eligible_chunks
    ]
    if not any(tokenized_corpus):
        return []

    query_term_set = set(query_tokens)
    matching_indices = [
        index
        for index, terms in enumerate(tokenized_corpus)
        if query_term_set.intersection(terms)
    ]
    if not matching_indices:
        return []

    bm25 = BM25Okapi(tokenized_corpus)
    scores = bm25.get_scores(query_tokens)
    ranked_indices = sorted(
        matching_indices,
        key=lambda index: (
            -float(scores[index]),
            eligible_chunks[index].document_id,
            eligible_chunks[index].chunk_index,
        ),
    )[:limit]
    return [
        replace(eligible_chunks[index], score=float(scores[index]))
        for index in ranked_indices
    ]


def hybrid_search(
    query: str,
    db: Session,
    document_ids: Sequence[str] | None = None,
    top_k: int = 10,
) -> list[RetrievedChunk]:
    normalized_query, query_tokens = _validate_query(query, top_k)
    eligible_chunks = _load_eligible_chunks(db, document_ids)
    if not eligible_chunks:
        return []

    candidate_limit = min(top_k * 3, len(eligible_chunks))
    semantic_results = _semantic_ranked(
        normalized_query,
        eligible_chunks,
        document_ids,
        candidate_limit,
    )
    bm25_results = _bm25_ranked(query_tokens, eligible_chunks, candidate_limit)

    scores: defaultdict[str, float] = defaultdict(float)
    chunks_by_id = {chunk.id: chunk for chunk in eligible_chunks}
    for ranked_results in (semantic_results, bm25_results):
        for rank, chunk in enumerate(ranked_results, start=1):
            scores[chunk.id] += 1.0 / (RRF_CONSTANT + rank)

    fused_results = [
        replace(chunks_by_id[chunk_id], score=score)
        for chunk_id, score in scores.items()
    ]
    fused_results.sort(
        key=lambda chunk: (-chunk.score, chunk.document_id, chunk.chunk_index)
    )
    return fused_results[:top_k]
