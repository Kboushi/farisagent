# 03 — Testing Strategy

FarisAgent uses four test levels. Unit tests are the fast, deterministic gate; live smoke tests catch integration/regression against the actually running stack; manual checks cover hardware/OS/browser/third-party behaviour that cannot be asserted offline.

## 1. Test levels

| Level | Tool | Scope | Speed | Network | When |
| --- | --- | --- | --- | --- | --- |
| L1 Unit / contract | `pytest` per project (FastAPI `TestClient`, pure functions, fake clients, `FunctionModel`) | Each project in isolation: request/response shape, tools, guardrails, search parsers, weather parsing, UI static contracts | < 5 s total | none (monkeypatched) | Every change (G1) |
| L2 Live smoke | `scripts/verify.py --live` | Running stack on localhost: health, model catalog, guardrail block, calculator tool loop, thinking rejection, cancel endpoint, RAG search, UI assets | ~5–15 s (LLM-dependent) | localhost + configured model | After integrating (G2) |
| L3 Network smoke | `scripts/verify.py --live --network` | Weather pre-fetch against wttr.in; web-search source chips | ~10–30 s | external (wttr.in, search chain) | Changes touching weather/web search, or pre-release |
| L4 Manual / browser | Checklist rows in [05-regression-checklist.md](05-regression-checklist.md) | Browser UI (selectors, Deep think, Web search, Pause), desktop window, PWA manifest/SW, mock provider mode, third-party captcha behaviour | minutes | localhost + Ollama | Changes touching UI/desktop/provider behaviour; pre-release |

Automated levels never mutate durable user data: live smoke uses `verify-*` session ids and deletes them through `DELETE /v1/sessions/{id}` after the check.

## 2. Where tests live and what they cover

| Project | File | Tests | Coverage highlights |
| --- | --- | --- | --- |
| gateway | `gateway/tests/test_gateway.py` | 18 | chat shape + usage, validation, API key auth, rate limit, mock provider tool calls + tool results, LiteLLM fallback + all-fail 502 + unknown provider 503, guardrails input/output/tool policy, traces/stats/list, eval runner + HTTP runs, thinking group disabled/routing/reasoning passthrough, `/v1/models` shape |
| rag | `rag/tests/test_rag.py` | 14 | hashing embedding (EN/ZH), embedding adapter parity, factory default offline, chunking, persistence across instances, search/delete, ingest/search/delete API, ingest_dir API, session messages ordering/trim/delete, bad role rejection, facts |
| agent | `agent/tests/test_agent.py` | 38 | calculator tool loop end-to-end with context/memory/trace, tool-result round trip, confirmation gate (block/approved/auto), tool errors + unknown tool recovery, blocked input never calls model, PII sanitization, history/facts/context injection, output guardrail, gateway down 503, HTTP endpoints, HTTP cancel (499, task cleanup), tool unit tests (calculator/time/file sandbox/tools list), weather (parse, network error, tool loop, city extraction, history pre-fetch injection, pre-fetch failure), reasoning extraction/absence, model selection routing + 400s (thinking/non-thinking, unknown, no thinking model, default model), web search parsers (Bing + engine pages), engine chain cooldown/cache, agent web-search injection/sources/off/failure |
| ui | `ui/tests/test_ui.py` | 5 | PWA hooks + critical UI contract needles (model selector, Deep think gating, Pause, request_id, cancel endpoint, web toggle), manifest, service worker, icons, desktop entry point |

Total baseline: **75 tests**.

`scripts/verify.py` runs these four suites and additionally the `U-docs` architecture sync check (every route path and `TOOL_SPECS` tool must be documented in `docs/architecture.md`) and the `U-shots` screenshot sync check (README screenshots exist and match the current UI HTML hash).

## 3. Commands

```bash
# everything (from repo root)
.venv/bin/python -m pytest -q

# one project
.venv/bin/python -m pytest gateway/tests -q
.venv/bin/python -m pytest rag/tests -q
.venv/bin/python -m pytest agent/tests -q
.venv/bin/python -m pytest ui/tests -q

# one test / behaviour
.venv/bin/python -m pytest agent/tests/test_agent.py -q -k "weather"

# verification gates
.venv/bin/python scripts/verify.py
.venv/bin/python scripts/verify.py --live
.venv/bin/python scripts/verify.py --live --network
.venv/bin/python scripts/verify.py --json
```

`uv run pytest` also works; `.venv/bin/python` is preferred in this playbook so the result does not depend on uv re-syncing.

## 4. Test isolation rules (mandatory for new tests)

1. **No external network.** Mock `httpx` / `tools._weather_json` / `agent.search_fn` / `websearch` fixtures. Unit tests must pass with Wi-Fi off.
2. **No real gateway/rag/model.** Agent tests use `FakeClients` (`FakeGateway`, `FakeRag`) and `FunctionModel` scripts; HTTP tests use `TestClient` or `httpx.ASGITransport`.
3. **No shared mutable state.** Use `tmp_path` for workspaces, SQLite/Chroma temp dirs; never point tests at `*/data/` of the running services.
4. **No port binding.** ASGI transport / TestClient only; live ports are exercised solely by `scripts/verify.py --live`.
5. **Deterministic time/random.** Assert on structure, not wall-clock values (use `isinstance`/keys rather than exact timestamps).
6. **Clean up through APIs.** Live checks use unique ids (`verify-<check>-<timestamp>`) and delete sessions afterwards; do not delete or rewrite existing documents or user sessions.

## 5. Writing tests for a change

- **Bug fix → regression test first.** Reproduce the bug in a test that fails on the current code, then fix. Examples: `test_weather_prefetch_injected_into_prompt_with_history` (model ignores tools in history), `test_thinking_rejected_for_non_thinking_model` (backend enforcement), `test_http_cancel_stops_running_chat` (pause).
- **Feature → cover the contract, not the implementation.** Assert request/response fields, step records, source entries and error statuses.
- **Prompt/LLM behaviour → test the deterministic seam.** Unit tests use scripted `FunctionModel`s to assert what the agent injects (e.g. weather JSON in the user prompt, web results in the user prompt, facts/context in instructions). Real model adherence is verified in G2/G3.
- **Small-model regressions** are tested in two variants: fresh session and seeded-history session (`clients.rag.sessions["s1"] = [...]`).
- **New tool → four tests:** function happy path, function error path, `describe_tools()` membership, tool loop through the agent.
- **New UI control → needle test** in `ui/tests/test_ui.py` for the markup/JS that must stay, plus a manual browser row.

## 6. Mapping tests to requirements

Use the tables in [01-requirements-and-scope.md](01-requirements-and-scope.md). Every FR/NFR row names the verifying test(s) or checklist row. When adding an FR, add the mapping in the same commit.

## 7. Manual / browser verification procedure

For UI or integration changes:

1. Start or confirm the stack: `curl -s localhost:8101/health && curl -s localhost:8102/health && curl -s localhost:8103/health && curl -s localhost:8108/health`.
2. Open `http://127.0.0.1:8108` (or `uv run faris-ui-desktop` for the native window). Hard-reload to bypass caches if needed.
3. Walk the UI checklist rows: model selector lists configured models; Deep think disabled for non-thinking models and enabled for thinking models; send a math question and confirm steps/tokens; toggle Web search and confirm source link chips; send a slow thinking request and press Pause (message restored, status `paused` → `agent online`); New chat starts a fresh session.
4. Capture observed results in the change's verification notes (no screenshots required unless requested).
5. Desktop: `nohup .venv/bin/faris-ui-desktop > /tmp/faris_desktop.log 2>&1 &`, confirm log line `FarisAgent desktop window opened`, then `pkill -f faris-ui-desktop`. Closing/killing it must not stop services it did not start.

## 8. Known gaps (covered manually or accepted)

- PWA install prompt / offline shell (needs a real browser install; service worker requires secure context).
- Real reasoning output and latency of `qwen3:4b` (machine-dependent; checked in G3/pre-release).
- Third-party search engines and wttr.in availability/captchas (network smoke + accepted limitation).
- Mobile layout/safe-area rendering on a physical phone.
- Multi-process or concurrent load behaviour is out of scope for a local single-user tool.
