import re
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import settings
from app.services.reranking_service import rerank_chunks
from app.services.retrieval_service import RetrievedChunk, hybrid_search


@dataclass(frozen=True)
class RAGSource:
    source_id: str
    document_id: str
    filename: str
    page_number: int


@dataclass(frozen=True)
class RAGContext:
    query: str
    context_text: str
    sources: list[RAGSource]
    chunks: list[RetrievedChunk]


@dataclass(frozen=True)
class CitationValidation:
    answer: str
    valid_labels: list[str]
    invalid_labels: list[str]
    valid_sources: list[RAGSource]


def extract_citation_labels(answer: str) -> list[str]:
    labels = re.findall(r"\[S\d+\]", answer or "")
    return list(dict.fromkeys(labels))


def validate_citations(
    answer: str,
    sources: Sequence[RAGSource],
) -> CitationValidation:
    labels = extract_citation_labels(answer)
    source_by_label = {
        f"[{source.source_id}]": source
        for source in sources
    }
    valid_labels = [label for label in labels if label in source_by_label]
    invalid_labels = [label for label in labels if label not in source_by_label]

    valid_source_labels = set(valid_labels)
    valid_sources = [
        source
        for source in sources
        if f"[{source.source_id}]" in valid_source_labels
    ]

    sanitized_answer = answer
    if invalid_labels:
        invalid_label_set = set(invalid_labels)
        sanitized_answer = re.sub(
            r"[ \t]*\[S\d+\]",
            lambda match: (
                ""
                if (
                    citation_match := re.search(r"\[S\d+\]", match.group(0))
                )
                and citation_match.group(0) in invalid_label_set
                else match.group(0)
            ),
            answer,
        )

    return CitationValidation(
        answer=sanitized_answer,
        valid_labels=[label for label in valid_labels],
        invalid_labels=[label for label in invalid_labels],
        valid_sources=valid_sources,
    )


def build_context(
    query: str,
    chunks: Sequence[RetrievedChunk],
    max_context_chars: int = 12000,
) -> RAGContext:
    if not query.strip():
        raise ValueError("Query must not be empty")
    if max_context_chars <= 0:
        raise ValueError("max_context_chars must be greater than zero")

    source_ids: dict[tuple[str, int], str] = {}
    sources: list[RAGSource] = []
    included_chunks: list[RetrievedChunk] = []
    context_blocks: list[str] = []
    used_chars = 0

    for chunk in chunks:
        source_key = (chunk.document_id, chunk.page_number)
        source_id = source_ids.get(source_key)
        is_new_source = source_id is None
        if is_new_source:
            source_id = f"S{len(sources) + 1}"
        filename = re.sub(r"[\x00-\x1f\x7f]+", " ", chunk.filename).strip()
        filename = filename or "document"
        block = (
            f"[{source_id}] {filename} (page {chunk.page_number})\n"
            f"{chunk.content.strip()}"
        )
        block_size = len(block) + (2 if context_blocks else 0)
        if used_chars + block_size > max_context_chars:
            continue

        if is_new_source:
            source_ids[source_key] = source_id
            sources.append(
                RAGSource(
                    source_id=source_id,
                    document_id=chunk.document_id,
                    filename=filename,
                    page_number=chunk.page_number,
                )
            )
        included_chunks.append(chunk)
        context_blocks.append(block)
        used_chars += block_size

    return RAGContext(
        query=query.strip(),
        context_text="\n\n".join(context_blocks),
        sources=sources,
        chunks=included_chunks,
    )


def retrieve_rag_context(
    query: str,
    db: Session,
    document_ids: Sequence[str] | None = None,
) -> RAGContext:
    candidates = hybrid_search(
        query,
        db,
        document_ids=document_ids,
        top_k=settings.retrieval_candidate_count,
    )
    reranked = rerank_chunks(
        query,
        candidates,
        top_k=settings.reranked_chunk_count,
    )
    return build_context(
        query,
        reranked,
        max_context_chars=settings.rag_max_context_chars,
    )
