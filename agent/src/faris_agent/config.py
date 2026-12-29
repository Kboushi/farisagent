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
    port: int = 8103
    gateway_url: str = "http://127.0.0.1:8101"
    rag_url: str = "http://127.0.0.1:8102"
    tools_workspace: str = ""
    search_proxy: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        load_env_file()
        return cls(
            port=int(os.getenv("FARIS_AGENT_PORT", "8103")),
            gateway_url=os.getenv("FARIS_GATEWAY_URL", "http://127.0.0.1:8101").rstrip("/"),
            rag_url=os.getenv("FARIS_RAG_URL", "http://127.0.0.1:8102").rstrip("/"),
            tools_workspace=os.getenv("FARIS_TOOLS_WORKSPACE", ""),
            search_proxy=(
                os.getenv("FARIS_AGENT_SEARCH_PROXY")
                or os.getenv("HTTPS_PROXY")
                or os.getenv("https_proxy")
                or ""
            ),
        )
