# 00 — Project Charter (Initiation)

## 1. Background

FarisAgent is a **local-first AI agent platform** that runs entirely on the developer's Mac with free local models (Ollama) and no API keys. It combines four framework-backed services:

- **LiteLLM** for model routing and fallback (`gateway`, port 8101)
- **LlamaIndex + Chroma** for retrieval and memory (`rag`, port 8102)
- **PydanticAI** for the agent loop and tools (`agent`, port 8103)
- A plain static **web / PWA / pywebview desktop** UI (`ui`, port 8108)

The project is both a working personal assistant and a learning vehicle for production-style AI-agent architecture (gateway → RAG → agent → UI). The codebase is public at <https://github.com/Kboushi/farisagent> under Apache-2.0.

## 2. Goals

| ID | Goal | How we know it is met |
| --- | --- | --- |
| G-1 | One chat UI that works on local Ollama models with no paid API | Web UI at `:8108`, desktop window via `uv run faris-ui-desktop`, both answering through Ollama |
| G-2 | Real agent capabilities, not just chat | Model selector, Deep think for thinking-capable models, Web search, built-in `get_weather`, calculator/time/file tools with confirmation gate, Pause/cancel |
| G-3 | Retrieval and memory | RAG ingest/search/context over Chroma, per-session history and user facts in SQLite |
| G-4 | Governance and observability | Guardrails (injection/PII/tool policy), token accounting, traces, stats, eval runs in the gateway |
| G-5 | Zero-regression development | Every change passes the G0–G4 gates in [04-verification-and-release.md](04-verification-and-release.md); existing features listed in [01-requirements-and-scope.md](01-requirements-and-scope.md) keep passing |
| G-6 | Offline demo | `FARIS_GATEWAY_PROVIDER=mock` runs the whole stack deterministically with no model |

## 3. Non-goals

- Multi-user hosting, authentication beyond optional gateway API keys, or cloud deployment.
- Training or fine-tuning models.
- Replacing production gateways/vector DBs (this is a local, single-machine platform; SQLite/Chroma files live under untracked `data/` folders).
- A native Swift app; the desktop client is the existing web UI in a pywebview (WKWebView) window.
- Packaged `.app` / DMG installers (possible future work, not part of the current baseline).

## 4. Deliverables

| Deliverable | Location | Notes |
| --- | --- | --- |
| `gateway` service | `gateway/` | Own `pyproject.toml`, README, tests, `.env.example` |
| `rag` service | `rag/` | Own `pyproject.toml`, README, tests, `.env.example` |
| `agent` service | `agent/` | Own `pyproject.toml`, README, tests, `.env.example` |
| `ui` service | `ui/` | Own `pyproject.toml`, README, tests, `.env.example`; static assets in `src/faris_ui/static/` |
| Dev launcher | `scripts/dev.py` | Starts any subset of the four services |
| Verification gate | `scripts/verify.py` | Unit + live smoke checks, JSON output option |
| Documentation | `README.md`, per-project `README.md`, `docs/` | This playbook |
| License | `LICENSE` | Apache-2.0 |

Each service is standalone: it has its own config module, environment template, README and test suite, and can run on its own.

## 5. Scope

**In scope**

- All four services, their HTTP APIs, the agent tools, the web/PWA/desktop UI, local Ollama support, mock mode, tests and documentation.
- Incremental, backwards-compatible additions to the baseline described in [01-requirements-and-scope.md](01-requirements-and-scope.md).

**Out of scope (current baseline)**

- Streaming responses (SSE), MCP client/server tools, persistent usage ledger in the gateway (listed as roadmap in the root README).
- Windows/Linux desktop packaging.
- Hosted/remote deployment, multi-tenant auth.

Scope changes follow [06-change-management.md](06-change-management.md).

## 6. Success criteria (acceptance of the baseline)

1. `.venv/bin/python scripts/verify.py` reports **all unit suites passing** (baseline: gateway 18, rag 14, agent 38, ui 5 = **75 tests**).
2. `scripts/verify.py --live` passes against running services: health of all 4 services, model catalog, guardrail block, calculator tool call, thinking-rejection 400, cancel endpoint, UI static assets, RAG search.
3. Every feature in [01-requirements-and-scope.md](01-requirements-and-scope.md) has a passing automated test or a manual checklist row in [05-regression-checklist.md](05-regression-checklist.md).
4. No secret or runtime data is tracked by git (`.env`, `data/`, `.venv` ignored).
5. README (root + per project) and `docs/` describe the shipped behaviour.

## 7. Roles and responsibilities

This is a single-owner project; the roles below are hats worn during each change, not separate people.

| Role | Responsibility |
| --- | --- |
| Owner / product | Decides scope, approves change requests, prioritises roadmap. |
| Developer | Implements changes following [02-development-workflow.md](02-development-workflow.md); writes or updates tests. |
| Verifier | Runs the gates in [04-verification-and-release.md](04-verification-and-release.md), fills the regression checklist for affected areas, signs off. |
| Release manager | Version bump, tag, push, GitHub release; confirms rollback point. |

For small changes one person can play all four roles, but the **gate outputs must still be produced**.

## 8. Milestones

| Milestone | Content | Entry criteria | Exit criteria |
| --- | --- | --- | --- |
| M0 Baseline (done 2026-12-30) | Four services, local Ollama, model selector + Deep think, Pause, Web search chain, `get_weather`, RAG/memory, guardrails/traces/evals, 75 tests, GitHub publication | — | G1–G4 pass on clean checkout |
| M1 Hardening | Executable regression gate (`scripts/verify.py`), full playbook docs, packaging decision for desktop | M0 | verify script green in unit and live modes |
| M2 Platform growth | Roadmap items chosen by owner (streaming, MCP, usage ledger) | M1 + change request | Per-change G0–G4 gates; no regression in checklist |

## 9. Resources and constraints

- Runs on a single Apple Silicon MacBook (16 GB) with Python 3.12 and `uv`; no Homebrew dependency.
- Local models: `qwen2.5:3b` (fast, default) and `qwen3:4b` (thinking; slow, needs a large gateway timeout).
- No paid API keys required; optional OpenAI-compatible endpoints can be configured in `gateway/.env`.
- Fixed localhost ports: 8101 gateway, 8102 rag, 8103 agent, 8108 ui. Tests must not require network beyond localhost (live smoke's `--network` checks are opt-in).
- External network features (wttr.in, the keyless search chain) are best-effort and can be captcha-limited; they must never be required for the unit gate.

## 10. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Small local model (qwen2.5:3b) stops calling tools once history has plain-text answers | High (observed) | Weather answers degrade in old sessions | Deterministic pre-fetch + user-turn injection for weather; regression tests `test_weather_city_detection`, `test_weather_prefetch_injected_into_prompt_with_history`; see [02](02-development-workflow.md) §6 |
| Slow/offline thinking model times out | Medium | Deep think 502/503 | `FARIS_GATEWAY_TIMEOUT=300` in `gateway/.env`; thinking is opt-in; timeout documented |
| Search engines captcha or change HTML | High over time | Web search empty | Multi-engine chain with cooldown/cache; web search is optional per request; failure is ignored (`test_agent_web_search_failure_is_ignored`) |
| Weather API (wttr.in) unavailable | Medium | `get_weather` error | Tool error is reported to the model and recorded as a failed step; not part of the unit gate |
| Breaking an existing UI/API while adding a feature | Medium | Regression | Baseline-first workflow + additive contract rules ([02](02-development-workflow.md) §4) + checklist ([05](05-regression-checklist.md)) |
| Secrets or local data committed | Low | Leak | `.gitignore` covers `.env`, `data/`, `.venv`; G4 checks `git status` before commit |
| Port conflicts / stale processes | Medium | Local checks fail confusingly | `scripts/dev.py` + health checks in `scripts/verify.py --live`; document restart procedure |
| Model/server behaviour differs (mock vs Ollama vs OpenAI) | Medium | Tests pass but real run fails | Unit tests use fakes (deterministic); live smoke runs against the configured provider; manual checklist rows for provider-sensitive features |

## 11. Change control

Any change beyond a typo or doc wording is classified and processed per [06-change-management.md](06-change-management.md). The non-negotiable rule:

> A change may **add** endpoints, fields, tools, settings or UI controls. It may not remove, rename or change the default meaning of anything listed in the requirements baseline without an explicit migration note, a version bump, and the owner's approval.

## 12. Acceptance sign-off

- [ ] G1 unit gate green (75+ tests)
- [ ] G2 live smoke green (or services not running and fix verified via unit + manual notes)
- [ ] G3 checklist rows for the changed areas walked and recorded
- [ ] G4 docs updated, working tree clean of secrets/data, commit + push (+ issue/PR note where used)
