# FarisAgent

FarisAgent is a local-first AI agent platform split into four projects. Each one lives in its own project folder under `farisagent/` and can run on its own.

## Projects

| Project | Role |
| --- | --- |
| gateway | Governance layer: one OpenAI-compatible LLM endpoint with routing, fallback, rate limits, token accounting, guardrails and evals (traces + stats + eval runs) |
| rag | Retrieval and memory on LlamaIndex + Chroma: ingest, chunk, embed, vector search, context retrieval, plus SQLite conversation history and user facts |
| agent | Agent brain on PydanticAI: model loop, sandboxed tools, RAG injection, memory, confirmation gate |
| ui | Chat interface: web app, installable PWA for mobile, and native desktop shell |

## Ports and default services

| Service | Port | Default URL |
| --- | --- | --- |
| gateway | 8101 | http://127.0.0.1:8101 |
| rag | 8102 | http://127.0.0.1:8102 |
| agent | 8103 | http://127.0.0.1:8103 |
| ui | 8108 | http://127.0.0.1:8108 |

## Architecture

```
                    ui (:8108)  web / PWA / desktop
                         |
                         v
                     agent (:8103)
                 +-------+-------+
                 |               |
                 v               v
          gateway (:8101)    rag (:8102)
          chat + check +     search + context +
          traces + evals     sessions + facts
                 |
                 v
        LLM provider (mock / OpenAI-compatible)
```

Tools run in-process inside the agent. The agent degrades gracefully: if rag is not running, retrieval and memory are skipped (the gateway and its guardrails still apply). The gateway is required.

## Quick start

Prerequisites: Python 3.11+ (3.12 recommended) and [uv](https://docs.astral.sh/uv/).

```bash
cd farisagent
uv sync --all-extras

# start all four services in one terminal
uv run python scripts/dev.py

# in another terminal: index the sample documents
curl -X POST localhost:8102/v1/ingest_dir -H 'content-type: application/json' -d '{}'

# chat with the agent
curl -X POST localhost:8103/v1/agent/chat -H 'content-type: application/json' \
  -d '{"message": "what is 12*(3+4)?", "session_id": "demo"}'
```

Open http://127.0.0.1:8108 for the web chat interface (also installable as a PWA on mobile, and available as a desktop app via `uv run faris-ui-desktop`).

Start only some services:

```bash
uv run python scripts/dev.py --only gateway,rag,agent,ui
```

## Offline demo vs real model

By default `FARIS_GATEWAY_PROVIDER=mock` runs an offline deterministic provider so the whole stack works without an API key. It can call the `calculator` and `get_current_time` tools and reports the tool result back.

To use a real model, export:

```bash
export FARIS_GATEWAY_PROVIDER=openai
export OPENAI_BASE_URL=https://api.openai.com/v1
export OPENAI_API_KEY=sk-...
export OPENAI_MODEL=gpt-4o-mini
```

## Request flow

1. `ui` sends the message to `agent`.
2. `agent` checks input with `gateway`'s guardrails (`/v1/check/input`).
3. It loads history and facts from `rag` memory, and relevant context from `rag` search.
4. It calls `gateway` with the conversation and the in-process tool schemas.
5. If the model requests a tool, the agent executes it locally (with the confirmation gate) and feeds the result back, repeating up to `max_steps`.
6. Output is checked by `gateway`'s guardrails (`/v1/check/output`), saved to `rag` memory, and traced to `gateway` (`/v1/traces`).
7. The reply, tool steps, sources and usage are returned.

## Safety: confirmation gate

Tools marked `requires_confirmation` (currently `write_file`) are not executed unless the caller approves them via `approved_tools` or `auto_approve: true`. Otherwise the model receives a refusal and must ask the user.

## Tests and eval

```bash
uv run pytest
```

```bash
curl -X POST localhost:8101/v1/runs -H 'content-type: application/json' \
  -d '{"cases": [{"input": "What is 12*(3+4)?", "expect_contains": ["84"]}]}'
```

## Environment variables

Each project has its own `.env.example` (gateway, rag, agent, ui). Copy it to `.env` inside that project's folder to override defaults; real shell env vars take precedence.

## Roadmap

- Streaming responses (SSE) through the gateway and agent
- MCP client/server support for external tools
- Persistent usage ledger in the gateway
