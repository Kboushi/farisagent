from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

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
    provider: str = "mock"
    fallback: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    thinking_model: str = ""
    api_keys: Tuple[str, ...] = ()
    rate_limit_rpm: int = 60
    request_timeout: float = 60.0
    evals_db: str = ""
    eval_target: str = "http://127.0.0.1:8103"
    port: int = 8101

    @classmethod
    def from_env(cls) -> "Settings":
        load_env_file()
        keys = tuple(k.strip() for k in os.getenv("FARIS_GATEWAY_API_KEYS", "").split(",") if k.strip())
        return cls(
            provider=os.getenv("FARIS_GATEWAY_PROVIDER", "mock").strip().lower() or "mock",
            fallback=os.getenv("FARIS_GATEWAY_FALLBACK", "").strip().lower(),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            thinking_model=os.getenv("FARIS_GATEWAY_THINKING_MODEL", "").strip(),
            api_keys=keys,
            rate_limit_rpm=int(os.getenv("FARIS_GATEWAY_RATE_LIMIT_RPM", "60")),
            request_timeout=float(os.getenv("FARIS_GATEWAY_TIMEOUT", "60")),
            evals_db=os.getenv("FARIS_GATEWAY_EVALS_DB", ""),
            eval_target=os.getenv("FARIS_AGENT_URL", "http://127.0.0.1:8103"),
            port=int(os.getenv("FARIS_GATEWAY_PORT", "8101")),
        )
