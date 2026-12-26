import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.database import Base, get_db
from app.main import app
from app.routes import chat as chat_route
from app.services.rag_service import RAGContext, RAGSource


@pytest.fixture
def chat_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client, test_session
    client.close()
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def test_chat_answers_with_sources_and_persists_history(
    chat_client, monkeypatch
) -> None:
    client, _ = chat_client
    context = RAGContext(
        query="What is covered?",
        context_text="[S1] policy.pdf (page 3)\nCoverage details.",
        sources=[RAGSource("S1", "doc-1", "policy.pdf", 3)],
        chunks=[],
    )
    monkeypatch.setattr(chat_route, "retrieve_rag_context", lambda *args, **kwargs: context)

    def fake_generate_answer(query, context_text):
        return "Coverage is described in the policy [S1]."

    monkeypatch.setattr(chat_route, "generate_answer", fake_generate_answer)
    first = client.post(
        "/api/chat",
        json={"message": "What is covered?", "document_ids": ["doc-1"]},
    )

    assert first.status_code == 200
    first_body = first.json()
    chat_id = first_body["chat_session_id"]
    assert first_body["answer"].endswith("[S1].")
    assert first_body["sources"] == [
        {
            "source_id": "S1",
            "document_id": "doc-1",
            "filename": "policy.pdf",
            "page_number": 3,
        }
    ]

    second = client.post(
        "/api/chat",
        json={"message": "Can you clarify?", "chat_session_id": chat_id},
    )
    assert second.status_code == 200

    history = client.get(f"/api/chats/{chat_id}")
    assert history.status_code == 200
    assert [item["role"] for item in history.json()["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert history.json()["messages"][1]["sources"] == first_body["sources"]
    assert history.json()["messages"][0]["sources"] == []
    assert client.get("/api/chats").json()[0]["id"] == chat_id


def test_chat_does_not_call_ollama_without_retrieved_context(
    chat_client, monkeypatch
) -> None:
    client, _ = chat_client
    monkeypatch.setattr(
        chat_route,
        "retrieve_rag_context",
        lambda *args, **kwargs: RAGContext(
            query="unknown",
            context_text="",
            sources=[],
            chunks=[],
        ),
    )

    def should_not_generate(*args, **kwargs):
        raise AssertionError("Ollama must not run without retrieved context")

    monkeypatch.setattr(chat_route, "generate_answer", should_not_generate)
    response = client.post("/api/chat", json={"message": "Unknown question?"})

    assert response.status_code == 200
    assert response.json()["answer"] == chat_route.NO_CONTEXT_ANSWER
    assert response.json()["sources"] == []


def test_chat_rejects_unknown_session_and_blank_message(chat_client) -> None:
    client, _ = chat_client

    unknown_session = client.post(
        "/api/chat",
        json={"message": "question", "chat_session_id": "missing"},
    )
    blank_message = client.post("/api/chat", json={"message": "   "})

    assert unknown_session.status_code == 404
    assert blank_message.status_code == 422


def test_chat_reports_valid_citations_and_preserves_valid_sources(
    chat_client, monkeypatch
) -> None:
    client, _ = chat_client
    context = RAGContext(
        query="What is covered?",
        context_text="[S1] policy.pdf (page 3)\nCoverage details.",
        sources=[RAGSource("S1", "doc-1", "policy.pdf", 3)],
        chunks=[],
    )
    monkeypatch.setattr(chat_route, "retrieve_rag_context", lambda *args, **kwargs: context)
    monkeypatch.setattr(
        chat_route,
        "generate_answer",
        lambda query, context_text: "Coverage is described [S1].",
    )

    response = client.post(
        "/api/chat",
        json={"message": "What is covered?", "document_ids": ["doc-1"]},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "Coverage is described [S1]."
    assert response.json()["valid_citation_labels"] == ["[S1]"]
    assert response.json()["invalid_citation_labels"] == []
    assert response.json()["sources"][0]["page_number"] == 3


def test_chat_removes_unknown_citations_and_only_returns_valid_sources(
    chat_client, monkeypatch
) -> None:
    client, _ = chat_client
    context = RAGContext(
        query="What is covered?",
        context_text="[S1] policy.pdf (page 3)\nCoverage details.",
        sources=[RAGSource("S1", "doc-1", "policy.pdf", 3)],
        chunks=[],
    )
    monkeypatch.setattr(chat_route, "retrieve_rag_context", lambda *args, **kwargs: context)
    monkeypatch.setattr(
        chat_route,
        "generate_answer",
        lambda query, context_text: "Supported in [S1], invented in [S99].",
    )

    response = client.post("/api/chat", json={"message": "What is covered?"})

    assert response.status_code == 200
    assert response.json()["answer"] == "Supported in [S1], invented in."
    assert response.json()["valid_citation_labels"] == ["[S1]"]
    assert response.json()["invalid_citation_labels"] == ["[S99]"]
    assert [source["source_id"] for source in response.json()["sources"]] == ["S1"]

    chat_id = response.json()["chat_session_id"]
    history = client.get(f"/api/chats/{chat_id}")
    assistant_message = history.json()["messages"][1]
    assert history.status_code == 200
    assert assistant_message["content"] == "Supported in [S1], invented in."
    assert [source["source_id"] for source in assistant_message["sources"]] == ["S1"]


def test_chat_answer_without_citations_returns_no_presented_sources(
    chat_client, monkeypatch
) -> None:
    client, _ = chat_client
    context = RAGContext(
        query="What is covered?",
        context_text="[S1] policy.pdf (page 3)\nCoverage details.",
        sources=[RAGSource("S1", "doc-1", "policy.pdf", 3)],
        chunks=[],
    )
    monkeypatch.setattr(chat_route, "retrieve_rag_context", lambda *args, **kwargs: context)
    monkeypatch.setattr(
        chat_route,
        "generate_answer",
        lambda query, context_text: "Coverage is stated in the retrieved excerpt.",
    )

    response = client.post("/api/chat", json={"message": "What is covered?"})

    assert response.status_code == 200
    assert response.json()["answer"] == "Coverage is stated in the retrieved excerpt."
    assert response.json()["valid_citation_labels"] == []
    assert response.json()["invalid_citation_labels"] == []
    assert response.json()["sources"] == []


def test_chat_no_context_reports_no_valid_or_invalid_citations(
    chat_client, monkeypatch
) -> None:
    client, _ = chat_client
    monkeypatch.setattr(
        chat_route,
        "retrieve_rag_context",
        lambda *args, **kwargs: RAGContext(
            query="unknown",
            context_text="",
            sources=[],
            chunks=[],
        ),
    )

    def should_not_generate(*args, **kwargs):
        raise AssertionError("Ollama must not run without retrieved context")

    monkeypatch.setattr(chat_route, "generate_answer", should_not_generate)

    response = client.post("/api/chat", json={"message": "Unknown question?"})

    assert response.status_code == 200
    assert response.json()["answer"] == chat_route.NO_CONTEXT_ANSWER
    assert response.json()["valid_citation_labels"] == []
    assert response.json()["invalid_citation_labels"] == []
    assert response.json()["sources"] == []
