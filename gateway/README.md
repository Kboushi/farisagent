# FarisGateway

The governance layer for FarisAgent: every model call goes through here, and every safety check, trace and evaluation lives here too.

Combines what used to be three separate projects: the LLM gateway, guardrails, and evals. Model routing and fallback are handled by **LiteLLM Router** (`llm.py`); guardrails and evals are small local modules.

## What it does

- **Unified LLM API**: OpenAI-compatible `POST /v1/chat/completions` (supports `tools` / tool calling).
- **Provider routing (LiteLLM)**: LiteLLM `Router` with model groups `faris-default` / `faris-fallback`; `mock` (offline LiteLLM custom provider `mock/mock-1`) or `openai` (any OpenAI-compatible endpoint), with an optional fallback provider when the primary fails.
- **Rate limiting**: sliding window per API key (`FARIS_GATEWAY_RATE_LIMIT_RPM`, 0 disables).
- **Token accounting**: request / prompt / completion / total tokens per provider, visible via `/v1/usage`.
- **API keys**: optional; set `FARIS_GATEWAY_API_KEYS=key1,key2` to require `Authorization: Bearer <key>`.
- **Guardrails**: prompt-injection detection (EN/ZH), PII redaction, tool allowlist/blocklist policy.
- **Traces and stats**: per-turn traces stored in SQLite (`gateway/data/evals.db`), aggregate stats over tokens, latency, tool calls, blocked requests.
- **Evaluation runs**: send cases with `expect_contains` / `expect_not_contains`, the gateway calls the agent and reports pass/fail.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health` | liveness |
| GET | `/v1/models` | active provider, fallback, configured providers |
| POST | `/v1/chat/completions` | chat / tool calling (OpenAI format) |
| GET | `/v1/usage` | token and request counters |
| POST | `/v1/check/input` | `{text}` → `{allowed, reasons, sanitized_text, pii}` |
| POST | `/v1/check/output` | `{text}` → redacts PII from replies |
| POST | `/v1/check/tool` | `{tool, arguments?, allowed_tools?, blocked_tools?}` → `{allowed, reason}` |
| POST | `/v1/traces` | store a trace (any JSON object) |
| GET | `/v1/traces?limit=` | newest traces first |
| GET | `/v1/stats` | aggregate statistics |
| POST | `/v1/runs` | `{cases, target_url?}` evaluate the agent |

## Run

```bash
# from farisagent/ root after `uv sync`
uv run faris-gateway            # http://127.0.0.1:8101
```

Use a real model:

```bash
export FARIS_GATEWAY_PROVIDER=openai
export OPENAI_BASE_URL=https://api.openai.com/v1
export OPENAI_API_KEY=sk-...
export OPENAI_MODEL=gpt-4o-mini
```

Run an evaluation:

```bash
curl -X POST localhost:8101/v1/runs -H 'content-type: application/json' \
  -d '{"cases": [{"input": "What is 12*(3+4)?", "expect_contains": ["84"]}]}'
```

## Environment

Copy `gateway/.env.example` to `gateway/.env` to override defaults; the file is loaded automatically on startup (real shell env vars win).

| Variable | Default | Meaning |
| --- | --- | --- |
| `FARIS_GATEWAY_PORT` | `8101` | listen port |
| `FARIS_GATEWAY_PROVIDER` | `mock` | `mock` or `openai` |
| `FARIS_GATEWAY_FALLBACK` | empty | fallback provider name |
| `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL` | — | upstream settings |
| `FARIS_GATEWAY_THINKING_MODEL` | empty | optional second model for `faris-thinking` (e.g. `qwen3:4b`); empty disables it |
| `FARIS_GATEWAY_TIMEOUT` | `60` | seconds per model call; raise it for slow local thinking models (`gateway/.env` uses 300) |
| `FARIS_GATEWAY_API_KEYS` | empty | comma-separated accepted keys (empty = open) |
| `FARIS_GATEWAY_RATE_LIMIT_RPM` | `60` | requests per minute per key |
| `FARIS_GATEWAY_EVALS_DB` | `gateway/data/evals.db` | SQLite file for traces |
| `FARIS_AGENT_URL` | `http://127.0.0.1:8103` | agent target for `/v1/runs` |

## Notes

- `llm.py` registers the `mock` provider via `litellm.custom_provider_map` (`MockLLM(CustomLLM)`), and builds the `Router` with `fallbacks=[{"faris-default": ["faris-fallback"]}]`.
- The `mock` provider is deterministic and offline: it can request the `calculator` tool for arithmetic and `get_current_time` for time questions, and reports back the tool result. It exists so the whole stack can be demoed without an API key.
- `FARIS_GATEWAY_PROVIDER=openai` also accepts DeepSeek, Qwen, vLLM, Ollama (OpenAI-compatible endpoint), etc. via `OPENAI_BASE_URL`.
- **Model groups**: `faris-default` (always) and, when `FARIS_GATEWAY_THINKING_MODEL` is set, `faris-thinking`. `POST /v1/chat/completions` accepts a `model` field naming a group (or the raw thinking model name); unknown names fall back to the default group. `GET /v1/models` lists the available groups with their real model name and a `thinking` capability flag (`{id, model, role, thinking}`). Reasoning models' `reasoning_content` is passed through as `reasoning` on the assistant message.
- Usage counters are in-memory (reset on restart); traces are persisted in SQLite.
- Guardrails are regex heuristics: fast and transparent, not a substitute for a classifier.

## Test

```bash
uv run pytest gateway/tests
```
