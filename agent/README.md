# FarisAgent Agent

The agent service for FarisAgent, built on **PydanticAI**. Combines what used to be two separate projects: the orchestrator and the tools service.

## What it does

- **PydanticAI agent**: an `Agent` using `OpenAIChatModel` pointed at the gateway (`/v1`). Dynamic `instructions` inject user facts and RAG context; history is converted to PydanticAI `ModelRequest`/`ModelResponse` messages; `UsageLimits(request_limit=max_steps)` caps the model loop (default 6 requests). Guardrails, memory and tracing still go through the gateway/rag HTTP clients.
- **Tools (`@agent.tool`)**: plain functions in `tools.py` wrapped as PydanticAI tools with a `RunContext[AgentDeps]` step recorder; `/v1/tools` returns their metadata and `requires_confirmation` flags.
  - `calculator`: safe AST-evaluated arithmetic (`12*(3+4)`, `2^10`).
  - `get_current_time`: current time for an IANA timezone.
  - `get_weather`: current weather and today's forecast for a city (English or Chinese name) from the keyless wttr.in JSON API. Weather questions that name a city pre-fetch it and inject the data into the user turn (small models stop calling tools once the history has plain-text answers), recorded as a `get_weather` tool step.
  - `read_file`, `write_file`, `list_files`: sandboxed to the workspace folder (`agent/data/workspace` by default).
- **Confirmation gate**: tools marked `requires_confirmation` (currently `write_file`) are refused unless the caller passes the tool in `approved_tools` or sets `auto_approve: true`.
- **Web search (`websearch.py`)**: keyless HTML search chain: Baidu mobile → 360 mobile → Toutiao → Bing (last resort). When `web_search: true`, the agent fetches the top 5 results for the message (direct, falling back to `FARIS_AGENT_SEARCH_PROXY`/`HTTPS_PROXY` if set), appends them to the user prompt (small models ignore results placed in the system prompt), records a `web_search` step, and adds them to `sources` first with `url` and `source: "web"`. An engine that serves a captcha page is skipped for 5 minutes; results are cached for 10 minutes.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health` | liveness |
| GET | `/v1/tools` | registered tools with schemas |
| GET | `/v1/models` | model groups available from the gateway (`id`, `model`, `role`, `thinking`) |
| POST | `/v1/agent/chat` | `{message, session_id?, user_id?, auto_approve?, approved_tools?, model?, thinking?, web_search?, request_id?}` |
| POST | `/v1/agent/cancel` | `{request_id}` cancels a running chat task (the chat then returns HTTP 499) |

Response: `{reply, blocked, steps, usage, sources, session_id, model, reasoning}`. `model` accepts `"auto"` or any id/model name from `/v1/models` (each entry carries a `thinking` capability flag; `"thinking"` is still accepted as a shortcut for the thinking model). `thinking: true` uses the thinking model and returns its reasoning chain in `reasoning`; it is rejected with HTTP 400 when the selected model has no thinking capability. `web_search: true` adds web results from the keyless search chain to `sources` (`url`, `source: "web"`). Sending `request_id` registers the task so `POST /v1/agent/cancel` can stop it (used by the UI Pause button).

## Run

```bash
uv run faris-agent        # http://127.0.0.1:8103
curl -X POST localhost:8103/v1/agent/chat -H 'content-type: application/json' \
  -d '{"message": "what is 12*(3+4)?", "session_id": "demo"}'
```

## Dependencies

- **gateway** (`FARIS_GATEWAY_URL`, default `http://127.0.0.1:8101`): chat completions, guardrails, trace storage. Required.
- **rag** (`FARIS_RAG_URL`, default `http://127.0.0.1:8102`): search, messages, facts. If unavailable, retrieval and memory are skipped.

## Environment

Copy `agent/.env.example` to `agent/.env` to override defaults; the file is loaded automatically on startup (real shell env vars win).

| Variable | Default | Meaning |
| --- | --- | --- |
| `FARIS_AGENT_PORT` | `8103` | listen port |
| `FARIS_GATEWAY_URL` | `http://127.0.0.1:8101` | gateway base URL |
| `FARIS_RAG_URL` | `http://127.0.0.1:8102` | rag base URL |
| `FARIS_TOOLS_WORKSPACE` | `agent/data/workspace` | sandbox root for file tools |
| `FARIS_AGENT_SEARCH_PROXY` | empty (falls back to `HTTPS_PROXY`) | optional proxy when Bing is unreachable directly |

## Test

```bash
uv run pytest agent/tests
```
