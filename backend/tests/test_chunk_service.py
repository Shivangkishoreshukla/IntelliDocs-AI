import pytest

from app.services.chunk_service import split_pages_into_chunks


def test_chunks_preserve_page_numbers_and_overlap() -> None:
    text = " ".join(f"word{i}" for i in range(100))

    chunks = split_pages_into_chunks(
        [(2, text), (5, "A short sentence.")], chunk_size=80, chunk_overlap=20
    )

    assert len(chunks) > 2
    assert {chunk.page_number for chunk in chunks} == {2, 5}
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert chunks[0].content[-10:] in chunks[1].content
    assert chunks[-1].content == "A short sentence."


def test_chunks_reject_invalid_overlap() -> None:
    with pytest.raises(ValueError, match="chunk_overlap"):
        split_pages_into_chunks([(1, "text")], chunk_size=10, chunk_overlap=10)
