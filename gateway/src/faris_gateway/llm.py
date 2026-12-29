"""LiteLLM model layer: Router with fallbacks and an offline deterministic mock provider."""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Tuple

import litellm
from litellm import CustomLLM, Router
from litellm.types.utils import (
    ChatCompletionMessageToolCall,
    Choices,
    Function,
    Message,
    ModelResponse,
    Usage,
)

from .config import Settings

PRIMARY_GROUP = "faris-default"
FALLBACK_GROUP = "faris-fallback"
THINKING_GROUP = "faris-thinking"
KNOWN_PROVIDERS = ("mock", "openai")

_MATH_EXPR = re.compile(r"\d[\d\s+\-*/().%]*")
_TIME_HINTS = ("time", "date", "clock", "时间", "几点", "日期")


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    other = len(text) - ascii_chars
    return max(1, ascii_chars // 4 + other)


def _content_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                parts.append(str(part.get("text") or ""))
            else:
                parts.append(str(part))
        return "".join(parts)
    return str(content)


def _mock_reply(messages: List[Dict[str, Any]], tools: List[Any]) -> Tuple[str, List[Dict[str, Any]], int, int, str]:
    """Deterministic offline behaviour for demos and tests.

    When tools are offered it can request `calculator` for arithmetic and
    `get_current_time` for time questions, and it reports back the last tool result.
    """
    prompt_tokens = sum(estimate_tokens(_content_text(m.get("content"))) for m in messages)
    tool_names = [t["function"]["name"] for t in tools if isinstance(t, dict) and isinstance(t.get("function"), dict)]

    last = messages[-1] if messages else {}
    if last.get("role") == "tool":
        raw = _content_text(last.get("content"))
        try:
            data = json.loads(raw)
            if data.get("ok"):
                text = f"Tool result: {json.dumps(data['result'], ensure_ascii=False)}"
            else:
                text = f"Tool error: {data.get('error')}"
        except (ValueError, KeyError, TypeError, AttributeError):
            text = f"Tool result: {raw}"
        return text, [], prompt_tokens, estimate_tokens(text), "stop"

    last_user = next(
        (_content_text(m.get("content")) for m in reversed(messages) if m.get("role") == "user"), ""
    )

    if "calculator" in tool_names:
        match = _MATH_EXPR.search(last_user)
        if match:
            expr = match.group(0).strip()
            if any(op in expr for op in "+-*/%") and len(expr) >= 3:
                return (
                    "",
                    [
                        {
                            "id": f"call_{uuid.uuid4().hex[:12]}",
                            "type": "function",
                            "function": {"name": "calculator", "arguments": json.dumps({"expression": expr}, ensure_ascii=False)},
                        }
                    ],
                    prompt_tokens,
                    20,
                    "tool_calls",
                )

    if "get_current_time" in tool_names and any(hint in last_user.lower() for hint in _TIME_HINTS):
        return (
            "",
            [
                {
                    "id": f"call_{uuid.uuid4().hex[:12]}",
                    "type": "function",
                    "function": {"name": "get_current_time", "arguments": json.dumps({"timezone": "UTC"})},
                }
            ],
            prompt_tokens,
            20,
            "tool_calls",
        )

    text = f"[mock] received: {last_user[:500]}"
    return text, [], prompt_tokens, estimate_tokens(text), "stop"


class MockLLM(CustomLLM):
    """LiteLLM custom provider `mock/mock-1`, so the whole stack runs offline."""

    def completion(
        self,
        model,
        messages,
        api_base=None,
        custom_prompt_dict=None,
        model_response=None,
        print_verbose=None,
        encoding=None,
        api_key=None,
        logging_obj=None,
        optional_params=None,
        **kwargs,
    ):
        plain = [m if isinstance(m, dict) else dict(m) for m in messages]
        tools = list((optional_params or {}).get("tools") or [])
        content, raw_calls, prompt_tokens, completion_tokens, finish_reason = _mock_reply(plain, tools)
        tool_calls = [
            ChatCompletionMessageToolCall(
                id=call["id"],
                type="function",
                function=Function(name=call["function"]["name"], arguments=call["function"]["arguments"]),
            )
            for call in raw_calls
        ]
        message = Message(role="assistant", content=content or None, tool_calls=tool_calls or None)
        model_response.model = "mock-1"
        model_response.choices = [Choices(message=message, finish_reason=finish_reason)]
        model_response.usage = Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        )
        return model_response


def _register_mock_provider() -> None:
    litellm.custom_provider_map = [{"provider": "mock", "custom_handler": MockLLM()}]


def has_thinking(settings: Settings) -> bool:
    """True when a real (non-mock) thinking model group can be served."""
    return bool(settings.thinking_model) and settings.provider in ("openai", "")


def _deployment(name: str, group: str, settings: Settings, model: str = "") -> Dict[str, Any]:
    if name == "mock":
        return {
            "model_name": group,
            "litellm_params": {"model": "mock/mock-1"},
            "model_info": {"id": "mock-1"},
        }
    chosen = model or settings.openai_model
    params: Dict[str, Any] = {"model": f"openai/{chosen}", "api_key": settings.openai_api_key or "not-needed"}
    if settings.openai_base_url:
        params["api_base"] = settings.openai_base_url
    return {"model_name": group, "litellm_params": params, "model_info": {"id": chosen}}


def build_router(settings: Settings) -> Router | None:
    """Build a LiteLLM Router for the configured provider chain."""
    _register_mock_provider()
    primary = settings.provider if settings.provider in KNOWN_PROVIDERS else ""
    fallback = settings.fallback if settings.fallback in KNOWN_PROVIDERS else ""
    if not primary and fallback:
        primary, fallback = fallback, ""
    if not primary:
        return None

    model_list = [_deployment(primary, PRIMARY_GROUP, settings)]
    fallbacks = []
    if fallback:
        model_list.append(_deployment(fallback, FALLBACK_GROUP, settings))
        fallbacks = [{PRIMARY_GROUP: [FALLBACK_GROUP]}]
    if has_thinking(settings):
        model_list.append(_deployment(primary, THINKING_GROUP, settings, model=settings.thinking_model))
    return Router(
        model_list=model_list,
        fallbacks=fallbacks,
        num_retries=0,
        enable_pre_call_checks=False,
        timeout=settings.request_timeout,
    )
