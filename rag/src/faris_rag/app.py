from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from llama_index.core.base.embeddings.base import BaseEmbedding
from pydantic import BaseModel

from .config import Settings
from .embeddings import HashingEmbedding
from .memory import MemoryStore
from .store import VectorStore

__version__ = "0.3.0"
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class IngestBody(BaseModel):
    doc_id: Optional[str] = None
    title: Optional[str] = None
    text: str


class IngestDirBody(BaseModel):
    path: Optional[str] = None


class SearchBody(BaseModel):
    query: str
    top_k: int = 4


class MessageBody(BaseModel):
    role: str
    content: str


class FactBody(BaseModel):
    user_id: str
    text: str


def build_embedding(settings: Settings) -> BaseEmbedding:
    if settings.embedding == "openai" and settings.openai_api_key:
        from llama_index.embeddings.openai import OpenAIEmbedding

        return OpenAIEmbedding(
            model=settings.embed_model,
            api_key=settings.openai_api_key,
            api_base=settings.openai_base_url,
        )
    return HashingEmbedding()


def _default_store() -> VectorStore:
    settings = Settings.from_env()
    chroma_dir = Path(settings.chroma_dir) if settings.chroma_dir else PROJECT_ROOT / "data" / "chroma"
    return VectorStore(chroma_dir, embed_model=build_embedding(settings))


def _default_memory() -> MemoryStore:
    settings = Settings.from_env()
    db_path = Path(settings.memory_db) if settings.memory_db else PROJECT_ROOT / "data" / "memory.db"
    return MemoryStore(db_path, max_messages_per_session=settings.max_messages)


def _doc_from_file(path: Path) -> Dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    title = path.stem
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip() or title
            break
    return {"doc_id": path.stem, "title": title, "text": text}


def create_app(store: Optional[VectorStore] = None, memory: Optional[MemoryStore] = None) -> FastAPI:
    store = store or _default_store()
    memory = memory or _default_memory()
    app = FastAPI(title="FarisAgent RAG & Memory", version=__version__)

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"status": "ok", "service": "rag", "chunks": store.count()}

    @app.post("/v1/ingest")
    def ingest(body: IngestBody) -> Dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(status_code=422, detail="text is required")
        doc_id = body.doc_id or f"doc-{os.urandom(4).hex()}"
        count = store.add_document(doc_id, body.text, body.title)
        return {"doc_id": doc_id, "chunks": count}

    @app.post("/v1/ingest_dir")
    def ingest_dir(body: IngestDirBody) -> Dict[str, Any]:
        settings = Settings.from_env()
        if body.path:
            directory = Path(body.path)
        else:
            directory = Path(settings.docs_dir) if settings.docs_dir else PROJECT_ROOT / "docs"
        if not directory.is_dir():
            raise HTTPException(status_code=404, detail=f"directory not found: {directory}")
        files = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in (".md", ".txt"))
        ingested: List[Dict[str, Any]] = []
        for path in files:
            doc = _doc_from_file(path)
            count = store.add_document(doc["doc_id"], doc["text"], doc["title"])
            ingested.append({"doc_id": doc["doc_id"], "title": doc["title"], "chunks": count})
        return {"directory": str(directory), "ingested": ingested, "total_chunks": store.count()}

    @app.post("/v1/search")
    def search(body: SearchBody) -> Dict[str, Any]:
        if not body.query.strip():
            raise HTTPException(status_code=422, detail="query is required")
        top_k = max(1, min(body.top_k, 20))
        return {"query": body.query, "results": store.search(body.query, top_k=top_k)}

    @app.post("/v1/context")
    def context(body: SearchBody) -> Dict[str, Any]:
        if not body.query.strip():
            raise HTTPException(status_code=422, detail="query is required")
        results = store.search(body.query, top_k=max(1, min(body.top_k, 20)))
        text = "\n\n".join(f"[{i + 1}] {r['title']}: {r['text']}" for i, r in enumerate(results))
        return {"query": body.query, "context": text, "sources": results}

    @app.get("/v1/docs")
    def docs() -> Dict[str, Any]:
        return {"documents": store.documents()}

    @app.delete("/v1/docs/{doc_id}")
    def delete_doc(doc_id: str) -> Dict[str, Any]:
        removed = store.delete_document(doc_id)
        if removed == 0:
            raise HTTPException(status_code=404, detail="document not found")
        return {"doc_id": doc_id, "removed_chunks": removed}

    @app.post("/v1/sessions/{session_id}/messages")
    def add_message(session_id: str, body: MessageBody) -> Dict[str, Any]:
        if body.role not in ("user", "assistant", "tool", "system"):
            raise HTTPException(status_code=422, detail="role must be user, assistant, tool or system")
        if not body.content:
            raise HTTPException(status_code=422, detail="content is required")
        return memory.add_message(session_id, body.role, body.content)

    @app.get("/v1/sessions/{session_id}/messages")
    def list_messages(session_id: str, limit: int = 50) -> Dict[str, Any]:
        return {"session_id": session_id, "messages": memory.get_messages(session_id, limit=limit)}

    @app.delete("/v1/sessions/{session_id}")
    def delete_session(session_id: str) -> Dict[str, Any]:
        return {"session_id": session_id, "deleted": memory.delete_session(session_id)}

    @app.post("/v1/facts")
    def add_fact(body: FactBody) -> Dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(status_code=422, detail="text is required")
        return memory.add_fact(body.user_id, body.text.strip())

    @app.get("/v1/facts")
    def list_facts(user_id: str, query: Optional[str] = None, limit: int = 20) -> Dict[str, Any]:
        return {"user_id": user_id, "facts": memory.get_facts(user_id, query=query, limit=limit)}

    return app


app = create_app()
