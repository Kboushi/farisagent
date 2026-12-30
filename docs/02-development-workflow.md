# 02 — Development Workflow

How to make a change without breaking features that already work. The core rule:

> **Baseline first, additive change, full gate after.**

## 1. Environment setup

```bash
cd farisagent
uv sync --all-extras          # creates .venv with all four members + pytest + pywebview
.venv/bin/python -m pytest -q # expect 75 passed at baseline
```

- Python 3.12 (`.python-version`); all members require `>=3.11`.
- `uv.lock` is committed; dependency changes must update it (`uv lock` / `uv add`).
- The virtualenv is at `.venv/`; use `.venv/bin/python` (or `uv run ...`) consistently.
- No global tools are required. (`gh` CLI, if present, lives at `~/.local/bin/gh`.)

## 2. Repository layout and ownership

```
farisagent/
├── gateway/   :8101  LiteLLM router, guardrails, traces/evals   (own pyproject, README, tests, .env.example)
├── rag/       :8102  LlamaIndex + Chroma + SQLite memory        (own pyproject, README, tests, .env.example)
├── agent/     :8103  PydanticAI agent, tools, web search        (own pyproject, README, tests, .env.example)
├── ui/        :8108  static page + PWA + pywebview desktop      (own pyproject, README, tests, .env.example)
├── scripts/
│   ├── dev.py                  start any subset of services
│   ├── verify.py               regression gate (unit + live smoke + docs/screenshots sync)
│   ├── architecture_diagram.py regenerates docs/architecture.svg
│   └── capture_screenshots.py  refreshes README screenshots from the running UI
├── docs/           this playbook + architecture.md / architecture.svg + screenshots/
├── README.md       root overview
├── LICENSE         Apache-2.0
└── pyproject.toml  uv workspace definition (no [project] table on purpose)
```

Rules that keep the four projects independent (an explicit product decision):

1. Every service keeps its **own** `pyproject.toml`, `config.py` / settings, `.env.example`, README and tests. Do not introduce a shared config module or a single root `.env`.
2. Cross-service communication happens **only over HTTP** using the base URLs in each service's config (`FARIS_GATEWAY_URL`, `FARIS_RAG_URL`).
3. A service must start and serve its own endpoints when its dependencies are down (agent returns 503/degrades, gateway is independent, rag is independent).
4. The root `pyproject.toml` must stay workspace-only.

## 3. Configuration and secrets

- All runtime data lives in untracked folders: `gateway/data/`, `rag/data/`, `agent/data/`, `ui/data/`; logs during development go to `/tmp/faris_*.log`.
- `.env` files are **never** committed; only `.env.example` templates are.
- Precedence: real shell environment variables > `<service>/.env` > code defaults.
- Every new setting:
  1. has a default that keeps current behaviour,
  2. is documented in that project's README env table and `.env.example`,
  3. never logs secret values.
- When testing a new config path, prefer a temporary alternate port (`FARIS_*_PORT`) or a temp data dir rather than editing the user's running `.env`.

## 4. Compatibility rules (the non-regression contract)

These rules apply to every change:

| Area | Allowed | Not allowed without migration note + version bump |
| --- | --- | --- |
| HTTP endpoints | Add new endpoints | Remove/rename endpoints, change success shape incompatibly |
| Request bodies | Add optional fields with defaults | Making a new or existing field required |
| Response bodies | Add fields; keep existing keys, types and meanings | Renaming/removing keys, changing types |
| Model catalog | Add entries / capability flags | Removing `faris-default`, changing `id` semantics |
| Tools | Add tools + `TOOL_SPECS` entry | Changing existing tool argument names or semantics |
| UI | Add controls, keep existing element IDs and request fields | Removing IDs/texts that tests or users rely on |
| Config | Add optional env var with default | Changing defaults so existing `.env` stops working |
| Data | Additive SQLite columns / new Chroma metadata keys | Destructive schema changes without a migration rule |

Backwards-compatible examples from this project:

- Adding `model` / `thinking` while keeping `"auto"` and `"thinking"` working.
- Adding `{id, model, role, thinking}` fields to `/v1/models` while keeping prior keys.
- Adding a `get_weather` tool and weather pre-fetch without changing the chat response shape (it only adds a normal `tool_call` step).

## 5. Daily development loop

```
G0  Baseline      .venv/bin/python scripts/verify.py  (+ --live if services run)
    │             record the numbers (tests passed); if already red, stop and say why
    ▼
    Branch        git checkout -b feat/<slug>   (or fix/<slug>); keep main releasable
    │
    ▼
    Change        smallest edit that satisfies the requirement; touch one project at a time
    │             when possible; update/add tests with the code
    ▼
G1  Unit gate     .venv/bin/python -m pytest -q   (all 4 suites green)
    │
    ▼
G2  Live smoke    restart the changed service(s); .venv/bin/python scripts/verify.py --live
    │             (use --network for weather/web-affecting changes)
    ▼
G3  Manual rows   walk the rows in 05-regression-checklist.md touched by the change
    │
G4  Hygiene       docs/READMEs + architecture diagram + screenshots updated,
                  git status reviewed (no .env/data), commit, push
```

For a pure docs change: G0 and G4 only (no code executed).

### Restarting a service safely

```bash
pkill -f faris_agent; sleep 1
(nohup .venv/bin/python -m faris_agent > /tmp/faris_agent.log 2>&1 &)
sleep 3; curl -s http://127.0.0.1:8103/health
```

Modules: `faris_gateway`, `faris_rag`, `faris_agent`, `faris_ui`. Use `scripts/dev.py --only gateway,rag` to start subsets in the foreground. Only restart the service you changed unless a contract changed.

## 6. How to add things safely

### 6.1 A new agent tool

1. Implement a plain function in `agent/src/faris_agent/tools.py` that validates input and raises `ToolError` on expected failures.
2. Add a `TOOL_SPECS` entry (`name`, `description`, `parameters`, `requires_confirmation`).
3. Register a thin `@agent.tool` wrapper in `agent/src/faris_agent/agent.py` that calls `run_step(...)` so the call is recorded in `steps` and passes the confirmation gate when required.
4. Test it at three levels: plain function (happy + error), `describe_tools()` contains it, tool loop with `FunctionModel`.
5. If small-model reliability matters, do **not** rely on prompt instructions alone — see §7. Add deterministic handling (like weather pre-fetch) and a test for it.
6. Update `agent/README.md` tool list and root README features if user-facing.
7. Update `docs/architecture.md` §5 tools table (exact tool name) + regenerate `docs/architecture.svg` — `U-docs` in `scripts/verify.py` fails if the tool name is missing.

### 6.2 A new endpoint or field

1. Add it; keep old fields/defaults intact.
2. Add/extend a `TestClient` test in the owning project (`gateway/tests`, `rag/tests`, `agent/tests`, `ui/tests`).
3. Update the endpoint table in that project's README.
4. Add a checklist row in [05-regression-checklist.md](05-regression-checklist.md) if it is user-visible.
5. Add the path to `docs/architecture.md` §4 endpoint inventory (and the Mermaid/SVG flow if it is a new capability) — `U-docs` fails if a route path is missing.

### 6.3 A new UI control or behaviour

1. Edit `ui/src/faris_ui/static/index.html` (no build step). Keep existing element IDs and CSS variables.
2. Add a needle test in `ui/tests/test_ui.py` for the critical markup/JS contract.
3. Verify in the browser (or the in-app Browser) that the page loads with `Cache-Control: no-store`, existing controls still work, and the new control does not break the request body shape.
4. Walk the UI rows in the regression checklist.
5. If the control introduces a new capability/flow, update `docs/architecture.md` (§8 feature map, flow) and regenerate the SVG.
6. Refresh the README screenshots (`docs/screenshots/`) so the new control/behaviour is visible — see §6.7.

### 6.4 Prompt or model-behaviour changes

- Prompt changes are **behaviour changes**: run unit tests, then live checks on both a fresh session and a session with existing history (use distinct `session_id`s ending in `verify-*` and delete them afterwards).
- Never weaken deterministic paths (weather pre-fetch, web-result injection, thinking capability gate) to "let the model decide".
- Prefer changing code over adding more prompt text when a small model must be reliable.
- Keep `SYSTEM_PROMPT` language-neutral and language-matching ("Reply in the same language as the user").

### 6.5 Dependency or config template changes

Follow [06-change-management.md](06-change-management.md) §4 (class D): update `uv.lock`, run G1 + G2 + relevant G3 rows, note the reason in the commit message.

### 6.6 Architecture diagram update (mandatory after every feature)

Every feature ships with its architecture update in the **same commit**:

1. Update `docs/architecture.md`: endpoint inventory (§4), tools table (§5), Mermaid component/sequence diagrams (§1–§2), stores (§6), external dependencies (§7), feature map (§8) as applicable.
2. Regenerate `docs/architecture.svg`:
   ```bash
   .venv/bin/python scripts/architecture_diagram.py
   ```
   (or hand-edit the SVG if you prefer; the layout script lives at `scripts/architecture_diagram.py`).
3. Run `.venv/bin/python scripts/verify.py` — `U-docs` fails if any registered route path or `TOOL_SPECS` tool is missing from `docs/architecture.md`.
4. Add `architecture: docs/architecture.md + docs/architecture.svg updated` to the verification block.

### 6.7 Screenshot update (mandatory after every feature update)

Screenshots in the README are part of the product; the same commit must refresh them whenever a feature changes what the UI shows (new control, new answer block, new flow, visible copy):

1. Capture from the real running UI (not mockups, no personal data or secrets in frame):
   ```bash
   # services running against Ollama; captures chat.png + deep-think.png and updates ui.sha256
   .venv/bin/python scripts/capture_screenshots.py
   # chat.png only (e.g. no thinking model configured)
   .venv/bin/python scripts/capture_screenshots.py --skip-think
   ```
   The script drives the actual web page, cleans up its `verify`-like sessions, writes `docs/screenshots/*.png` and updates `docs/screenshots/ui.sha256`.
2. If a feature needs a new screenshot (not `chat.png` / `deep-think.png`), save it under `docs/screenshots/`, reference it from `README.md`, and add it to the README screenshots table.
3. Run `.venv/bin/python scripts/verify.py` — `U-shots` fails if a PNG is missing, not referenced in README, or if `ui.sha256` no longer matches `ui/src/faris_ui/static/index.html` (i.e. the UI changed without refreshing screenshots).
4. Add `screenshots: docs/screenshots refreshed (U-shots PASS)` to the verification block.
5. Backend-only changes that are not visible in the UI: screenshots may stay, but confirm the existing screenshots still truthfully show the UI; refresh if in doubt.

## 7. Lessons baked into the workflow

- **Small models drop tool calls in long plain-text history** (qwen2.5:3b): system-prompt nudges failed 3/3; only moving data into the **user turn** worked. Rule: for reliability-critical data, inject into the user prompt and test with a seeded history session.
- **LiteLLM timeout vs slow thinking models**: `FARIS_GATEWAY_TIMEOUT` defaults to 60 s; local thinking takes ~60–70 s. Rule: timeout changes are config-only, documented, and verified with a real thinking call.
- **Static UI caching**: `index.html` is served with `Cache-Control: no-store`; the service worker must not cache API calls. Do not remove those headers.
- **UI hidden state**: `[hidden]{display:none!important}` is required because flex classes override the `hidden` attribute; keep it when adding hidden controls.
- **Test seams**: `Agent(clients, model=FunctionModel(...))`, `search_fn`, and `monkeypatch.setattr(tools, "_weather_json", ...)` exist so unit tests stay offline and fast. Use them instead of hitting the network.

## 8. Coding standards

- Python: type hints on public functions, small modules, no comments that restate code; explain *why* only for non-obvious workarounds (e.g. the weather pre-fetch rationale).
- FastAPI: `HTTPException(status, detail)` for API errors; request validation via Pydantic models; keep route tables documented.
- Tests: `test_<behaviour>` names; arrange-act-assert; no sleeps except tiny async-cancel scenarios; no real external network; no reliance on the developer's `.env` or existing data dirs.
- Frontend: plain JS/CSS in `index.html`; follow system color scheme; accessible labels (`aria-label`, `aria-pressed`).
- Do not add abstractions, flags or dependencies for hypothetical future needs; keep each change focused.
- English for code, docs, READMEs and UI strings (public repo convention).

## 9. Git conventions

- Branch from `main`: `feat/<slug>`, `fix/<slug>`, `docs/<slug>` for anything non-trivial; tiny doc fixes may go straight to `main`.
- Commit messages: imperative summary ≤ 72 chars, body explains *why*; one logical change per commit.
- Before committing: `git status` and `git diff --cached --stat`; confirm no `.env`, `data/`, `.venv`, logs or tokens are staged.
- Never rewrite `main` history that has been pushed; do not force-push.
- Remote: `git@github.com:Kboushi/farisagent.git` (SSH); push `main` after G4. Releases are tagged `vX.Y.Z` and published with `gh release create` (see [04](04-verification-and-release.md) §5).
- Secrets: if a secret is ever staged, unstage and rotate it; do not rely on a later deletion commit.

## 10. Definition of done for any code change

1. Requirement (FR/NFR or change request) is stated and satisfied.
2. Tests added/updated: at least one test fails without the change and passes with it (for bug fixes) or covers the new behaviour (for features).
3. G1, G2 green; affected G3 checklist rows walked and noted.
4. README(s) and `docs/01-requirements-and-scope.md` updated if behaviour or contract changed.
5. **Architecture diagram updated** in the same commit: `docs/architecture.md` (+ inventory/diagrams) and `docs/architecture.svg`; `scripts/verify.py` passes including `U-docs`.
6. **Screenshots refreshed** when the feature changes what the UI shows: `docs/screenshots/` + README table + `ui.sha256`; `scripts/verify.py` passes including `U-shots`.
7. No unrelated edits; working tree clean after commit; pushed (or explicitly left local with a note).
