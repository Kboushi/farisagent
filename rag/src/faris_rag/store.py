"""LlamaIndex + Chroma document store."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings
from llama_index.core import Document, StorageContext, VectorStoreIndex
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.node_parser import SentenceSplitter
from llama_index.vector_stores.chroma import ChromaVectorStore

from .embeddings import HashingEmbedding


class VectorStore:
    def __init__(
        self,
        persist_dir: Path,
        embed_model: Optional[BaseEmbedding] = None,
        chunk_size: int = 256,
        chunk_overlap: int = 40,
        collection_name: str = "faris_docs",
    ):
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.embed_model = embed_model or HashingEmbedding()
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self._lock = threading.Lock()

        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._vector_store = ChromaVectorStore(chroma_collection=self._collection)
        self._storage_context = StorageContext.from_defaults(vector_store=self._vector_store)
        self._index = VectorStoreIndex.from_vector_store(
            self._vector_store,
            embed_model=self.embed_model,
        )
        self._splitter = SentenceSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    def count(self) -> int:
        return self._collection.count()

    def _delete_chunks(self, doc_id: str) -> int:
        existing = self._collection.get(where={"doc_id": doc_id}, include=[])
        ids = existing.get("ids") or []
        if ids:
            self._collection.delete(where={"doc_id": doc_id})
        return len(ids)

    def add_document(self, doc_id: str, text: str, title: Optional[str] = None) -> int:
        title = title or doc_id
        doc = Document(id_=doc_id, text=text, metadata={"doc_id": doc_id, "title": title})
        nodes = self._splitter.get_nodes_from_documents([doc])
        for node in nodes:
            node.metadata["doc_id"] = doc_id
            node.metadata["title"] = title
        with self._lock:
            self._delete_chunks(doc_id)
            if nodes:
                self._index.insert_nodes(nodes)
        return len(nodes)

    def delete_document(self, doc_id: str) -> int:
        with self._lock:
            return self._delete_chunks(doc_id)

    def documents(self) -> List[Dict[str, Any]]:
        data = self._collection.get(include=["metadatas"])
        docs: Dict[str, Dict[str, Any]] = {}
        for meta in data.get("metadatas") or []:
            meta = meta or {}
            doc_id = meta.get("doc_id", "unknown")
            doc = docs.setdefault(doc_id, {"doc_id": doc_id, "title": meta.get("title", doc_id), "chunks": 0})
            doc["chunks"] += 1
        return sorted(docs.values(), key=lambda d: d["doc_id"])

    def search(self, query: str, top_k: int = 4, min_score: float = 0.01) -> List[Dict[str, Any]]:
        if self.count() == 0:
            return []
        retriever = self._index.as_retriever(similarity_top_k=max(1, top_k))
        results = retriever.retrieve(query)
        rows: List[Dict[str, Any]] = []
        for item in results:
            score = float(item.score or 0.0)
            if score <= min_score:
                continue
            meta = item.node.metadata or {}
            doc_id = meta.get("doc_id", "unknown")
            rows.append(
                {
                    "doc_id": doc_id,
                    "title": meta.get("title", doc_id),
                    "chunk_id": item.node.node_id,
                    "text": item.node.get_content(),
                    "score": round(score, 4),
                }
            )
        rows.sort(key=lambda r: r["score"], reverse=True)
        return rows[:top_k]
