import pytest

from app.services import embedding_service


class FakeVectors:
    def tolist(self) -> list[list[float]]:
        return [[0.6, 0.8]]


class FakeModel:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def encode(self, texts: list[str], **kwargs: object) -> FakeVectors:
        self.calls.append((texts, kwargs))
        return FakeVectors()


def test_embed_texts_uses_cached_local_model(monkeypatch) -> None:
    model = FakeModel()
    embedding_service._model_cache.clear()
    monkeypatch.setattr(
        embedding_service.settings, "embedding_model_name", "local-test-model"
    )
    monkeypatch.setitem(embedding_service._model_cache, "local-test-model", model)

    vectors = embedding_service.embed_texts(["a document chunk"])

    assert vectors == [[0.6, 0.8]]
    assert model.calls[0][0] == ["a document chunk"]
    assert model.calls[0][1]["normalize_embeddings"] is True


def test_embed_texts_rejects_blank_input() -> None:
    with pytest.raises(ValueError, match="empty text"):
        embedding_service.embed_texts([""])
