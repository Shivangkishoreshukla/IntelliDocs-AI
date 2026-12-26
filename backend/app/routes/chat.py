import json
import logging
import re
from datetime import datetime, timezone
from http import HTTPStatus
from json import JSONDecodeError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import ChatMessage, ChatSession
from app.services.embedding_service import EmbeddingServiceError
from app.services.ollama_service import (
    OllamaModelUnavailableError,
    OllamaServiceError,
    OllamaUnavailableError,
    generate_answer,
)
from app.services.rag_service import (
    RAGContext,
    RAGSource,
    retrieve_rag_context,
    validate_citations,
)
from app.services.reranking_service import RerankingServiceError
from app.services.vector_service import VectorStoreError


logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])
NO_CONTEXT_ANSWER = "I couldn't find that information in the selected documents."


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    chat_session_id: str | None = None
    document_ids: list[str] | None = None


class SourceCitation(BaseModel):
    source_id: str
    document_id: str
    filename: str
    page_number: int


class ChatResponse(BaseModel):
    chat_session_id: str
    answer: str
    sources: list[SourceCitation]
    valid_citation_labels: list[str]
    invalid_citation_labels: list[str]


class ChatMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    created_at: datetime
    sources: list[SourceCitation]


class ChatSessionSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ChatHistoryResponse(ChatSessionSummary):
    messages: list[ChatMessageResponse]


def _save_changes(db: Session, chat_id: str) -> None:
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save chat history for %s", chat_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Chat history could not be saved.",
        ) from exc


def _source_citations(sources: list[RAGSource]) -> list[SourceCitation]:
    return [
        SourceCitation(
            source_id=source.source_id,
            document_id=source.document_id,
            filename=source.filename,
            page_number=source.page_number,
        )
        for source in sources
    ]


def _answer_from_matching_excerpt(query: str, rag_context: RAGContext) -> str | None:
    """Keep a small local model from rejecting an excerpt that matches the topic."""
    ignored_terms = {
        "a", "about", "an", "and", "are", "as", "at", "be", "by", "can",
        "define", "describe", "document", "explain", "find", "for", "from",
        "give", "how", "i", "in", "information", "is", "it", "me", "of",
        "on", "or", "please", "say", "section", "show", "summarize", "tell",
        "that", "the", "this", "to", "what", "which", "who", "with", "would",
    }
    query_terms = {
        term
        for term in re.findall(r"\w+", query.casefold())
        if len(term) > 1 and term not in ignored_terms
    }
    if not query_terms:
        return None

    source_ids = {
        (source.document_id, source.page_number): source.source_id
        for source in rag_context.sources
    }
    best_chunk = None
    best_overlap = 0
    for chunk in rag_context.chunks:
        chunk_terms = set(re.findall(r"\w+", chunk.content.casefold()))
        overlap = len(query_terms & chunk_terms)
        if overlap > best_overlap:
            best_chunk = chunk
            best_overlap = overlap
    if best_chunk is None:
        return None

    source_id = source_ids.get((best_chunk.document_id, best_chunk.page_number))
    if source_id is None:
        return None

    paragraphs = [
        " ".join(paragraph.split())
        for paragraph in re.split(r"\n\s*\n", best_chunk.content)
        if len(paragraph.split()) >= 12
    ]
    relevant_paragraphs = [
        paragraph
        for paragraph in paragraphs
        if query_terms & set(re.findall(r"\w+", paragraph.casefold()))
    ]
    excerpt = max(relevant_paragraphs, key=len) if relevant_paragraphs else " ".join(
        best_chunk.content.split()
    )
    if len(excerpt) > 600:
        excerpt = excerpt[:597].rsplit(" ", 1)[0] + "..."
    return f"Relevant passage from the document: {excerpt} [{source_id}]"


def _is_no_context_answer(answer: str) -> bool:
    def normalize(value: str) -> str:
        return " ".join(re.findall(r"\w+", value.casefold()))

    return normalize(answer) == normalize(NO_CONTEXT_ANSWER)


def _saved_message_sources(message: ChatMessage) -> list[SourceCitation]:
    if not message.sources_json:
        return []
    try:
        values = json.loads(message.sources_json)
        if not isinstance(values, list):
            raise ValueError("Saved source citations must be a JSON list.")
        return [SourceCitation.model_validate(value) for value in values]
    except (JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
        logger.exception("Saved source citations are invalid for message %s", message.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Saved source citations could not be loaded.",
        ) from exc


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    message_text = request.message.strip()
    if not message_text:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="Message must not be empty.",
        )

    if request.chat_session_id is None:
        chat_session = ChatSession(title=" ".join(message_text.split())[:80])
        db.add(chat_session)
        try:
            db.flush()
        except SQLAlchemyError as exc:
            db.rollback()
            logger.exception("Failed to create chat session")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Chat session could not be created.",
            ) from exc
    else:
        chat_session = db.get(ChatSession, request.chat_session_id)
        if chat_session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chat session not found.",
            )

    user_message = ChatMessage(
        chat_session_id=chat_session.id,
        role="user",
        content=message_text,
    )
    db.add(user_message)
    chat_session.updated_at = datetime.now(timezone.utc)
    _save_changes(db, chat_session.id)

    try:
        rag_context = retrieve_rag_context(
            message_text,
            db,
            document_ids=request.document_ids,
        )
    except (EmbeddingServiceError, RerankingServiceError, VectorStoreError) as exc:
        logger.exception("Document retrieval failed for chat %s", chat_session.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Local document retrieval is unavailable. Please retry.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    if not rag_context.sources or not rag_context.context_text.strip():
        answer = NO_CONTEXT_ANSWER
        citation_validation = validate_citations(answer, [])
    else:
        try:
            answer = generate_answer(
                message_text,
                rag_context.context_text,
            )
            if _is_no_context_answer(answer):
                excerpt_answer = _answer_from_matching_excerpt(
                    message_text,
                    rag_context,
                )
                if excerpt_answer is not None:
                    answer = excerpt_answer
            citation_validation = validate_citations(
                answer,
                rag_context.sources,
            )
            answer = citation_validation.answer
        except OllamaModelUnavailableError as exc:
            logger.warning("Configured Ollama model is unavailable: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc
        except OllamaUnavailableError as exc:
            logger.warning("Ollama is unavailable: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc
        except OllamaServiceError as exc:
            logger.exception("Ollama failed to generate an answer")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Ollama could not generate an answer. Please retry.",
            ) from exc

    sources = _source_citations(citation_validation.valid_sources)
    assistant_message = ChatMessage(
        chat_session_id=chat_session.id,
        role="assistant",
        content=answer,
        sources_json=json.dumps(
            [source.model_dump() for source in sources],
            ensure_ascii=True,
        ),
    )
    db.add(assistant_message)
    chat_session.updated_at = datetime.now(timezone.utc)
    _save_changes(db, chat_session.id)

    return ChatResponse(
        chat_session_id=chat_session.id,
        answer=answer,
        sources=sources,
        valid_citation_labels=citation_validation.valid_labels,
        invalid_citation_labels=citation_validation.invalid_labels,
    )


@router.get("/chats", response_model=list[ChatSessionSummary])
def list_chats(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[ChatSessionSummary]:
    sessions = db.scalars(
        select(ChatSession)
        .order_by(ChatSession.updated_at.desc(), ChatSession.id)
        .limit(limit)
    ).all()
    return [
        ChatSessionSummary(
            id=chat_session.id,
            title=chat_session.title,
            created_at=chat_session.created_at,
            updated_at=chat_session.updated_at,
        )
        for chat_session in sessions
    ]


@router.get("/chats/{chat_session_id}", response_model=ChatHistoryResponse)
def get_chat_history(
    chat_session_id: str,
    db: Session = Depends(get_db),
) -> ChatHistoryResponse:
    chat_session = db.get(ChatSession, chat_session_id)
    if chat_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found."
        )
    messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.chat_session_id == chat_session.id)
        .order_by(ChatMessage.id)
    ).all()
    return ChatHistoryResponse(
        id=chat_session.id,
        title=chat_session.title,
        created_at=chat_session.created_at,
        updated_at=chat_session.updated_at,
        messages=[
            ChatMessageResponse(
                id=message.id,
                role=message.role,
                content=message.content,
                created_at=message.created_at,
                sources=_saved_message_sources(message),
            )
            for message in messages
        ],
    )
