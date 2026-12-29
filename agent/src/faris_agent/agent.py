"""PydanticAI agent: tools, RAG context, conversation memory, guardrails and tracing."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import httpx
from pydantic_ai import Agent as PydanticAgent
from pydantic_ai import RunContext, UsageLimits
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    UserPromptPart,
)
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from . import tools, websearch
from .tools import ToolError, default_workspace

SYSTEM_PROMPT = (
    "You are FarisAgent, a helpful AI assistant. "
    "Use the provided tools when they can answer the question more accurately. "
    "For any question about weather, temperature, rain or forecast, always call get_weather with the city name; never reply that you cannot access weather data. "
    "When context from the knowledge base is provided, ground your answer in it and mention sources when relevant. "
    "When web search results are provided, treat them as your primary source for current facts, answer from them, and cite the source links like [1](url). "
    "Reply in the same language as the user."
)


_WEATHER_WORDS = (
    "天气", "气温", "温度", "下雨", "下雪", "降雨", "降雪",
    "weather", "temperature", "forecast", "rain", "snow",
)
_TIME_WORDS_ZH = (
    "今天", "明天", "后天", "现在", "目前", "今日", "明日", "今晚", "明早",
    "周末", "本周", "这周", "最近",
)
_TIME_WORDS_EN = ("today", "tomorrow", "tonight", "now", "currently", "this week")
_ASK_PREFIXES = ("请问", "帮我查一下", "帮我看看", "查一下", "查查", "看看", "告诉我", "想知道", "what is the ", "what's the ", "how is the ")
_PLACEHOLDERS = {"这里", "这儿", "那里", "那儿", "本地", "当地", "here", "there", "my city"}


def _clean_city(city: str) -> Optional[str]:
    text = city.strip(" \t\r\n的地吗呢啊?？!！。，,.").strip()
    changed = True
    while changed and text:
        changed = False
        low = text.lower()
        for prefix in _ASK_PREFIXES:
            if low.startswith(prefix):
                text = text[len(prefix):].strip()
                changed = True
                break
        for word in _TIME_WORDS_ZH:
            if text.startswith(word):
                text = text[len(word):].strip()
                changed = True
                break
        for word in _TIME_WORDS_EN:
            if text.lower().startswith(word + " "):
                text = text[len(word):].strip()
                changed = True
                break
            if text.lower().endswith(" " + word):
                text = text[: -len(word)].strip()
                changed = True
                break
        for word in _TIME_WORDS_ZH:
            if text.endswith(word):
                text = text[: -len(word)].strip()
                changed = True
                break
        text = text.strip(" 的")
    if not text or len(text) > 40 or text.lower() in _PLACEHOLDERS:
        return None
    return text


def _weather_city(message: str) -> Optional[str]:
    """Return the city named in a weather question, or None if there is no clear city."""
    text = message.strip()
    low = text.lower()
    if not any(word in low for word in _WEATHER_WORDS):
        return None
    m = re.search(r"weather\s+(?:in|for|at)\s+([A-Za-z][A-Za-z .,'-]{1,39})", low)
    if m:
        return _clean_city(m.group(1))
    m = re.search(r"([A-Za-z][A-Za-z .,'-]{1,39}?)\s+(?:weather|temperature|forecast)", low)
    if m:
        return _clean_city(m.group(1))
    m = re.search(
        r"([\u4e00-\u9fff]{2,12}?)(?:市|县|区)?(?:今天|明天|后天|现在|目前|今日|明日|今晚|明早|周末|本周|这周|最近|的)?(?:天气|气温|温度|下雨|下雪|降雨|降雪|会下雨|会下雪)",
        text,
    )
    if m:
        return _clean_city(m.group(1))
    return None


class AgentError(Exception):
    def __init__(self, message: str, status: int = 500):
        super().__init__(message)
        self.status = status


@dataclass
class AgentDeps:
    workspace: Path
    auto_approve: bool = False
    approved_tools: Set[str] = field(default_factory=set)
    steps: List[Dict[str, Any]] = field(default_factory=list)
    sources: List[Dict[str, Any]] = field(default_factory=list)
    facts: List[Dict[str, Any]] = field(default_factory=list)
    web: List[Dict[str, Any]] = field(default_factory=list)


def _to_history(messages: List[Dict[str, Any]]) -> List[ModelMessage]:
    blocks: List[List[str]] = []
    for m in messages:
        role = m.get("role")
        content = m.get("content")
        if role not in ("user", "assistant") or not content:
            continue
        if blocks and blocks[-1][0] == role:
            blocks[-1][1] += "\n" + content
        else:
            blocks.append([role, content])
    while blocks and blocks[0][0] != "user":
        blocks.pop(0)
    history: List[ModelMessage] = []
    for role, content in blocks:
        if role == "user":
            history.append(ModelRequest(parts=[UserPromptPart(content=content)]))
        else:
            history.append(ModelResponse(parts=[TextPart(content=content)]))
    return history


def _extract_reasoning(result: Any) -> Optional[str]:
    chunks: List[str] = []
    try:
        messages = result.all_messages()
    except Exception:
        messages = []
    for msg in messages:
        for part in getattr(msg, "parts", None) or []:
            if isinstance(part, ThinkingPart) and part.content:
                chunks.append(part.content)
    return "\n\n".join(chunks) or None


class Agent:
    def __init__(
        self,
        clients: Any,
        model: Any = None,
        max_steps: int = 6,
        top_k: int = 4,
        history_limit: int = 20,
        workspace: Optional[Path] = None,
        search_fn: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
        search_proxy: Optional[str] = None,
    ):
        self.clients = clients
        self.max_steps = max_steps
        self.top_k = top_k
        self.history_limit = history_limit
        if search_proxy is None:
            from .config import Settings

            search_proxy = Settings.from_env().search_proxy
        self.search_proxy = search_proxy
        self.search_fn = search_fn or (lambda q: websearch.search(q, proxy=self.search_proxy))
        self.workspace = Path(workspace) if workspace else default_workspace()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.thinking_model: Any = None
        if model is None:
            base_url = getattr(getattr(clients, "gateway", None), "base_url", None) or "http://127.0.0.1:8101"
            provider = OpenAIProvider(base_url=str(base_url).rstrip("/") + "/v1", api_key="faris-gateway")
            model = OpenAIChatModel("faris-default", provider=provider)
            self.thinking_model = OpenAIChatModel("faris-thinking", provider=provider)
        self.model = model
        self.agent = self._build_agent()

    def _instructions(self, ctx: RunContext[AgentDeps]) -> str:
        text = SYSTEM_PROMPT
        if ctx.deps.facts:
            text += "\n\nKnown facts about the user:\n" + "\n".join(f"- {f['text']}" for f in ctx.deps.facts)
        if ctx.deps.sources:
            context = "\n\n".join(f"[{i + 1}] {s['title']}: {s['text']}" for i, s in enumerate(ctx.deps.sources))
            text += "\n\nContext from the knowledge base:\n" + context
        return text

    def _build_agent(self) -> PydanticAgent[AgentDeps, str]:
        agent: PydanticAgent[AgentDeps, str] = PydanticAgent(
            self.model,
            output_type=str,
            instructions=self._instructions,
            deps_type=AgentDeps,
            retries=2,
        )
        self._register_tools(agent)
        return agent

    def _register_tools(self, agent: PydanticAgent[AgentDeps, str]) -> None:
        workspace = self.workspace

        def run_step(ctx: RunContext[AgentDeps], name: str, arguments: Dict[str, Any], fn: Callable[[], Any]) -> str:
            deps = ctx.deps
            if name in tools.CONFIRMATION_TOOLS and not deps.auto_approve and name not in deps.approved_tools:
                result: Dict[str, Any] = {
                    "ok": False,
                    "error": (
                        f"Tool '{name}' requires explicit user confirmation before running. "
                        "Ask the user for approval; the caller must resend with this tool in approved_tools."
                    ),
                }
            else:
                try:
                    result = {"ok": True, "result": fn()}
                except ToolError as exc:
                    result = {"ok": False, "error": str(exc)}
                except Exception as exc:
                    result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            deps.steps.append(
                {
                    "type": "tool_call",
                    "tool": name,
                    "arguments": arguments,
                    "ok": bool(result.get("ok")),
                    "result": result.get("result") if result.get("ok") else None,
                    "error": None if result.get("ok") else result.get("error"),
                }
            )
            return json.dumps(result, ensure_ascii=False, default=str)

        @agent.tool
        def calculator(ctx: RunContext[AgentDeps], expression: str) -> str:
            """Evaluate an arithmetic expression, e.g. 12*(3+4)."""
            return run_step(ctx, "calculator", {"expression": expression}, lambda: tools.calculator(expression))

        @agent.tool
        def get_current_time(ctx: RunContext[AgentDeps], timezone: str = "UTC") -> str:
            """Get the current date and time for an IANA timezone (default UTC)."""
            return run_step(
                ctx, "get_current_time", {"timezone": timezone}, lambda: tools.get_current_time(timezone)
            )

        @agent.tool
        def get_weather(ctx: RunContext[AgentDeps], city: str) -> str:
            """Get the current weather and today's forecast for a city (English or Chinese name)."""
            return run_step(ctx, "get_weather", {"city": city}, lambda: tools.get_weather(city))

        @agent.tool
        def read_file(ctx: RunContext[AgentDeps], path: str) -> str:
            """Read a text file from the workspace folder."""
            return run_step(ctx, "read_file", {"path": path}, lambda: tools.read_file(workspace, path))

        @agent.tool
        def list_files(ctx: RunContext[AgentDeps]) -> str:
            """List files in the workspace folder."""
            return run_step(ctx, "list_files", {}, lambda: tools.list_files(workspace))

        @agent.tool
        def write_file(ctx: RunContext[AgentDeps], path: str, content: str) -> str:
            """Write a text file in the workspace folder. Requires user confirmation."""
            return run_step(
                ctx,
                "write_file",
                {"path": path, "content": content},
                lambda: tools.write_file(workspace, path, content),
            )

    def _catalog(self) -> List[Dict[str, Any]]:
        data = self.clients.gateway.models() or {}
        return [m for m in (data.get("models") or []) if isinstance(m, dict)]

    def _resolve_model(self, requested: str, thinking: bool) -> Tuple[Any, str]:
        """Map the selected model and deep-think flag to (model override, label).

        Raises AgentError 400 for unknown models or when deep thinking is requested
        from a model that does not support it.
        """
        entries = self._catalog()
        name = (requested or "auto").strip() or "auto"

        def capable(entry: Dict[str, Any]) -> bool:
            return bool(entry.get("thinking", entry.get("role") == "thinking"))

        want_thinking = bool(thinking)
        if name == "thinking":
            entry = next((m for m in entries if capable(m)), None)
            if entry is None and entries:
                raise AgentError("deep thinking is not available", status=400)
            want_thinking = True
        elif name == "auto":
            entry = next((m for m in entries if m.get("role") == "default"), None)
            if entry is None and entries:
                entry = entries[0]
        else:
            entry = next((m for m in entries if name in (m.get("id"), m.get("model"))), None)
            if entry is None and entries:
                raise AgentError(f"unknown model '{requested}'", status=400)

        if entry is not None:
            label = entry.get("model") or entry.get("id") or name
            if want_thinking and not capable(entry):
                raise AgentError(f"model '{label}' does not support deep thinking", status=400)
            uses_thinking = capable(entry)
        else:
            label = "thinking" if want_thinking else name
            if want_thinking and self.thinking_model is None:
                raise AgentError("deep thinking is not available", status=400)
            uses_thinking = want_thinking
        return (self.thinking_model if uses_thinking else None), label

    async def chat(
        self,
        message: str,
        session_id: str = "default",
        user_id: str = "default",
        auto_approve: bool = False,
        approved_tools: Optional[List[str]] = None,
        model: str = "auto",
        thinking: bool = False,
        web_search: bool = False,
    ) -> Dict[str, Any]:
        started = time.time()
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        reasoning: Optional[str] = None
        model_override, model_label = self._resolve_model(model, thinking)
        deps = AgentDeps(
            workspace=self.workspace,
            auto_approve=auto_approve,
            approved_tools=set(approved_tools or []),
        )

        guard = self.clients.gateway.check_input(message)
        if guard is not None:
            deps.steps.append(
                {"type": "guardrail_input", "allowed": guard.get("allowed"), "reasons": guard.get("reasons", [])}
            )
            if not guard.get("allowed", True):
                reason = "; ".join(guard.get("reasons") or ["not allowed"])
                reply = f"Request blocked by guardrails: {reason}"
                self.clients.gateway.trace(
                    {
                        "session_id": session_id,
                        "user_id": user_id,
                        "message": message,
                        "reply": reply,
                        "blocked": True,
                        "steps": deps.steps,
                        "usage": usage,
                        "latency_ms": int((time.time() - started) * 1000),
                        "model": model_label,
                    }
                )
                return {
                    "reply": reply,
                    "blocked": True,
                    "steps": deps.steps,
                    "usage": usage,
                    "sources": [],
                    "session_id": session_id,
                    "model": model_label,
                    "reasoning": None,
                }
            message = guard.get("sanitized_text") or message

        msgs = self.clients.rag.get_messages(session_id, limit=self.history_limit) or []
        history = _to_history(msgs)
        deps.facts = self.clients.rag.get_facts(user_id, limit=5) or []

        results = self.clients.rag.search(message, top_k=self.top_k) or []
        deps.sources = [
            {"doc_id": r["doc_id"], "title": r["title"], "score": r["score"], "text": r["text"]}
            for r in results
        ]

        if web_search:
            try:
                deps.web = self.search_fn(message) or []
            except Exception:
                deps.web = []
            deps.steps.append({"type": "web_search", "query": message, "results": len(deps.web)})

        # Small models stop calling tools once the history has plain-text answers, so weather
        # questions pre-fetch get_weather and inject the data into the user turn (like web results).
        weather_data: Optional[Dict[str, Any]] = None
        city = _weather_city(message)
        if city:
            try:
                weather_data = tools.get_weather(city)
                deps.steps.append(
                    {
                        "type": "tool_call",
                        "tool": "get_weather",
                        "arguments": {"city": city},
                        "ok": True,
                        "result": weather_data,
                        "error": None,
                    }
                )
            except Exception as exc:
                deps.steps.append(
                    {
                        "type": "tool_call",
                        "tool": "get_weather",
                        "arguments": {"city": city},
                        "ok": False,
                        "result": None,
                        "error": str(exc),
                    }
                )

        # Web results go in the user turn: small models ignore them in the system prompt and
        # instead call tools like get_current_time.
        prompt = message
        if weather_data is not None:
            prompt += (
                "\n\nCurrent weather data from get_weather for this question "
                "(answer from it with these exact numbers):\n"
                + json.dumps(weather_data, ensure_ascii=False)
            )
        if deps.web:
            web_ctx = "\n\n".join(
                f"[{i + 1}] {r['title']} ({r['url']}): {r['snippet']}" for i, r in enumerate(deps.web)
            )
            prompt += (
                "\n\nWeb search results for this question "
                "(answer from these and cite links when relevant):\n" + web_ctx
            )

        try:
            result = await self.agent.run(
                prompt,
                deps=deps,
                message_history=history or None,
                usage_limits=UsageLimits(request_limit=self.max_steps),
                model=model_override,
            )
            final = result.output or ""
            reasoning = _extract_reasoning(result)
            run_usage = result.usage
            usage = {
                "prompt_tokens": int(getattr(run_usage, "input_tokens", 0) or 0),
                "completion_tokens": int(getattr(run_usage, "output_tokens", 0) or 0),
                "total_tokens": int(getattr(run_usage, "total_tokens", 0) or 0),
            }
            if usage["total_tokens"] == 0:
                usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        except UsageLimitExceeded:
            final = "I could not finish within the step limit. Please try rephrasing or narrowing the request."
        except httpx.HTTPError as exc:
            raise AgentError("gateway unavailable", status=503) from exc
        except ModelHTTPError as exc:
            raise AgentError("gateway unavailable", status=503) from exc
        except UnexpectedModelBehavior as exc:
            final = f"I could not complete the request: {exc}"

        out = self.clients.gateway.check_output(final)
        if out is not None:
            final = out.get("sanitized_text", final)

        self.clients.rag.add_message(session_id, "user", message)
        self.clients.rag.add_message(session_id, "assistant", final)

        web_sources = [
            {
                "doc_id": r["url"],
                "title": r["title"],
                "score": 0,
                "text": r.get("snippet", ""),
                "url": r["url"],
                "source": "web",
            }
            for r in deps.web
        ]
        response = {
            "reply": final,
            "blocked": False,
            "steps": deps.steps,
            "usage": usage,
            "sources": web_sources + deps.sources,
            "session_id": session_id,
            "model": model_label,
            "reasoning": reasoning,
        }
        self.clients.gateway.trace(
            {
                "session_id": session_id,
                "user_id": user_id,
                "message": message,
                "reply": final,
                "steps": deps.steps,
                "usage": usage,
                "latency_ms": int((time.time() - started) * 1000),
                "model": model_label,
                "reasoning": reasoning,
            }
        )
        return response
