# 04 — Verification and Release

This is the gate system that guarantees a change does not break existing functionality. Gates are cumulative: a later gate does not excuse an earlier failure.

## 1. Gates

| Gate | Name | When | Command / action | Pass criteria |
| --- | --- | --- | --- | --- |
| **G0** | Baseline | Before editing any code | `scripts/verify.py` and, if services are running, `scripts/verify.py --live` | All unit suites pass; live checks pass. If already red, record it and stop — do not mix pre-existing breakage with your change |
| **G1** | Unit | After each meaningful edit | `.venv/bin/python scripts/verify.py` (or `-m pytest -q`) | All 75+ tests pass, no errors, no network needed |
| **G2** | Live smoke | After integrating/restarting changed services | Restart changed service(s); `.venv/bin/python scripts/verify.py --live` (add `--network` if weather/web search affected) | All live checks pass; network checks attempted and results recorded |
| **G3** | Manual features | When UI/desktop/prompt/provider behaviour changed; always before release | Walk the affected rows of [05-regression-checklist.md](05-regression-checklist.md) | Every walked row matches its expected result; deviations recorded and resolved |
| **G4** | Release hygiene | Before commit / push / release | `git status`, `git diff --cached --stat`, README/docs check, architecture diagram review | Only intended files staged; no `.env`, `data/`, `.venv`, logs or secrets; docs updated; **architecture diagram (`docs/architecture.md` + `architecture.svg`) matches the code and `U-docs` passes**; **README screenshots refreshed when the UI changed and `U-shots` passes**; commit message explains why |

### Baseline vs after-change comparison

Record the two numbers and the live check table (pass/fail/skip) in the commit body or the change note. Example:

```
Verification:
- G0 baseline: 75 passed
- G1 after:    77 passed (new: test_x, test_y)
- G2 live:     9 pass / 0 fail / 1 skip (network checks not run)
- G3:          R-04, R-05 walked (UI not touched)
- Architecture: docs/architecture.md + docs/architecture.svg updated (U-docs PASS)
- Screenshots:  docs/screenshots refreshed (U-shots PASS)
```

A change is rejected if any previously passing check now fails and the failure is not clearly caused by an unrelated pre-existing condition agreed with the owner.

## 2. Verification script behaviour

`scripts/verify.py`:

- **Unit mode (default):** runs `pytest -q` for `gateway/tests`, `rag/tests`, `agent/tests`, `ui/tests` and reports per-suite passed counts plus a total.
- **`U-docs` architecture sync:** scans every `@app.get/post/delete/put` route path under the four `src/` folders and every `TOOL_SPECS` name in `agent/src/faris_agent/tools.py`, and fails if any of them is missing from `docs/architecture.md`. This is what makes "update the architecture diagram after every new feature" enforceable rather than optional.
- **`U-shots` screenshot sync:** checks `docs/screenshots/*.png` exist, are valid non-empty PNGs, are referenced from `README.md`, and that `docs/screenshots/ui.sha256` matches the current `ui/src/faris_ui/static/index.html` hash. A UI change without refreshed screenshots fails verification (refresh with `scripts/capture_screenshots.py`).
- **`--live`:** requires the four local services:
  - `L-01` health 200/`status: ok` for gateway :8101, rag :8102, agent :8103, ui :8108
  - `L-02` agent `/v1/models` returns a list with a `default` entry; entries expose boolean `thinking`
  - `L-03` guardrail: chat with an injection phrase → `blocked: true`, reply starts with `Request blocked by guardrails`
  - `L-04` calculator: chat `what is 12*(3+4)?` → reply contains `84`, a successful `calculator` tool step exists
  - `L-05` thinking gate: chat with `model: faris-default, thinking: true` → HTTP 400
  - `L-06` cancel: `/v1/agent/cancel` with an unknown id → `{"cancelled": false}`
  - `L-07` rag search: `POST /v1/search` returns ranked results (skipped if rag has 0 chunks)
  - `L-08` UI: `/` contains the Pause control and is served with `Cache-Control: no-store`; manifest and service worker return 200
  - Sessions created by the smoke run are deleted at the end (`DELETE /v1/sessions/{id}`).
- **`--network`** (with `--live`): `L-09` weather chat (`深圳天气怎么样`) has a successful `get_weather` step and a non-empty reply; `L-10` web search (`web_search: true`) returns at least one `sources` entry with `source: "web"`. Failures here can be caused by external sites — record them, do not treat as code regressions without checking the engine/API manually.
- **`--json`:** prints a JSON object with `unit`, `live`, `ok` for change notes.
- Exit code is `0` only if all executed checks pass; `1` otherwise; `2` for usage/connection problems in live mode.

## 3. Regression protocol (what "won't break existing features" means in practice)

1. **Know the baseline.** G0 must be green before you start; never start on a red tree without noting why.
2. **Small scope.** One requirement/change per branch; avoid drive-by refactors in behaviour files.
3. **Contract changes are additive.** Follow the compatibility table in [02](02-development-workflow.md) §4. If a breaking change is genuinely required, it needs an explicit change request ([06](06-change-management.md)), a version bump and a doc note.
4. **Test the risk, not the code.** Every bug fix adds a regression test that failed before the fix. Every new deterministic path (like weather pre-fetch) adds a test for the failure mode it protects against.
5. **Check both session shapes for model behaviour.** Fresh session and history-loaded session (small models behave differently — see [02](02-development-workflow.md) §7).
6. **Run the live gate on the real provider.** Unit tests are deterministic fakes; G2 catches integration drift (model ids, gateway timeout, PydanticAI upgrades, missing env).
7. **Restart only what changed.** Use the per-service restart commands; check `/health` before and after.
8. **Protect local data.** Never delete `gateway/data/evals.db`, `rag/data/chroma`, `rag/data/memory.db` during verification. Live checks must clean up after themselves via APIs, not by deleting files.
9. **Record evidence.** Verification block in the commit/notes (see §1 example). No evidence = not verified.

## 4. Pre-release verification (milestone / release)

1. Clean environment check:
   - `git status` clean, on `main`, synced with `origin/main`.
   - `.venv/bin/python -m pip list >/dev/null` is not needed; instead run `uv sync --all-extras` on a fresh checkout or after lock changes.
2. Run full gates on the release commit:
   - G1: `scripts/verify.py`
   - G2 + L3: `scripts/verify.py --live --network` (services running against the default configuration; note provider: mock vs Ollama vs OpenAI)
   - G3: UI rows in the checklist (web page + desktop window launch + Pause/Deep think/Web search/model selector), provider-specific rows (thinking latency, weather, web search)
3. Hygiene: root README, per-project READMEs, `docs/01-requirements-and-scope.md` baseline table (test counts/versions) updated; `docs/architecture.md` + `docs/architecture.svg` reflect the current topology (regenerate the SVG via `scripts/architecture_diagram.py` if in doubt); README screenshots refreshed (`scripts/capture_screenshots.py`) and `U-shots` passes; no secrets staged.
4. Version numbers: bump the `version` in each changed project's `pyproject.toml` (current baseline: gateway/rag/agent `0.3.0`, ui `0.1.0`). Update `uv.lock` only if dependencies changed.

## 5. Release procedure

```bash
export PATH="$HOME/.local/bin:$PATH"      # gh CLI location on this machine
cd farisagent
git tag -a v0.X.Y -m "FarisAgent v0.X.Y: <summary>"
git push origin main --tags
gh release create v0.X.Y --title "v0.X.Y" --notes "<highlights, verification summary>"
```

- Annotated tags; tag only commits that passed the pre-release verification.
- Release notes: user-visible changes, verification numbers (unit total, live checks), known limitations/upgrades (e.g. "requires re-ingest if embedding mode changed").
- Not every change produces a release; releases are cut at milestone boundaries.
- The repository is published at <https://github.com/Kboushi/farisagent> (public, Apache-2.0).

## 6. Rollback plan

If a regression is found after commit/push/release:

1. **Stop the bleeding.** If services are running broken code, check out the last good commit (or `git revert`) and restart the affected service(s); confirm `/health` and `scripts/verify.py --live`.
2. **Revert, don't rewrite.** `git revert <bad-sha>` creates a forward commit on `main`; do not force-push `main`. Push the revert. If a release was cut from the bad commit, publish a patch release (`v0.X.Y+1`) or mark the release as pre-release and point users to the previous tag.
3. **Preserve data.** Do not delete `data/` folders. If a change altered Chroma embeddings or SQLite schema, restore from a copy taken before the change (see "data backup" below) or re-ingest as documented in the change note.
4. **Restore config.** If the regression came from `.env` changes, restore the previous values and restart; `.env` is not in git, so keep a manual note of the change in the commit message/change note.
5. **Post-mortem.** Add a failing-first regression test that captures the broken contract, fix forward, run all gates, and update this playbook/checklist if a new class of risk was found.

### Local data backup before risky changes

Risky changes = anything touching RAG ingestion/embedding, SQLite memory, or gateway trace DB:

```bash
cp -R rag/data /tmp/farisagent-rag-data-backup-$(date +%Y%m%d%H%M)
cp -R gateway/data /tmp/farisagent-gateway-data-backup-$(date +%Y%m%d%H%M)
```

Restoring is copying the folder back while the service is stopped.

## 7. Incident / regression template

```
Title: <what broke, where>
Detected at: <gate / manual row / user report>
Last known good: <commit or tag>
Symptom: <expected vs actual, request/response or UI steps>
Affected FRs: <ids>
Root cause: <one paragraph; code path and why tests missed it>
Fix: <commit>; new regression test: <name>
Verification: G0/G1/G2/G3 results
Follow-up: <playbook/checklist updates, data/config notes>
```

## 8. What a regression check must never do

- Never delete or truncate user data directories as a "reset".
- Never modify the user's `.env` files or running services' ports without restoring them.
- Never assert correctness from unit tests alone for provider/UI/third-party features.
- Never commit with `.env`, `data/`, `.venv`, logs or tokens staged.
- Never push or tag without the evidence block from §1.
- Never ship a new endpoint or tool without updating `docs/architecture.md` + `docs/architecture.svg` in the same commit (`U-docs` will fail the gate).
- Never ship a UI change without refreshed `docs/screenshots/` (`U-shots` will fail the gate) or with screenshots containing secrets/personal data.
