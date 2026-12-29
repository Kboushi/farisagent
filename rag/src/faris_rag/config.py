from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_env_file(path: Path = PROJECT_ROOT / ".env") -> None:
    """Load KEY=VALUE pairs from this project's .env without overriding real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class Settings:
    port: int = 8102
    chroma_dir: str = ""
    docs_dir: str = ""
    memory_db: str = ""
    max_messages: int = 50
    embedding: str = "hashing"
    embed_model: str = "text-embedding-3-small"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"

    @classmethod
    def from_env(cls) -> "Settings":
        load_env_file()
        return cls(
            port=int(os.getenv("FARIS_RAG_PORT", "8102")),
            chroma_dir=os.getenv("FARIS_RAG_CHROMA_DIR", ""),
            docs_dir=os.getenv("FARIS_RAG_DOCS_DIR", ""),
            memory_db=os.getenv("FARIS_RAG_MEMORY_DB", ""),
            max_messages=int(os.getenv("FARIS_RAG_MAX_MESSAGES", "50") or "50"),
            embedding=os.getenv("FARIS_RAG_EMBEDDING", "hashing").strip().lower() or "hashing",
            embed_model=os.getenv("FARIS_RAG_EMBED_MODEL", "text-embedding-3-small") or "text-embedding-3-small",
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1") or "https://api.openai.com/v1",
        )
