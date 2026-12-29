from __future__ import annotations

from typing import Any, Dict, Optional

import httpx

from .config import Settings


class _Service:
    def __init__(self, base_url: str, http: httpx.Client):
        self.base_url = base_url.rstrip("/")
        self.http = http

    def _post(self, path: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            resp = self.http.post(self.base_url + path, json=payload)
        except httpx.HTTPError:
            return None
        if resp.status_code >= 400:
            return None
        try:
            return resp.json()
        except ValueError:
            return None

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        try:
            resp = self.http.get(self.base_url + path, params=params)
        except httpx.HTTPError:
            return None
        if resp.status_code >= 400:
            return None
        try:
            return resp.json()
        except ValueError:
            return None


class GatewayClient(_Service):
    def models(self) -> Optional[Dict[str, Any]]:
        return self._get("/v1/models")

    def check_input(self, text: str) -> Optional[Dict[str, Any]]:
        return self._post("/v1/check/input", {"text": text})

    def check_output(self, text: str) -> Optional[Dict[str, Any]]:
        return self._post("/v1/check/output", {"text": text})

    def trace(self, trace: Dict[str, Any]) -> None:
        self._post("/v1/traces", trace)


class RagClient(_Service):
    def search(self, query: str, top_k: int = 4) -> Optional[List[Dict[str, Any]]]:
        data = self._post("/v1/search", {"query": query, "top_k": top_k})
        return (data or {}).get("results") if data is not None else None

    def get_messages(self, session_id: str, limit: int = 20) -> Optional[List[Dict[str, Any]]]:
        data = self._get(f"/v1/sessions/{session_id}/messages", {"limit": limit})
        return (data or {}).get("messages") if data is not None else None

    def add_message(self, session_id: str, role: str, content: str) -> None:
        self._post(f"/v1/sessions/{session_id}/messages", {"role": role, "content": content})

    def get_facts(self, user_id: str, limit: int = 5) -> Optional[List[Dict[str, Any]]]:
        data = self._get("/v1/facts", {"user_id": user_id, "limit": limit})
        return (data or {}).get("facts") if data is not None else None


class Clients:
    def __init__(self, gateway_url: str, rag_url: str, timeout: float = 60.0):
        self._http = httpx.Client(timeout=httpx.Timeout(timeout, connect=1.0))
        self.gateway = GatewayClient(gateway_url, self._http)
        self.rag = RagClient(rag_url, self._http)

    @classmethod
    def from_env(cls) -> "Clients":
        settings = Settings.from_env()
        return cls(gateway_url=settings.gateway_url, rag_url=settings.rag_url)

    def close(self) -> None:
        self._http.close()
