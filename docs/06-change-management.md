# 06 — Change Management

How changes enter, get classified, get verified and (if needed) get rolled back. The goal is simple: **new work must not break the contract in [01-requirements-and-scope.md](01-requirements-and-scope.md)**.

## 1. Change classes

| Class | Examples | Required gates | Notes |
| --- | --- | --- | --- |
| **A — Docs / wording** | README edits, comments, playbook typos | G4 | No code touched; still check links and `git status` |
| **B — Additive feature** | New tool, new endpoint, new optional request field, new UI control, new env var with default | G0, G1, G2, G3 (affected rows), G4 | Must not change existing defaults or response shapes |
| **C — Behaviour change** | Prompt change, tool-calling logic change, UI interaction change, default model change, guardrail pattern change | G0, G1, G2 (+`--network` if relevant), G3 (affected rows + UI), G4 | Needs a change request note and a regression test; owner approval |
| **D — Breaking / risky** | Removing/renaming fields or endpoints, changing default semantics, SQLite schema changes, Chroma embedding switch, dependency major upgrades, new required dependency | All gates + pre-release verification + migration/rollback note | Requires explicit owner approval, version bump (minor or major), data backup per [04](04-verification-and-release.md) §6 |
| **E — Emergency fix** | Hotfix for a regression or security issue | G0 (record red baseline), G1, G2, G3 (targeted), G4; full pre-release afterwards | Revert first if quick; keep scope minimal; write the regression test |

When unsure between B and C: if an existing user-visible outcome could change without the new feature being invoked, treat it as C.

## 2. Change request template

Copy into the issue/branch note/commit body:

```
Title:
Class: A | B | C | D | E
Motivation (why now):
Requirement(s): FR-xx / NFR-xx (new or affected) from docs/01
Scope in:  <files/projects>
Scope out (what is explicitly not touched):
Interface changes:
  - Endpoints/fields added or changed (additive?)
  - Tools added/changed (arguments, confirmation)
  - Config/env additions (name, default, docs)
  - UI controls affected (ids)
Compatibility: backwards compatible? yes/no; if no → migration/version note
Data impact: none | additive | destructive (backup plan)
Risks & mitigations:
Verification plan: G0 baseline, new/updated tests, --live/--network flags, G3 rows
Architecture: docs/architecture.md + docs/architecture.svg updated? (required for any new endpoint, tool, service, store, flow or dependency)
Screenshots: docs/screenshots refreshed? (required whenever the UI changes; run scripts/capture_screenshots.py)
Rollback: git revert safe? config/data restore needed?
```

## 3. Impact analysis checklist

For each project ask:

- **gateway**: does routing, fallback, `/v1/models` shape, guardrails regexes, trace SQLite, eval runner change? Do mock-provider tests still pass? Timeout/provider env docs updated?
- **rag**: does chunking, embedding mode, Chroma metadata, SQLite memory/facts schema change? Does existing persisted `rag/data` still load without re-ingest? If embeddings change → document "re-ingest into a fresh Chroma dir".
- **agent**: does the chat request/response shape, step records, sources entries, max-steps limit, confirmation gate, tool schema, or model-resolution logic change? Does weather pre-fetch/web injection still inject into the user turn? Do fresh-session and history-session behaviours both hold?
- **ui**: are existing element IDs/JS request fields kept? Is `Cache-Control: no-store` preserved? Does the service worker still bypass API calls? Does desktop launch logic remain flag-compatible?
- **cross-cutting**: README/root, project READMEs, `docs/01` tables, `docs/05` rows and `docs/architecture.md` (endpoint/tool inventories, diagrams) + `docs/architecture.svg` updated; `.env.example` updated; no secrets staged.
- **architecture rule**: any change adding/removing a service, endpoint, tool, model route, data store, external dependency or altering the request flow must update the diagram in the same commit (see [architecture.md](architecture.md) §9); `scripts/verify.py` `U-docs` enforces route/tool coverage.
- **screenshot rule**: any feature update that changes what the UI shows must refresh `docs/screenshots/` in the same commit (`scripts/capture_screenshots.py`); `scripts/verify.py` `U-shots` enforces freshness against the UI HTML hash.

## 4. Special procedures

### 4.1 Prompt and model-behaviour changes (Class C)

1. State the behaviour to change and add a deterministic test at the code seam where possible (injection, pre-fetch, gating). Prompt text alone is not a reliable fix for small models — see [02](02-development-workflow.md) §7.
2. Run unit suites (mock/FunctionModel tests).
3. Live-test **both** a fresh session and a session with seeded plain-text history using the default local model. Use `verify-*` session ids and delete them.
4. If the change affects thinking, also run one real thinking request to check timeout/reasoning passthrough.
5. Update README statements if the user-visible capability description changed.

### 4.2 Tool changes (Class B/C)

- Adding: function + `TOOL_SPECS` + `@agent.tool` wrapper + four tests (see [03](03-testing-strategy.md) §5) + README tool list + checklist row if reliability work exists.
- Changing an existing tool's arguments or meaning is Class D: add a new tool or a new optional argument instead.

### 4.3 Dependency upgrades (Class D)

1. `uv lock` / `uv sync --all-extras`; check resolved versions.
2. Run G1. Likely breakage points: PydanticAI message/model APIs (`OpenAIChatModel`, `Agent`, `UsageLimits`), LiteLLM router/custom provider registration, LlamaIndex/Chroma store API, FastAPI/Starlette test client.
3. Run G2 (`--live`, and `--network` if web/weather) against the real stack.
4. Walk G3 UI/desktop/thinking rows.
5. Commit `uv.lock` with the reason; note rollback = revert the commit and `uv sync`.

### 4.4 Data and config (Class D when destructive)

- SQLite: additive columns/migrations only; back up `gateway/data` and `rag/data` before changing schema code (commands in [04](04-verification-and-release.md) §6).
- Chroma: replacing embedding model requires a fresh directory + re-ingest (`POST /v1/ingest_dir`); never mix old/new vectors.
- `.env`: changes are local and untracked; document the old values in the change note so rollback is possible.
- Never delete user data directories as part of debugging or resetting.

### 4.5 External service fragility (weather, search engines)

- Treat wttr.in/search-chain failures as environment failures unless unit tests or parser logic broke. Record the error output; retry; do not "fix" by weakening tests or by making external calls required for unit gates.
- Keep failure paths graceful: tool errors are recorded and returned to the model; web search failures are ignored.

## 5. Approval and review rules

- Classes A/B: developer self-review allowed; still record gates.
- Classes C/D: owner approval required before merge/push to `main` for D; write the rationale in the commit.
- Review checklist (any class):
  - [ ] Requirement referenced; change is additive or migration is documented
  - [ ] Tests added/updated (fail first for bug fixes)
  - [ ] No open ports/network in unit tests
  - [ ] No secrets/data staged; `.env` untouched
  - [ ] README(s) and baseline docs updated
  - [ ] Architecture diagram updated (`docs/architecture.md` + `docs/architecture.svg`) and `U-docs` PASS
  - [ ] Screenshots refreshed (`docs/screenshots/` + README) and `U-shots` PASS (if UI changed)
  - [ ] Verification evidence recorded

## 6. Risk register (living)

| Risk | Trigger | Mitigation | Owner action |
| --- | --- | --- | --- |
| Local model stops calling tools in long history | Small-model behaviour change | Deterministic pre-fetch/injection + regression tests | Add deterministic path rather than more prompt text |
| Gateway timeout / provider outage | Slow thinking model, Ollama down | `FARIS_GATEWAY_TIMEOUT`, 503/502 handling, `/health` | Check Ollama, provider env, gateway log |
| Search captcha / HTML change | External engines | Multi-engine chain, cooldown/cache, graceful ignore | Update parser with fixture-based tests |
| wttr.in unavailable | External API | `ToolError`, failed step, manual check only | Verify network, not code |
| Regression in existing feature | Any B/C/D change | G0 baseline + gates + checklist | Revert, regression test, fix forward |
| Secret in git | Careless `git add` | `.gitignore`, G4 hygiene | Unstage, rotate; never rely on deletion commit |
| Data loss (RAG/memory) | Destructive schema/embedding change | Backup procedure, migration note | Restore backup, re-ingest |

## 7. Rollback quick reference

- **Code**: `git revert <sha>` → push → restart affected service(s) → verify. Never force-push `main`.
- **Release**: mark the GitHub release pre-release or publish a patch release pointing to the previous tag.
- **Config**: restore `.env` values (recorded in change note) → restart service.
- **Data**: stop service → restore `rag/data` / `gateway/data` from the backup taken before the change → start service → verify.
- **Full local reset (last resort, owner only)**: stop services; `git checkout <last-good-tag>` (working tree clean first); data dirs are untracked and preserved unless explicitly restored. See [04-verification-and-release.md](04-verification-and-release.md) §6.

## 8. Post-change updates

After **every** feature change (any class B–E), and when a lesson emerges:

1. Update `docs/architecture.md` (endpoint/tool tables, Mermaid diagrams, stores, external dependencies, feature map) and regenerate `docs/architecture.svg` via `scripts/architecture_diagram.py`; confirm `U-docs` passes. This is mandatory even for small features.
2. Refresh README screenshots (`scripts/capture_screenshots.py`) whenever the UI changed; commit `docs/screenshots/` + `ui.sha256`; confirm `U-shots` passes.
3. Update `docs/01` FR/NFR table if the contract changed (additively).
4. Update `docs/05` rows if user-visible behaviour or verification steps changed.
5. Update this risk register if a new risk or mitigation appeared.
6. Add a regression test that would have caught the issue.
