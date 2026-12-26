from collections.abc import Sequence
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    page_number: int
    start_char: int
    content: str


def split_pages_into_chunks(
    pages: Sequence[tuple[int, str]],
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
) -> list[TextChunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError(
            "chunk_overlap must be non-negative and smaller than chunk_size"
        )

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        add_start_index=True,
    )
    chunks: list[TextChunk] = []

    for page_number, text in pages:
        if not text.strip():
            continue
        for split_document in splitter.create_documents([text]):
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    page_number=page_number,
                    start_char=int(split_document.metadata["start_index"]),
                    content=split_document.page_content,
                )
            )

    return chunks
