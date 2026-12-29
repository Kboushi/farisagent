from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Optional

from fastapi import Body, FastAPI, Header, HTTPException
from pydantic import BaseModel

from .config import Settings
from .evals import TraceStore, run_cases
from .gateway import Gateway, GatewayError
from .guardrails import check_input, check_output, check_tool
from .llm import PRIMARY_GROUP, THINKING_GROUP

__version__ = "0.3.0"
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TextBody(BaseModel):
    text: str


class ToolCheckBody(BaseModel):
    tool: str
    arguments: Dict[str, Any] = {}
    allowed_tools: Optional[list] = None
    blocked_tools: Optional[list] = None


class RunBody(BaseModel):
    cases: list
    target_url: Optional[str] = None


def create_app(
    settings: Optional[Settings] = None,
    gateway: Optional[Gateway] = None,
    trace_store: Optional[TraceStore] = None,
    post_fn: Optional[Callable[..., Any]] = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    gateway = gateway or Gateway(settings)
    if trace_store is None:
        db_path = Path(settings.evals_db) if settings.evals_db else PROJECT_ROOT / "data" / "evals.db"
        trace_store = TraceStore(db_path)
    app = FastAPI(title="FarisAgent Gateway", version=__version__)

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"status": "ok", "service": "gateway", "provider": settings.provider}

    @app.get("/v1/models")
    def models() -> Dict[str, Any]:
        primary_model = "mock-1" if settings.provider == "mock" else settings.openai_model
        entries = [{"id": PRIMARY_GROUP, "model": primary_model, "role": "default", "thinking": False}]
        if THINKING_GROUP in gateway.model_groups:
            entries.append(
                {"id": THINKING_GROUP, "model": settings.thinking_model, "role": "thinking", "thinking": True}
            )
        return {
            "default_provider": settings.provider,
            "fallback_provider": settings.fallback or None,
            "providers": gateway.providers,
            "models": entries,
        }

    @app.post("/v1/chat/completions")
    def chat_completions(
        body: Dict[str, Any] = Body(...),
        authorization: str = Header(default=""),
    ) -> Dict[str, Any]:
        key = authorization[7:].strip() if authorization.lower().startswith("bearer ") else authorization.strip()
        if not gateway.check_auth(key):
            raise HTTPException(status_code=401, detail="invalid api key")
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            raise HTTPException(status_code=422, detail="messages must be a non-empty list")
        try:
            return gateway.chat(body, key)
        except GatewayError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message)

    @app.get("/v1/usage")
    def usage() -> Dict[str, Any]:
        return gateway.usage_snapshot()

    @app.post("/v1/check/input")
    def input_check(body: TextBody) -> Dict[str, Any]:
        return check_input(body.text)

    @app.post("/v1/check/output")
    def output_check(body: TextBody) -> Dict[str, Any]:
        return check_output(body.text)

    @app.post("/v1/check/tool")
    def tool_check(body: ToolCheckBody) -> Dict[str, Any]:
        return check_tool(body.tool, body.arguments, body.allowed_tools, body.blocked_tools)

    @app.post("/v1/traces")
    def add_trace(trace: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        return {"id": trace_store.add(trace)}

    @app.get("/v1/traces")
    def list_traces(limit: int = 50) -> Dict[str, Any]:
        return {"traces": trace_store.list(limit=limit)}

    @app.get("/v1/stats")
    def stats() -> Dict[str, Any]:
        return trace_store.stats()

    @app.post("/v1/runs")
    def run(body: RunBody) -> Dict[str, Any]:
        target = body.target_url or settings.eval_target
        return run_cases(body.cases, target, post_fn=post_fn)

    return app


app = create_app()
