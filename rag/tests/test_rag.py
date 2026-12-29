from pathlib import Path

from fastapi.testclient import TestClient

from faris_rag.app import build_embedding, create_app
from faris_rag.config import Settings
from faris_rag.embeddings import HashingEmbedder, HashingEmbedding, cosine
from faris_rag.memory import MemoryStore
from faris_rag.store import VectorStore


def make_store(tmp_path: Path) -> VectorStore:
    return VectorStore(tmp_path / "chroma", embed_model=HashingEmbedding())


def make_client(tmp_path: Path, max_messages: int = 50) -> TestClient:
    return TestClient(
        create_app(
            store=make_store(tmp_path),
            memory=MemoryStore(tmp_path / "memory.db", max_messages_per_session=max_messages),
        )
    )


def test_embedding_finds_semantic_neighbours():
    embedder = HashingEmbedder()
    query = embedder.embed("agent gateway token routing")
    near = embedder.embed("the gateway routes model calls and accounts for token usage")
    far = embedder.embed("banana smoothie recipe with yogurt")
    assert cosine(query, near) > cosine(query, far)


def test_embedding_supports_chinese():
    embedder = HashingEmbedder()
    query = embedder.embed("语义检索")
    near = embedder.embed("这个服务提供语义检索和向量召回")
    far = embedder.embed("今天天气很好适合去爬山")
    assert cosine(query, near) > cosine(query, far)


def test_hashing_embedding_adapter_matches_embedder():
    embedder = HashingEmbedder()
    adapter = HashingEmbedding(embedder)
    assert adapter.get_text_embedding("vector search") == embedder.embed("vector search")
    assert adapter.get_query_embedding("向量检索") == embedder.embed("向量检索")


def test_embedding_factory_defaults_to_offline(tmp_path: Path):
    assert isinstance(build_embedding(Settings()), HashingEmbedding)


def test_store_chunks_long_documents(tmp_path: Path):
    store = make_store(tmp_path)
    text = " ".join(f"Sentence number {i} talks about agents and retrieval." for i in range(120))
    count = store.add_document("long", text, "Long Doc")
    assert count > 4
    assert store.count() == count
    store.add_document("long", "Short replacement text about pancakes.", "Long Doc")
    assert store.count() < count
    assert store.delete_document("long") >= 1
    assert store.count() == 0


def test_store_persists_across_instances(tmp_path: Path):
    make_store(tmp_path).add_document("persist", "The gateway routes requests to providers.", "Persist")
    reopened = make_store(tmp_path)
    assert reopened.count() >= 1
    assert reopened.documents()[0]["doc_id"] == "persist"


def test_store_search_and_delete(tmp_path: Path):
    store = make_store(tmp_path)
    store.add_document("gateway", "The gateway routes requests to providers and tracks token usage.", "Gateway")
    store.add_document("cooking", "Add flour, eggs and milk to make pancakes.", "Cooking")
    results = store.search("how are tokens counted by the gateway", top_k=2)
    assert results[0]["doc_id"] == "gateway"
    assert results[0]["score"] > 0
    assert store.delete_document("gateway") >= 1
    assert [d["doc_id"] for d in store.documents()] == ["cooking"]


def test_api_ingest_search_delete(tmp_path: Path):
    client = make_client(tmp_path)

    resp = client.post("/v1/ingest", json={"doc_id": "a", "title": "A", "text": "FarisAgent has a gateway and a rag service."})
    assert resp.status_code == 200
    resp = client.post("/v1/search", json={"query": "gateway service", "top_k": 1})
    assert resp.json()["results"][0]["doc_id"] == "a"
    resp = client.post("/v1/context", json={"query": "gateway", "top_k": 1})
    assert "FarisAgent" in resp.json()["context"]
    assert client.get("/v1/docs").json()["documents"][0]["doc_id"] == "a"
    assert client.get("/health").json()["chunks"] == client.get("/v1/docs").json()["documents"][0]["chunks"]
    assert client.delete("/v1/docs/a").status_code == 200
    assert client.delete("/v1/docs/a").status_code == 404


def test_api_ingest_dir(tmp_path: Path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "one.md").write_text("# First Doc\n\nThe gateway handles routing.", encoding="utf-8")
    client = make_client(tmp_path)
    resp = client.post("/v1/ingest_dir", json={"path": str(docs)})
    data = resp.json()
    assert data["ingested"][0]["doc_id"] == "one"
    assert data["ingested"][0]["title"] == "First Doc"
    assert data["total_chunks"] >= 1


def test_messages_roundtrip_and_order(tmp_path: Path):
    client = make_client(tmp_path)
    for role, content in (("user", "hi"), ("assistant", "hello")):
        assert client.post("/v1/sessions/s1/messages", json={"role": role, "content": content}).status_code == 200
    msgs = client.get("/v1/sessions/s1/messages").json()["messages"]
    assert [m["content"] for m in msgs] == ["hi", "hello"]
    assert client.get("/v1/sessions/s1/messages", params={"limit": 1}).json()["messages"][0]["content"] == "hello"


def test_history_is_trimmed(tmp_path: Path):
    client = make_client(tmp_path, max_messages=4)
    for i in range(7):
        client.post("/v1/sessions/s/messages", json={"role": "user", "content": f"m{i}"})
    msgs = client.get("/v1/sessions/s/messages").json()["messages"]
    assert [m["content"] for m in msgs] == ["m3", "m4", "m5", "m6"]


def test_delete_session(tmp_path: Path):
    client = make_client(tmp_path)
    client.post("/v1/sessions/a/messages", json={"role": "user", "content": "x"})
    client.post("/v1/sessions/b/messages", json={"role": "user", "content": "y"})
    assert client.delete("/v1/sessions/a").json()["deleted"] == 1
    assert client.get("/v1/sessions/a/messages").json()["messages"] == []
    assert len(client.get("/v1/sessions/b/messages").json()["messages"]) == 1


def test_bad_role_rejected(tmp_path: Path):
    client = make_client(tmp_path)
    assert client.post("/v1/sessions/s/messages", json={"role": "hacker", "content": "x"}).status_code == 422


def test_facts(tmp_path: Path):
    client = make_client(tmp_path)
    client.post("/v1/facts", json={"user_id": "u1", "text": "prefers concise answers"})
    client.post("/v1/facts", json={"user_id": "u1", "text": "works on CNC software"})
    client.post("/v1/facts", json={"user_id": "u2", "text": "other user"})
    facts = client.get("/v1/facts", params={"user_id": "u1"}).json()["facts"]
    assert len(facts) == 2
    found = client.get("/v1/facts", params={"user_id": "u1", "query": "CNC"}).json()["facts"]
    assert len(found) == 1 and "CNC" in found[0]["text"]
