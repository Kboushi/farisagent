from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .agent import Agent, AgentError
from .clients import Clients
from .tools import describe_tools

__version__ = "0.3.0"


class ChatBody(BaseModel):
    message: str
    session_id: str = "default"
    user_id: str = "default"
    auto_approve: bool = False
    approved_tools: List[str] = Field(default_factory=list)
    model: str = "auto"
    thinking: bool = False
    web_search: bool = False
    request_id: str = ""


class CancelBody(BaseModel):
    request_id: str


def create_app(agent: Optional[Agent] = None) -> FastAPI:
    app = FastAPI(title="FarisAgent Agent", version=__version__)
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )
    if agent is None:
        agent = Agent(Clients.from_env())

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"status": "ok", "service": "agent"}

    @app.get("/v1/tools")
    def tools() -> Dict[str, Any]:
        return {"tools": describe_tools()}

    @app.get("/v1/models")
    def models() -> Dict[str, Any]:
        data = agent.clients.gateway.models() or {}
        return {"models": data.get("models", [])}

    tasks: Dict[str, asyncio.Task] = {}

    @app.post("/v1/agent/chat")
    async def chat(body: ChatBody) -> Dict[str, Any]:
        if not body.message.strip():
            raise HTTPException(status_code=422, detail="message is required")
        coro = agent.chat(
            message=body.message,
            session_id=body.session_id,
            user_id=body.user_id,
            auto_approve=body.auto_approve,
            approved_tools=body.approved_tools,
            model=body.model,
            thinking=body.thinking,
            web_search=body.web_search,
        )
        if not body.request_id:
            try:
                return await coro
            except AgentError as exc:
                raise HTTPException(status_code=exc.status, detail=str(exc))
        task = asyncio.create_task(coro)
        tasks[body.request_id] = task
        try:
            return await task
        except asyncio.CancelledError:
            raise HTTPException(status_code=499, detail="request cancelled")
        except AgentError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        finally:
            tasks.pop(body.request_id, None)

    @app.post("/v1/agent/cancel")
    async def cancel(body: CancelBody) -> Dict[str, Any]:
        task = tasks.get(body.request_id)
        if task is None or task.done():
            return {"cancelled": False}
        task.cancel()
        return {"cancelled": True}

    return app


app = create_app()
