# IntelliDocs AI

A local-first PDF question-answering application built around a real Retrieval-Augmented Generation (RAG) pipeline. Upload PDFs, search their indexed content, and ask Gemma 3 1B questions with page-level citations.

## Features

- Upload one or multiple text-based PDFs (50 MB maximum per file).
- Extract page-level text with PyMuPDF, split it into overlapping chunks, and retain document/page metadata.
- Embed chunks locally with Sentence Transformers (`all-MiniLM-L6-v2`) and persist vectors in ChromaDB.
- Combine semantic vector search and BM25 lexical search, fuse their rankings, then rerank candidates locally with a CrossEncoder.
- Answer questions with Ollama (`gemma3:1b`) using retrieved passages only. If retrieval finds no evidence, the backend returns an abstention instead of calling the LLM.
- Filter retrieval to selected, indexed documents and show source filename/page citations in answers and saved chat history.
- Retry failed indexing; deleting a document removes its uploaded PDF, database record/chunks, and Chroma vectors.
- Document deletion records a retryable `deleting` state before removing vectors and the PDF. If cleanup fails, repeat the same DELETE request to resume; SQLite, ChromaDB, and filesystem cleanup is not one atomic transaction.
- Keep document and chat data in local SQLite, filesystem, and ChromaDB storage.

No paid APIs, cloud vector databases, or hosted inference services are used. The embedding and reranker models are downloaded from Hugging Face on first use; Gemma is downloaded by Ollama. These downloads are free and inference runs locally.

## Demo

[Watch the screen recording](docs/media/demo.mp4).

## Screenshots

### Dashboard

![IntelliDocs AI dashboard](docs/media/screenshots/dashboard.jpeg)

### Document library

![IntelliDocs AI document library](docs/media/screenshots/documents.jpeg)

### AI chat with page citations

![IntelliDocs AI chat with page citations](docs/media/screenshots/ai-chat.jpeg)

## Architecture

```text
frontend/                 React, Vite, Tailwind CSS, Axios, React Router
backend/
  app/
    routes/               FastAPI document, chat, and health endpoints
    services/             PDF, chunking, embeddings, vectors, retrieval, RAG, Ollama
    database/             SQLAlchemy models and SQLite setup
  uploads/                UUID-named uploaded PDFs
  chroma_db/              Persistent local vector index
  intellidocs.db          SQLite database (created on first backend startup)
```

**Ingestion:** PDF → page text extraction and cleaning → 1,000-character chunks with 150-character overlap → local embeddings → ChromaDB and SQLite metadata.

**Question answering:** question → hybrid semantic/BM25 retrieval → reciprocal-rank fusion → local CrossEncoder reranking → bounded cited context → Ollama/Gemma. Only documents with `ready` status are searchable. A selected-document filter is enforced by both retrieval methods. Context is limited by `RAG_MAX_CONTEXT_CHARS` (12,000 by default).

This version extracts selectable text; it does not include OCR for scanned/image-only PDFs. Streaming responses are not currently enabled.

## Requirements

- Windows 10 or 11
- Python 3.11 or newer (Python 3.14 has been verified)
- Node.js 22 LTS and npm
- [Ollama for Windows](https://ollama.com/download)
- Internet access for the initial model downloads

Allow sufficient disk space for Python packages and the local model files. Model inference and embeddings run on the local CPU by default.

## Windows setup

Open three PowerShell terminals from the repository directory.

### 1. Download the local chat model

Install Ollama, then run:

```powershell
ollama pull gemma3:1b
ollama list
```

Ollama normally runs as a background service on Windows. If it is not running, start `ollama serve` in a separate terminal and leave it open.

### 2. Install and start the backend

```powershell
Set-Location backend
py -3.14 -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

If a different Python version is installed, replace `-3.14` with that version (for example, `-3.12`). The backend creates its SQLite tables and local storage directories at startup. Keep this terminal open.

### 3. Install and start the frontend

```powershell
Set-Location frontend
npm install
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`). The frontend defaults to `http://127.0.0.1:8000/api`; change `VITE_API_BASE_URL` in `frontend\.env.local` if the backend uses another URL. The backend's `CORS_ORIGINS` must also include the frontend origin.

The first embedding or reranking operation may take longer while model files are downloaded and loaded. No Hugging Face token is required.

## Using the application

1. Open **Documents**, choose or drop PDFs, and select **Upload and index**. Multiple files are processed in sequence.
2. Wait for each document to show **ready**. If indexing fails, use **Retry** after resolving the displayed issue.
3. Open **AI Chat**, select all indexed documents or specific PDFs, and ask a question. Answers include filename/page citations; unsupported questions receive an explicit abstention.
4. Open **Chat history** to resume a saved conversation, including its saved citation labels.
5. Use **Delete** in the document library to remove a PDF and its searchable index.

Deleting a PDF does not erase prior chat transcripts or their saved source labels. The application is designed for a single local user and does not provide authentication; keep the backend bound to `127.0.0.1` rather than exposing it to a network.

## Configuration

Backend settings are read from `backend\.env` (see [`backend/.env.example`](./backend/.env.example)):

| Setting | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `IntelliDocs AI` | FastAPI application title |
| `API_PREFIX` | `/api` | API route prefix |
| `CORS_ORIGINS` | localhost Vite origins | Allowed browser origins |
| `MAX_UPLOAD_SIZE_BYTES` | `52428800` | Maximum PDF size |
| `DATABASE_URL` | `backend/intellidocs.db` | SQLAlchemy database |
| `CHROMA_PERSIST_DIRECTORY` | `backend/chroma_db` | Persistent vector store |
| `EMBEDDING_MODEL_NAME` | `sentence-transformers/all-MiniLM-L6-v2` | Local embedding model |
| `RERANKER_MODEL_NAME` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Local retrieval reranker |
| `RETRIEVAL_CANDIDATE_COUNT` | `30` | Hybrid-search candidate count |
| `RERANKED_CHUNK_COUNT` | `8` | Chunks retained after reranking |
| `RAG_MAX_CONTEXT_CHARS` | `12000` | Maximum prompt context size |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama endpoint |
| `OLLAMA_MODEL_NAME` | `gemma3:1b` | Ollama chat model |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Ollama request timeout |
| `OLLAMA_MAX_OUTPUT_TOKENS` | `512` | Maximum generated tokens |

The frontend API base URL can be set with `VITE_API_BASE_URL` in `frontend\.env.local`. Do not commit local `.env` files.

## API

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Check API and SQLite availability |
| `POST` | `/api/documents` | Upload a PDF as multipart field `file` |
| `GET` | `/api/documents` | List documents and indexing status |
| `POST` | `/api/documents/{document_id}/index` | Retry failed indexing |
| `DELETE` | `/api/documents/{document_id}` | Remove document, file, and vectors |
| `POST` | `/api/chat` | Ask a question and retrieve cited context |
| `GET` | `/api/chats` | List saved conversations |
| `GET` | `/api/chats/{chat_session_id}` | Load messages and saved source citations |

Example chat request:

```json
{
  "message": "What are the key dates?",
  "chat_session_id": null,
  "document_ids": null
}
```

Set `document_ids` to a list of document IDs to restrict retrieval. `null` searches all ready documents; an empty list intentionally searches none.

## Tests and production build

Run backend tests from `backend`:

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

Run frontend checks from `frontend`:

```powershell
npm run lint
npm run build
```

The backend tests cover PDF ingestion, chunking, retrieval, indexing, deletion/vector cleanup, chat persistence/citations, and legacy SQLite schema compatibility.

## Troubleshooting

- **Frontend cannot reach the API:** confirm the backend is running at the configured URL, then open `http://127.0.0.1:8000/api/health`. Check `VITE_API_BASE_URL` and `CORS_ORIGINS`.
- **Ollama is unavailable or the model is missing:** run `ollama list`; if needed, run `ollama pull gemma3:1b`. Start `ollama serve` if the Windows service is not running.
- **First question or upload is slow:** the embedding and reranker models may still be downloading or loading. Later requests reuse the local model cache.
- **A scanned PDF is rejected:** this build needs embedded/selectable PDF text and does not perform OCR.
- **A PDF is already in the library:** identical content is detected by SHA-256 and cannot be ingested twice. Delete the existing copy if you want to replace it.
- **Indexing failed:** read the API/UI error, resolve the local model or Chroma issue, then click **Retry**.
- **A port is already in use:** choose another backend port and update `VITE_API_BASE_URL`; ensure the new frontend origin is included in `CORS_ORIGINS`.
