# 01 — Requirements and Scope Baseline

This document is the **contract baseline**: what the project must keep doing. Changes are allowed to add to it; removing or changing an item requires a version bump and an owner-approved change request ([06-change-management.md](06-change-management.md)).

Convention: every requirement has an ID (`FR-nn` functional, `NFR-nn` non-functional), an acceptance statement, and where it is verified (test name or checklist ID from [05-regression-checklist.md](05-regression-checklist.md)).

## 1. Functional requirements

### FR-01 Gateway (`gateway`, :8101)

| ID | Requirement | Verified by |
| --- | --- | --- |
| FR-01.1 | `GET /health` returns `{"status":"ok","service":"gateway","provider":...}` | R-02 |
| FR-01.2 | `POST /v1/chat/completions` speaks the OpenAI chat format, including `tools` / tool calling, and returns usage | `test_chat_completion_shape_and_usage`, `test_mock_provider_emits_tool_call_for_math`, `test_requires_messages` |
| FR-01.3 | `GET /v1/models` returns `{default_provider, fallback_provider, providers, models}`, each model entry `{id, model, role, thinking}`; `faris-default` always exists, `faris-thinking` exists only when `FARIS_GATEWAY_THINKING_MODEL` is set | `test_models_endpoint_lists_only_default_without_thinking`, `test_thinking_group_disabled_for_mock_provider`, R-03 |
| FR-01.4 | Model routing: `faris-default` → primary model, `faris-fallback` fallback on failure, `faris-thinking` → thinking model; unknown model names fall back to the default group; raw thinking model name maps to `faris-thinking` | `test_litellm_router_falls_back_when_primary_fails`, `test_thinking_group_routing_and_reasoning_passthrough` |
| FR-01.5 | Thinking-model reasoning content is passed through as `reasoning` on the assistant message | `test_thinking_group_routing_and_reasoning_passthrough`, G3 deep think row |
| FR-01.6 | `mock` provider works offline with no API key and can drive calculator/time tool calls | `test_mock_provider_emits_tool_call_for_math`, `test_mock_provider_reports_tool_result` |
| FR-01.7 | Error statuses: 502 when all providers fail, 503 for unknown provider | `test_all_providers_fail_returns_502`, `test_unknown_provider_returns_503` |
| FR-01.8 | Optional API keys (`FARIS_GATEWAY_API_KEYS`) and per-key rate limiting (`FARIS_GATEWAY_RATE_LIMIT_RPM`) | `test_api_key_auth`, `test_rate_limit` |
| FR-01.9 | Guardrails: `POST /v1/check/input` blocks prompt injection (EN/ZH) with `{allowed, reasons, sanitized_text, pii}` and redacts PII; `POST /v1/check/output` redacts PII; `POST /v1/check/tool` enforces tool allow/block policy | `test_guardrails_input_blocks_and_redacts`, `test_guardrails_output_redacts`, `test_guardrails_tool_policy`, R-11 |
| FR-01.10 | Traces (`POST/GET /v1/traces`), aggregate `GET /v1/stats`, token counters `GET /v1/usage` | `test_traces_stats_and_list`, R-15 |
| FR-01.11 | Eval runs `POST /v1/runs` with `expect_contains` / `expect_not_contains`, optional `target_url` | `test_eval_runner_checks_and_reports`, `test_http_runs_endpoint` |

### FR-02 RAG (`rag`, :8102)

| ID | Requirement | Verified by |
| --- | --- | --- |
| FR-02.1 | `GET /health` returns status and chunk count | R-02 |
| FR-02.2 | `POST /v1/ingest` (add/replace document), `POST /v1/ingest_dir` (default `rag/docs`), `GET /v1/docs`, `DELETE /v1/docs/{doc_id}` | `test_api_ingest_search_delete`, `test_api_ingest_dir` |
| FR-02.3 | Chroma persistence across restarts; chunk metadata `doc_id` / `title`; replacing/deleting removes old chunks | `test_store_persists_across_instances`, `test_store_search_and_delete`, `test_store_chunks_long_documents` |
| FR-02.4 | Offline hashing embeddings by default (English + Chinese) and optional OpenAI embeddings | `test_embedding_finds_semantic_neighbours`, `test_embedding_supports_chinese`, `test_hashing_embedding_adapter_matches_embedder`, `test_embedding_factory_defaults_to_offline` |
| FR-02.5 | `POST /v1/search` returns ranked chunks; `POST /v1/context` returns a formatted context block | `test_api_ingest_search_delete`, R-12 |
| FR-02.6 | Conversation memory: `POST/GET/DELETE /v1/sessions/{session_id}/messages`, trimmed to `FARIS_RAG_MAX_MESSAGES`; invalid roles rejected | `test_messages_roundtrip_and_order`, `test_history_is_trimmed`, `test_delete_session`, `test_bad_role_rejected` |
| FR-02.7 | Long-term facts: `POST /v1/facts`, `GET /v1/facts?user_id=&query=&limit=` | `test_facts` |

### FR-03 Agent (`agent`, :8103)

| ID | Requirement | Verified by |
| --- | --- | --- |
| FR-03.1 | `GET /health`, `GET /v1/tools` (registered tools with JSON schemas and `requires_confirmation`), `GET /v1/models` (proxy of gateway catalog) | `test_http_endpoints`, `test_describe_tools` |
| FR-03.2 | `POST /v1/agent/chat` accepts `{message, session_id?, user_id?, auto_approve?, approved_tools?, model?, thinking?, web_search?, request_id?}` and returns `{reply, blocked, steps, usage, sources, session_id, model, reasoning}` | `test_tool_loop_calculator_with_context_memory_and_trace`, `test_http_endpoints` |
| FR-03.3 | Tool loop: model-requested tools run in-process, results are fed back, capped by `max_steps` (`UsageLimits`); tool errors are returned to the model, unknown tools are recoverable | `test_tool_result_is_passed_back_to_model`, `test_tool_error_is_reported_to_model`, `test_unknown_tool_is_reported_and_model_can_recover` |
| FR-03.4 | Confirmation gate: `write_file` is refused unless listed in `approved_tools` or `auto_approve: true` | `test_confirmation_gate_blocks_write_file`, `test_approved_tools_allows_write_file`, `test_auto_approve_allows_write_file` |
| FR-03.5 | Input guardrails run before the model (blocked input never calls the model); PII is sanitized before the model; replies pass output guardrails | `test_blocked_input_never_calls_model`, `test_input_pii_is_sanitized_before_model`, `test_output_guardrail_sanitizes_reply` |
| FR-03.6 | History (last `history_limit` messages) and up to 5 user facts are sent to the model; RAG context is injected into instructions; new turns are saved to memory; a trace is posted to the gateway | `test_history_and_facts_are_sent_to_model`, `test_tool_loop_calculator_with_context_memory_and_trace` |
| FR-03.7 | Gateway unreachable → HTTP 503 | `test_gateway_down_raises_503` |
| FR-03.8 | Model selection: `model` accepts `"auto"`, a catalog id or a raw model name; `"thinking"` remains a shortcut for the thinking model; unknown models → HTTP 400 | `test_thinking_capable_model_routes_to_thinking_model`, `test_unknown_model_rejected`, `test_default_model_request_does_not_override` |
| FR-03.9 | Deep think gating: `thinking: true` on a model without thinking capability → HTTP 400 (`... does not support deep thinking`); when no thinking-capable model is configured → HTTP 400; reasoning chain returned in `reasoning` | `test_thinking_rejected_for_non_thinking_model`, `test_thinking_rejected_when_gateway_has_no_thinking_model`, `test_reasoning_is_extracted_and_returned`, `test_reasoning_none_when_model_has_no_thinking` |
| FR-03.10 | Pause/cancel: sending `request_id` registers the running task; `POST /v1/agent/cancel {request_id}` cancels it (`{"cancelled": true}`) and the chat returns HTTP 499; unknown/done ids return `{"cancelled": false}` | `test_http_cancel_stops_running_chat`, R-14 |
| FR-03.11 | Web search: `web_search: true` runs the keyless chain (Baidu mobile → 360 mobile → Toutiao → Bing, captcha cooldown 5 min, cache 10 min), appends results to the **user** prompt, records a `web_search` step, and adds `sources` entries with `url` and `source: "web"` first; failures are ignored and do not fail the request | `test_websearch_parses_bing_results`, `test_websearch_parses_engine_pages`, `test_websearch_engine_chain_blocks_cooldown_and_caches`, `test_agent_web_search_injects_context_and_sources`, `test_agent_web_search_off_does_not_search`, `test_agent_web_search_failure_is_ignored` |
| FR-03.12 | Weather: weather questions naming a city are answered using `get_weather`; the agent pre-fetches `tools.get_weather(city)` (Chinese and English city extraction), records a `get_weather` tool step (ok or error), and injects the data into the user prompt so it works even when history contains plain-text turns | `test_weather_tool`, `test_weather_tool_network_error`, `test_tool_loop_weather`, `test_weather_city_detection`, `test_weather_prefetch_injected_into_prompt_with_history`, `test_weather_prefetch_failure_is_recorded`, R-06/R-07 |

### FR-04 Tools (`agent/src/faris_agent/tools.py`)

| ID | Requirement | Verified by |
| --- | --- | --- |
| FR-04.1 | `calculator`: safe AST arithmetic (+, -, *, /, //, %, **; exponent ≤ 100; `^` → `**`) | `test_calculator_tool` |
| FR-04.2 | `get_current_time`: ISO time, timezone, weekday for an IANA zone | `test_time_tool` |
| FR-04.3 | `get_weather(city)`: keyless wttr.in JSON; returns `{city, current:{temp_c, feels_like_c, weather, humidity_pct, wind_kmph, wind_dir, visibility_km, uv_index}, today:{date, min_temp_c, max_temp_c, sunrise, sunset}}`; `ToolError` on empty/too-long city, network, HTTP or parse errors | `test_weather_tool`, `test_weather_tool_network_error` |
| FR-04.4 | File tools `read_file` / `write_file` / `list_files` are sandboxed to the workspace folder; `write_file` requires confirmation | `test_file_sandbox`, `test_confirmation_gate_blocks_write_file` |

### FR-05 UI (`ui`, :8108)

| ID | Requirement | Verified by |
| --- | --- | --- |
| FR-05.1 | Static chat page served at `/` with `Cache-Control: no-store`; `/manifest.webmanifest`, `/sw.js`, icons and `/health` served | `test_index_has_pwa_hooks`, `test_manifest`, `test_service_worker`, `test_icons_served`, R-16 |
| FR-05.2 | Model selector populated from `/v1/models`, selection persisted in `localStorage.faris_model` | `test_index_has_pwa_hooks`, `ui/tests/test_ui.py`, G3 UI row |
| FR-05.3 | Deep think button enabled only when the selected model has `thinking`; disabled resets toggle; request sends `thinking: thinking && !btnThink.disabled` | ui test needles (`thinking: thinking`), G3 UI row |
| FR-05.4 | Web search toggle sends `web_search: true` | ui test needles, G3 UI row |
| FR-05.5 | Pause button appears while a request runs; click aborts fetch and posts `/v1/agent/cancel` with the current `request_id`; text restored to input; status shows `paused` then returns to online | ui test needles (`id="pause"`, `/v1/agent/cancel`, `request_id: requestId`), R-14 |
| FR-05.6 | Replies show collapsible tool steps, RAG/web source chips (links open in new tab), token count, and reasoning block when present | manual G3 UI row, `addMeta` in `index.html` |
| FR-05.7 | Desktop entry `faris-ui-desktop` (pywebview): starts in-process UI server if needed, starts missing backend services, opens a `FarisAgent` window; `--no-backend` and `--url` flags; closing stops only services it started | `test_desktop_entry_exists`, R-17 |
| FR-05.8 | System light/dark appearance and responsive mobile layout | manual G3 UI row |

## 2. Non-functional requirements

| ID | Requirement | How enforced |
| --- | --- | --- |
| NFR-01 | Local-first: works offline with `mock` provider and no API key; optional OpenAI-compatible endpoint or Ollama via `gateway/.env` | Mock provider tests; README quick start |
| NFR-02 | Fixed localhost ports: 8101 gateway, 8102 rag, 8103 agent, 8108 ui; binds 127.0.0.1 | `scripts/dev.py`, `scripts/verify.py --live`, desktop launcher |
| NFR-03 | Graceful degradation: rag service optional (agent skips retrieval/memory when unreachable); gateway required (503) | `test_gateway_down_raises_503`, agent client code |
| NFR-04 | Config per project: each has `config.py` + `.env.example`; real shell env wins over `.env`; every new setting has a safe default | Per-project README env tables; code review checklist |
| NFR-05 | No secrets or runtime data in git: `.env`, `data/`, `.venv`, caches ignored | `.gitignore`, G4 hygiene gate |
| NFR-06 | Deterministic, fast unit tests with no external network (fakes for gateway/rag/model, monkeypatched HTTP) | Unit suite runtime < 5 s; review rule for new tests |
| NFR-07 | Python ≥ 3.11 (3.12 in `.python-version`), `uv` workspace with four standalone members | Root `pyproject.toml`, CI-less local gate |
| NFR-08 | API additions are backwards compatible: optional fields only; defaults preserve existing behaviour | [02-development-workflow.md](02-development-workflow.md) §4; change request |
| NFR-09 | Errors are JSON `{"detail": ...}` with meaningful HTTP status (400 validation, 499 cancelled, 502/503 upstream) | Agent/gateway tests, checklist |
| NFR-10 | Secrets in requests/responses are redacted by guardrails (PII placeholders) | `test_guardrails_*`, `test_input_pii_*`, `test_output_guardrail_*` |
| NFR-11 | Documentation stays in sync with behaviour: root README, per-project README, `docs/` | G4 hygiene gate |

## 3. Baseline snapshot

As of **2026-12-30** (commit `ba10fb2` + weather pre-fetch tests):

| Project | Version | Unit tests |
| --- | --- | --- |
| gateway | 0.3.0 | 18 |
| rag | 0.3.0 | 14 |
| agent | 0.3.0 | 38 |
| ui | 0.1.0 | 5 |
| **Total** | | **75** |

Live baseline verified on this machine: gateway provider `openai` via local Ollama (`faris-default` → `qwen2.5:3b`, `faris-thinking` → `qwen3:4b`), rag with 7 chunks ingested from `rag/docs`, agent + UI healthy.

## 4. Known limitations (accepted at baseline)

- Small local models (`qwen2.5:3b`) lose tool-calling adherence in sessions with long plain-text history; weather is protected by deterministic pre-fetch, other tools rely on the model.
- Web search chain quality depends on third-party HTML/captcha behaviour; the Toutiao parser currently yields 0 results so the chain may fall back to Bing.
- Deep think latency on local hardware is tens of seconds; gateway timeout is raised to 300 s in `gateway/.env`.
- Usage counters in the gateway are in-memory and reset on restart.
- Desktop client is not packaged as `.app`/DMG.
