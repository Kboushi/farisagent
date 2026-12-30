# FarisAgent

A local-first AI agent platform built on **LiteLLM**, **LlamaIndex + Chroma**, and **PydanticAI**. It runs entirely on your Mac with free local models through Ollama — no API keys required — and is split into four independent FastAPI projects that talk to each other over HTTP on localhost. Each folder has its own `pyproject.toml`, code, tests and README, and can run on its own.

## Screenshots

Real UI captured from the running web app at `http://127.0.0.1:8108`.

| Chat with tool steps and Web search | Deep think reasoning |
| --- | --- |
| ![Chat, calculator steps and web search sources](docs/screenshots/chat.png) | ![Deep think reasoning block and calculator tool call](docs/screenshots/deep-think.png) |

> **Keeping screenshots current:** screenshots are part of the definition of done. Whenever a feature changes what the UI shows, refresh them with `.venv/bin/python scripts/capture_screenshots.py` (or replace the PNGs) and commit them in the same change. `scripts/verify.py` (`U-shots`) fails if the UI HTML changed after the screenshots were last captured (`docs/screenshots/ui.sha256`).

## Features

- **Chat UI** — responsive web page, installable PWA and native desktop window (pywebview). Each answer shows its tool steps, knowledge-base sources, web links, token usage and optional reasoning.
- **Model selector + Deep think** — pick the model from the UI (`qwen2.5:3b` for fast answers, `qwen3:4b` for step-by-step reasoning). Deep think is only enabled for models with the `thinking` capability, and the backend rejects it for the others.
- **Pause** — stop a running answer from the UI; the agent cancels the task and puts your message back in the input.
- **Web search** — keyless search chain (Baidu mobile → 360 mobile → Toutiao → Bing, last resort) whose results are injected into the prompt and returned as clickable source chips.
- **Weather** — built-in `get_weather` tool (wttr.in, keyless) that understands Chinese and English city names and keeps working in long conversations.
- **Tools with sandbox and confirmation gate** — calculator, current time, weather, and sandboxed workspace file tools; `write_file` only runs after explicit approval.
- **Knowledge base (RAG)** — ingest documents into Chroma through LlamaIndex, retrieve relevant context for each question, and keep conversation history and user facts in SQLite.
- **Governance** — prompt-injection detection, PII redaction, rate limiting, tool policy, token accounting, request traces, stats and eval runs in the gateway.
- **Works offline** — a deterministic mock provider runs the whole stack with no model at all; switch to Ollama, OpenAI or any OpenAI-compatible endpoint in `gateway/.env`.

## Projects

| Project | Role | Port |
| --- | --- | --- |
| [`gateway`](gateway/README.md) | Governance layer on **LiteLLM Router**: one OpenAI-compatible endpoint with routing, fallback, rate limits, token accounting, plus guardrails and evals (traces, stats, eval runs) | 8101 |
| [`rag`](rag/README.md) | Retrieval and memory on **LlamaIndex + Chroma**: ingest, chunk, embed, vector search, context retrieval, plus SQLite conversation history and user facts | 8102 |
| [`agent`](agent/README.md) | Agent brain on **PydanticAI**: model loop, sandboxed tools, RAG injection, memory, confirmation gate | 8103 |
| [`ui`](ui/README.md) | Chat UI: responsive web page, installable PWA, and native desktop window (pywebview) | 8108 |

Tools run in-process inside the agent. The gateway is required; the rag service is optional (the agent skips retrieval and memory when it is not reachable).

## Frameworks

- **gateway**: [LiteLLM](https://docs.litellm.ai/) `Router` with custom `mock` provider and fallback chain; guardrails and evals stay as small local modules.
- **rag**: [LlamaIndex](https://docs.llamaindex.ai/) `VectorStoreIndex` + `SentenceSplitter` over [Chroma](https://www.trychroma.com/) persistent storage; embeddings default to an offline LlamaIndex `BaseEmbedding` adapter, or OpenAI embeddings when configured.
- **agent**: [PydanticAI](https://ai.pydantic.dev/) `Agent` talking to the gateway through `OpenAIChatModel`, with tools registered as `@agent.tool` functions.
- **ui**: plain static web/PWA and pywebview desktop wrapper (no framework).

## Architecture

![FarisAgent architecture](docs/architecture.svg)

Four standalone FastAPI services on localhost: **ui** (:8108, web/PWA/desktop) → **agent** (:8103, PydanticAI loop, tools, web search, weather pre-fetch) → **gateway** (:8101, LiteLLM router + guardrails + traces/evals) → **LLM provider** (mock / Ollama / OpenAI-compatible), plus **rag** (:8102, LlamaIndex + Chroma + SQLite memory).

Full component diagram, request-flow sequence, endpoint/tool inventory and data stores: [`docs/architecture.md`](docs/architecture.md).

> **Keeping the diagram current:** every new feature — endpoint, tool, service, store, external dependency or flow change — must update [`docs/architecture.md`](docs/architecture.md) and [`docs/architecture.svg`](docs/architecture.svg) in the same commit (mandatory gate, process in [`docs/architecture.md` §9](docs/architecture.md#9-keeping-the-architecture-diagram-current)). `scripts/verify.py` enforces route/tool coverage automatically via the `U-docs` check.

## Quick start

Prerequisites: Python 3.11+ (3.12 recommended) and [uv](https://docs.astral.sh/uv/).

```bash
cd farisagent
uv sync --all-extras

# start all four services in one terminal
uv run python scripts/dev.py

# in another terminal: index the sample documents in rag/docs
curl -X POST localhost:8102/v1/ingest_dir -H 'content-type: application/json' -d '{}'

# chat with the agent
curl -X POST localhost:8103/v1/agent/chat -H 'content-type: application/json' \
  -d '{"message": "what is 12*(3+4)?", "session_id": "demo"}'

# check traces and stats
curl localhost:8101/v1/stats
```

Open http://127.0.0.1:8108 for the web chat interface (installable as a PWA from the browser).

Desktop app: one command starts the UI server, any missing backend services, and a native window:

```bash
uv sync --all-extras          # once, installs pywebview
uv run faris-ui-desktop
```

Start only some services:

```bash
uv run python scripts/dev.py --only gateway,rag,agent,ui
```

## Offline demo vs real model

By default `FARIS_GATEWAY_PROVIDER=mock` runs an offline deterministic LiteLLM custom provider (`mock/mock-1`), so the whole stack works without an API key. It can request the `calculator` tool for arithmetic and `get_current_time` for time questions, and reports the tool result back.

To use a real model, export:

```bash
export FARIS_GATEWAY_PROVIDER=openai
export OPENAI_BASE_URL=https://api.openai.com/v1
export OPENAI_API_KEY=sk-...
export OPENAI_MODEL=gpt-4o-mini
```

### Local Ollama (no cost)

[Ollama](https://ollama.com) serves OpenAI-compatible models on your Mac:

```bash
ollama pull qwen2.5:3b   # fast, no thinking; qwen3:4b is slower (reasons before answering)
```

Then point the gateway at it (as in `gateway/.env`):

```dotenv
FARIS_GATEWAY_PROVIDER=openai
OPENAI_BASE_URL=http://127.0.0.1:11434/v1
OPENAI_API_KEY=ollama
OPENAI_MODEL=qwen2.5:3b
FARIS_GATEWAY_THINKING_MODEL=qwen3:4b
```

Models come from `GET /v1/models` (each entry has `id`, `model`, `role` and a `thinking`
capability flag). The UI has a model selector and two pill toggle buttons under the input;
`POST /v1/agent/chat` takes `model` (an entry id or `"auto"`) and `thinking: true|false`:

- **Model selector**: lists the configured models (e.g. `qwen2.5:3b`, `qwen3:4b`).
- **Deep think**: only clickable when the selected model has the `thinking` capability, and the
  agent rejects `thinking: true` for other models with HTTP 400. Thinking replies include the
  model's reasoning chain (`reasoning` field), rendered in an expandable block under the answer.
- **Pause**: appears while a request is running; cancels it via `POST /v1/agent/cancel` and puts the message back in the input.
- **Web search**: sends `web_search: true`; the agent runs a keyless search chain (Baidu mobile →
  360 mobile → Toutiao, Bing as last resort; captcha'd engines cool down for 5 min, results cached
  10 min), appends the top results to the model's prompt, and returns them as clickable source
  chips (`sources` entries with `url` and `source: "web"`). No API key needed.
- **Weather**: questions like "深圳天气怎么样" or "weather in Shenzhen" are answered from the
  built-in `get_weather` tool (wttr.in, no API key). The agent pre-fetches the city's weather and
  injects it into the prompt, so it still works in long conversations where small models stop
  calling tools.

## Request flow

1. `ui` sends the message to `agent`.
2. `agent` checks input with `gateway` guardrails (blocks injections, redacts PII).
3. It loads history and facts from `rag` memory, relevant context from `rag` search, and (when `web_search` is on) web results from a keyless search chain (Baidu mobile, 360, Toutiao, Bing).
4. PydanticAI asks `gateway` (OpenAI-compatible) for the next step with the conversation and tool schemas.
5. If the model requests a tool, the agent executes it locally (with the confirmation gate) and PydanticAI feeds the result back, repeating up to `max_steps` model requests.
6. Output is checked by `gateway` guardrails, saved to `rag` memory, and traced to `gateway`.
7. The reply, tool steps, sources and usage are returned.

## Safety: confirmation gate

Tools marked `requires_confirmation` (currently `write_file`) are not executed unless the caller approves them via `approved_tools` or `auto_approve: true`. Otherwise the model receives a refusal and must ask the user.

## Tests and eval

```bash
uv run pytest

# full verification gate: unit suites run by default; --live adds smoke checks
# against the four running services (--network adds weather and web search)
.venv/bin/python scripts/verify.py
.venv/bin/python scripts/verify.py --live

curl -X POST localhost:8101/v1/runs -H 'content-type: application/json' \
  -d '{"cases": [{"input": "What is 12*(3+4)?", "expect_contains": ["84"]}]}'
```

The engineering playbook in [`docs/`](docs/README.md) covers the full process from project
initiation through development, testing, verification gates and release, including the
regression checklist that keeps existing features working while new ones are added.

## Environment variables

Each project has its own config module and `.env.example`; copy it to `.env` in that project to override defaults (real shell env vars still win):

| Project | Config template | Settings |
| --- | --- | --- |
| gateway | [`gateway/.env.example`](gateway/.env.example) | provider, OpenAI URL/key/model, API keys, rate limit, port, evals DB, eval target |
| rag | [`rag/.env.example`](rag/.env.example) | port, Chroma folder, embedding mode (hashing/openai), OpenAI key/base URL, docs folder, memory DB, max messages |
| agent | [`agent/.env.example`](agent/.env.example) | port, gateway/rag URLs, tools workspace, optional web-search proxy |
| ui | [`ui/.env.example`](ui/.env.example) | port |

```bash
cp gateway/.env.example gateway/.env   # edit as needed
```

## Roadmap

- Streaming responses (SSE) through the gateway and agent
- MCP client/server support for external tools
- Persistent usage ledger in the gateway
