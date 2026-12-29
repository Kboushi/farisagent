from __future__ import annotations

import copy
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional

from litellm import Router

from .config import Settings
from .llm import FALLBACK_GROUP, KNOWN_PROVIDERS, PRIMARY_GROUP, THINKING_GROUP, build_router, has_thinking


class GatewayError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class RateLimiter:
    def __init__(self, rpm: int):
        self.rpm = rpm
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.rpm <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > 60.0:
                hits.popleft()
            if len(hits) >= self.rpm:
                return False
            hits.append(now)
            return True


_PASSTHROUGH_KEYS = ("messages", "tools", "tool_choice", "temperature", "max_tokens", "top_p", "stop")


class Gateway:
    """Thin governance wrapper around a LiteLLM Router."""

    def __init__(self, settings: Settings, router: Optional[Router] = None):
        self.settings = settings
        self.providers = sorted({n for n in (settings.provider, settings.fallback) if n in KNOWN_PROVIDERS})
        self.router = router if router is not None else build_router(settings)
        self.model_groups = [PRIMARY_GROUP]
        if has_thinking(settings):
            self.model_groups.append(THINKING_GROUP)
        self.limiter = RateLimiter(settings.rate_limit_rpm)
        self._lock = threading.Lock()
        self._usage: Dict[str, Any] = {
            "requests": 0,
            "errors": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "by_provider": {},
        }

    def check_auth(self, api_key: str) -> bool:
        return not self.settings.api_keys or api_key in self.settings.api_keys

    def chat(self, payload: Dict[str, Any], api_key: str) -> Dict[str, Any]:
        key = api_key or "anonymous"
        if not self.limiter.allow(key):
            raise GatewayError(429, f"rate limit exceeded ({self.settings.rate_limit_rpm} requests/min)")
        if self.router is None:
            raise GatewayError(503, "no LLM provider configured")

        params = {k: payload[k] for k in _PASSTHROUGH_KEYS if payload.get(k) is not None}
        if not params.get("tools"):
            params.pop("tools", None)
            params.pop("tool_choice", None)

        requested = str(payload.get("model") or "").strip()
        group = PRIMARY_GROUP
        if requested in self.model_groups:
            group = requested
        elif requested and requested == self.settings.thinking_model:
            group = THINKING_GROUP

        try:
            resp = self.router.completion(model=group, **params)
        except Exception as exc:
            with self._lock:
                self._usage["errors"] += 1
            raise GatewayError(502, f"all providers failed: {exc}") from exc

        choice = (resp.choices or [None])[0]
        msg = getattr(choice, "message", None)
        content = getattr(msg, "content", None) or ""
        tool_calls: List[Dict[str, Any]] = []
        for tc in getattr(msg, "tool_calls", None) or []:
            fn = getattr(tc, "function", None)
            tool_calls.append(
                {
                    "id": getattr(tc, "id", None) or f"call_{uuid.uuid4().hex[:12]}",
                    "type": "function",
                    "function": {
                        "name": getattr(fn, "name", ""),
                        "arguments": getattr(fn, "arguments", "{}"),
                    },
                }
            )
        message: Dict[str, Any] = {"role": "assistant", "content": content}
        if tool_calls:
            message["tool_calls"] = tool_calls
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:
            message["reasoning"] = reasoning

        usage = getattr(resp, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total_tokens = int(getattr(usage, "total_tokens", 0) or prompt_tokens + completion_tokens)

        hidden = getattr(resp, "_hidden_params", None) or {}
        used_provider = hidden.get("custom_llm_provider") or str(hidden.get("litellm_model_name") or "").split("/")[0]
        used_provider = used_provider or self.settings.provider
        model_name = hidden.get("model_id") or getattr(resp, "model", None) or used_provider
        finish_reason = getattr(choice, "finish_reason", None) or ("tool_calls" if tool_calls else "stop")

        with self._lock:
            self._usage["requests"] += 1
            self._usage["prompt_tokens"] += prompt_tokens
            self._usage["completion_tokens"] += completion_tokens
            self._usage["total_tokens"] += total_tokens
            bucket = self._usage["by_provider"].setdefault(
                used_provider, {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0}
            )
            bucket["requests"] += 1
            bucket["prompt_tokens"] += prompt_tokens
            bucket["completion_tokens"] += completion_tokens

        return {
            "id": getattr(resp, "id", None) or f"chatcmpl-{uuid.uuid4().hex[:16]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model_name,
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": finish_reason,
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
            },
        }

    def usage_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._usage)
