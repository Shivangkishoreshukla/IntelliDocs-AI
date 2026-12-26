from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.database import Base, get_db
from app.database.models import Document
from app.main import app
from app.routes import documents as documents_route


@pytest.fixture
def document_client(tmp_path, monkeypatch):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    test_session = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(documents_route, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(
        documents_route,
        "index_document",
        lambda document_id, filename, chunks: len(chunks),
    )
    client = TestClient(app)
    yield client, test_session
    client.close()
    app.dependency_overrides.pop(get_db, None)
    test_engine.dispose()


def make_pdf(*page_texts: str) -> bytes:
    pdf = pymupdf.open()
    for text in page_texts:
        page = pdf.new_page()
        page.insert_text((72, 72), text)
    content = pdf.tobytes()
    pdf.close()
    return content


def test_upload_saves_page_chunks_and_lists_document(document_client) -> None:
    client, session_factory = document_client
    response = client.post(
        "/api/documents",
        files={
            "file": ("report.pdf", make_pdf("first page text", "second page text"))
        },
    )

    assert response.status_code == 201
    uploaded = response.json()
    assert uploaded["filename"] == "report.pdf"
    assert uploaded["status"] == "ready"
    assert uploaded["chunk_count"] == 2

    with session_factory() as db:
        document = db.scalar(select(Document).where(Document.id == uploaded["id"]))
        assert document is not None
        assert [
            (chunk.page_number, chunk.content)
            for chunk in sorted(document.chunks, key=lambda chunk: chunk.chunk_index)
        ] == [(1, "first page text"), (2, "second page text")]

    listed = client.get("/api/documents")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == uploaded["id"]


def test_upload_rejects_duplicate_pdf(document_client) -> None:
    client, _ = document_client
    pdf_content = make_pdf("duplicate document text")
    first = client.post(
        "/api/documents", files={"file": ("first.pdf", pdf_content)}
    )
    duplicate = client.post(
        "/api/documents", files={"file": ("copy.pdf", pdf_content)}
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409


def test_upload_rejects_scanned_pdf_with_actionable_message(document_client) -> None:
    client, _ = document_client
    response = client.post(
        "/api/documents", files={"file": ("scan.pdf", make_pdf(""))}
    )

    assert response.status_code == 422
    assert "scanned" in response.json()["detail"]


def test_upload_rejects_non_pdf_extension(document_client) -> None:
    client, _ = document_client
    response = client.post(
        "/api/documents", files={"file": ("notes.txt", b"not a PDF")}
    )

    assert response.status_code == 415


def test_upload_rejects_invalid_pdf_signature(document_client) -> None:
    client, _ = document_client
    response = client.post(
        "/api/documents", files={"file": ("broken.pdf", b"not a PDF")}
    )

    assert response.status_code == 415


def test_upload_enforces_configured_size_limit(document_client, monkeypatch) -> None:
    client, _ = document_client
    monkeypatch.setattr(documents_route.settings, "max_upload_size_bytes", 10)
    response = client.post(
        "/api/documents",
        files={"file": ("large.pdf", make_pdf("larger than ten bytes"))},
    )

    assert response.status_code == 413


def test_failed_indexing_is_reported_and_can_be_retried(
    document_client, monkeypatch
) -> None:
    client, session_factory = document_client

    def fail_index(document_id, filename, chunks):
        raise documents_route.EmbeddingServiceError("model unavailable")

    monkeypatch.setattr(documents_route, "index_document", fail_index)
    response = client.post(
        "/api/documents", files={"file": ("retry.pdf", make_pdf("retry me"))}
    )

    assert response.status_code == 503
    document_id = response.json()["detail"].split()[1]
    with session_factory() as db:
        document = db.get(Document, document_id)
        assert document is not None
        assert document.status == "indexing_failed"

    monkeypatch.setattr(
        documents_route,
        "index_document",
        lambda document_id, filename, chunks: len(chunks),
    )
    retried = client.post(f"/api/documents/{document_id}/index")

    assert retried.status_code == 200
    assert retried.json()["status"] == "ready"


def test_delete_removes_document_file_vectors_and_database_rows(
    document_client, monkeypatch
) -> None:
    client, session_factory = document_client
    deleted_vector_ids = []
    monkeypatch.setattr(
        documents_route,
        "delete_document_vectors",
        deleted_vector_ids.append,
    )
    uploaded = client.post(
        "/api/documents", files={"file": ("remove.pdf", make_pdf("remove me"))}
    ).json()
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        stored_path = documents_route.UPLOAD_DIR / document.stored_filename
        assert stored_path.exists()

    response = client.delete(f"/api/documents/{uploaded['id']}")

    assert response.status_code == 204
    assert deleted_vector_ids == [uploaded["id"]]
    assert not stored_path.exists()
    with session_factory() as db:
        assert db.get(Document, uploaded["id"]) is None


def test_delete_keeps_document_when_vector_cleanup_fails(
    document_client, monkeypatch
) -> None:
    client, session_factory = document_client
    uploaded = client.post(
        "/api/documents", files={"file": ("keep.pdf", make_pdf("keep me"))}
    ).json()

    def fail_vector_cleanup(document_id):
        raise documents_route.VectorStoreError("local index unavailable")

    monkeypatch.setattr(
        documents_route, "delete_document_vectors", fail_vector_cleanup
    )
    response = client.delete(f"/api/documents/{uploaded['id']}")

    assert response.status_code == 503
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        assert document.status == "deleting"
        assert (
            documents_route.UPLOAD_DIR / document.stored_filename
        ).exists()


def test_delete_retries_after_vector_cleanup_failure(document_client, monkeypatch) -> None:
    client, session_factory = document_client
    uploaded = client.post(
        "/api/documents", files={"file": ("retry-vectors.pdf", make_pdf("retry"))}
    ).json()
    calls = []

    def fail_once(document_id):
        calls.append(document_id)
        if len(calls) == 1:
            raise documents_route.VectorStoreError("temporary Chroma failure")

    monkeypatch.setattr(documents_route, "delete_document_vectors", fail_once)

    first = client.delete(f"/api/documents/{uploaded['id']}")
    assert first.status_code == 503
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        assert document.status == "deleting"

    second = client.delete(f"/api/documents/{uploaded['id']}")

    assert second.status_code == 204
    assert calls == [uploaded["id"], uploaded["id"]]
    with session_factory() as db:
        assert db.get(Document, uploaded["id"]) is None


def test_delete_retries_after_pdf_unlink_failure(document_client, monkeypatch) -> None:
    client, session_factory = document_client
    uploaded = client.post(
        "/api/documents", files={"file": ("retry-file.pdf", make_pdf("retry"))}
    ).json()
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        stored_path = documents_route.UPLOAD_DIR / document.stored_filename

    original_unlink = Path.unlink
    failed_paths = []

    def fail_pdf_once(path, *args, **kwargs):
        if path == stored_path and not failed_paths:
            failed_paths.append(path)
            raise PermissionError("injected file deletion failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_pdf_once)
    first = client.delete(f"/api/documents/{uploaded['id']}")

    assert first.status_code == 503
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        assert document.status == "deleting"
        assert stored_path.exists()

    second = client.delete(f"/api/documents/{uploaded['id']}")

    assert second.status_code == 204
    assert not stored_path.exists()
    with session_factory() as db:
        assert db.get(Document, uploaded["id"]) is None


def test_delete_retries_after_sqlite_commit_failure(document_client, monkeypatch) -> None:
    client, session_factory = document_client
    uploaded = client.post(
        "/api/documents", files={"file": ("retry-db.pdf", make_pdf("retry"))}
    ).json()
    deleted_vectors = []
    monkeypatch.setattr(
        documents_route,
        "delete_document_vectors",
        deleted_vectors.append,
    )
    original_commit = Session.commit
    fail_once = [True]

    def fail_final_delete_commit(db):
        if fail_once[0] and db.deleted:
            fail_once[0] = False
            raise SQLAlchemyError("injected SQLite commit failure")
        return original_commit(db)

    monkeypatch.setattr(Session, "commit", fail_final_delete_commit)
    first = client.delete(f"/api/documents/{uploaded['id']}")

    assert first.status_code == 500
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        assert document.status == "deleting"
        stored_path = documents_route.UPLOAD_DIR / document.stored_filename
        assert not stored_path.exists()

    second = client.delete(f"/api/documents/{uploaded['id']}")

    assert second.status_code == 204
    assert deleted_vectors == [uploaded["id"], uploaded["id"]]
    with session_factory() as db:
        assert db.get(Document, uploaded["id"]) is None


def test_delete_treats_missing_file_and_vectors_as_completed_cleanup(
    document_client, monkeypatch
) -> None:
    client, session_factory = document_client
    uploaded = client.post(
        "/api/documents", files={"file": ("already-gone.pdf", make_pdf("gone"))}
    ).json()
    deleted_vectors = []
    monkeypatch.setattr(
        documents_route,
        "delete_document_vectors",
        deleted_vectors.append,
    )
    with session_factory() as db:
        document = db.get(Document, uploaded["id"])
        assert document is not None
        stored_path = documents_route.UPLOAD_DIR / document.stored_filename
    stored_path.unlink()

    response = client.delete(f"/api/documents/{uploaded['id']}")

    assert response.status_code == 204
    assert deleted_vectors == [uploaded["id"]]
    with session_factory() as db:
        assert db.get(Document, uploaded["id"]) is None


def test_delete_of_fully_deleted_document_preserves_not_found_api(
    document_client, monkeypatch
) -> None:
    client, _ = document_client
    monkeypatch.setattr(documents_route, "delete_document_vectors", lambda _: None)
    uploaded = client.post(
        "/api/documents", files={"file": ("gone.pdf", make_pdf("gone"))}
    ).json()

    assert client.delete(f"/api/documents/{uploaded['id']}").status_code == 204
    assert client.delete(f"/api/documents/{uploaded['id']}").status_code == 404


def test_delete_missing_document_returns_not_found(document_client) -> None:
    client, _ = document_client
    assert client.delete("/api/documents/missing").status_code == 404
