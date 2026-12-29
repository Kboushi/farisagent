# FarisRAG

Retrieval and memory service for FarisAgent: it turns documents into searchable chunks and stores conversation memory.

Combines what used to be two separate projects: semantic RAG and memory. The vector pipeline is built on **LlamaIndex** (`VectorStoreIndex`, `SentenceSplitter`, `BaseEmbedding`) with **Chroma** as the persistent vector store; conversation memory stays in SQLite.

## RAG pipeline

1. **Ingest** a document (text or a folder of `.md` / `.txt` files).
2. **Chunk** it with LlamaIndex `SentenceSplitter` (default 256 tokens, 40 overlap).
3. **Embed** each chunk: by default an offline `HashingEmbedding` (`BaseEmbedding` adapter around a hashed bag of word tokens + CJK unigrams/bigrams), or OpenAI embeddings when `FARIS_RAG_EMBEDDING=openai` with `OPENAI_API_KEY` set.
4. **Store** nodes in Chroma (`ChromaVectorStore`, cosine space) under `rag/data/chroma`; data survives restarts.
5. **Search** through a LlamaIndex retriever and return scored snippets; the **context** endpoint formats top results as a numbered block ready for a prompt.

## Memory

- **Short-term**: conversation messages per `session_id` in SQLite, trimmed to the newest `FARIS_RAG_MAX_MESSAGES` (default 50) per session.
- **Long-term**: user facts per `user_id` in SQLite.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health` | liveness + chunk count |
| POST | `/v1/ingest` | `{doc_id?, title?, text}` add or replace a document |
| POST | `/v1/ingest_dir` | `{path?}` ingest all `.md`/`.txt` in a folder (default: `rag/docs`) |
| POST | `/v1/search` | `{query, top_k?}` ranked chunks with scores |
| POST | `/v1/context` | `{query, top_k?}` formatted context + sources |
| GET | `/v1/docs` | indexed documents |
| DELETE | `/v1/docs/{doc_id}` | remove a document |
| POST | `/v1/sessions/{session_id}/messages` | `{role, content}` append a message |
| GET | `/v1/sessions/{session_id}/messages?limit=` | newest messages in chronological order |
| DELETE | `/v1/sessions/{session_id}` | clear a session's history |
| POST | `/v1/facts` | `{user_id, text}` add a long-term fact |
| GET | `/v1/facts?user_id=&query=&limit=` | list or filter facts |

## Run

```bash
uv run faris-rag        # http://127.0.0.1:8102
curl -X POST localhost:8102/v1/ingest_dir -H 'content-type: application/json' -d '{}'
curl -X POST localhost:8102/v1/search -H 'content-type: application/json' \
  -d '{"query": "what ports do the services use", "top_k": 2}'
```

## Environment

Copy `rag/.env.example` to `rag/.env` to override defaults; the file is loaded automatically on startup (real shell env vars win).

| Variable | Default | Meaning |
| --- | --- | --- |
| `FARIS_RAG_PORT` | `8102` | listen port |
| `FARIS_RAG_CHROMA_DIR` | `rag/data/chroma` | Chroma persistent directory |
| `FARIS_RAG_EMBEDDING` | `hashing` | `hashing` (offline) or `openai` |
| `FARIS_RAG_EMBED_MODEL` | `text-embedding-3-small` | OpenAI embedding model |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | — | needed only for `openai` embeddings |
| `FARIS_RAG_DOCS_DIR` | `rag/docs` | default folder for `/v1/ingest_dir` |
| `FARIS_RAG_MEMORY_DB` | `rag/data/memory.db` | SQLite file for memory |
| `FARIS_RAG_MAX_MESSAGES` | `50` | messages kept per session |

## Notes

- The hashing embedder is deterministic, needs no model download and works offline for small/medium corpora. For better recall, set `FARIS_RAG_EMBEDDING=openai` (LlamaIndex `OpenAIEmbedding`, works with any OpenAI-compatible embeddings endpoint via `OPENAI_BASE_URL`) and re-ingest documents; switching embedding models requires re-ingesting into a fresh Chroma directory.
- Nodes carry `doc_id` / `title` metadata; replacing or deleting a document removes its Chroma chunks by metadata filter.
- Memory uses SQLite with WAL-friendly single connection guarded by a lock; fine for local/single-process use.

## Test

```bash
uv run pytest rag/tests
```
