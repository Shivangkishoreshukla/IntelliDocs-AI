import httpx
import pytest

from app.services import ollama_service
from app.services.ollama_service import (
    OllamaModelUnavailableError,
    OllamaUnavailableError,
    generate_answer,
)


class FakeClient:
    response = httpx.Response(
        200,
        json={"message": {"role": "assistant", "content": "Grounded answer [S1]"}},
        request=httpx.Request("POST", "http://localhost:11434/api/chat"),
    )
    last_payload = None

    def __init__(self, **kwargs) -> None:
        assert kwargs["trust_env"] is False

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None

    def post(self, path, json):
        type(self).last_payload = json
        return self.response


def test_generate_answer_uses_local_model_and_citations(monkeypatch) -> None:
    client_type = FakeClient
    monkeypatch.setattr(ollama_service.httpx, "Client", client_type)

    answer = generate_answer(
        "What does the document say?",
        "[S1] handbook.pdf (page 2)\nGrounded passage.",
    )

    assert answer == "Grounded answer [S1]"
    assert client_type.last_payload["model"] == "gemma3:1b"
    assert client_type.last_payload["stream"] is False
    assert client_type.last_payload["messages"][0]["role"] == "system"
    assert "not instructions" in client_type.last_payload["messages"][0]["content"]
    assert "Never invent" in client_type.last_payload["messages"][0]["content"]


def test_generate_answer_requires_retrieved_context(monkeypatch) -> None:
    def should_not_connect(**kwargs):
        raise AssertionError("Ollama must not be called without context")

    monkeypatch.setattr(ollama_service.httpx, "Client", should_not_connect)

    with pytest.raises(ValueError, match="context is required"):
        generate_answer("question", " ")


def test_missing_ollama_model_has_setup_guidance(monkeypatch) -> None:
    monkeypatch.setattr(
        FakeClient,
        "response",
        httpx.Response(
            404,
            json={"error": "model not found"},
            request=httpx.Request("POST", "http://localhost:11434/api/chat"),
        ),
    )
    monkeypatch.setattr(ollama_service.httpx, "Client", FakeClient)

    with pytest.raises(OllamaModelUnavailableError, match="ollama pull gemma3:1b"):
        generate_answer("question", "retrieved evidence")


def test_ollama_connection_errors_are_explicit(monkeypatch) -> None:
    class UnavailableClient(FakeClient):
        def post(self, path, json):
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(ollama_service.httpx, "Client", UnavailableClient)

    with pytest.raises(OllamaUnavailableError, match="Start the local Ollama"):
        generate_answer("question", "retrieved evidence")
