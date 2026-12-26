from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "IntelliDocs AI"
    api_prefix: str = "/api"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'intellidocs.db').as_posix()}"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    max_upload_size_bytes: int = Field(default=50 * 1024 * 1024, gt=0)
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    chroma_persist_directory: Path = BACKEND_DIR / "chroma_db"
    reranker_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    retrieval_candidate_count: int = Field(default=30, gt=0, le=100)
    reranked_chunk_count: int = Field(default=8, gt=0, le=100)
    rag_max_context_chars: int = Field(default=12000, gt=0)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model_name: str = "gemma3:1b"
    ollama_timeout_seconds: float = Field(default=120.0, gt=0)
    ollama_max_output_tokens: int = Field(default=512, gt=0)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
