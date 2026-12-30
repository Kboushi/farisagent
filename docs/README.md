# FarisAgent Engineering Playbook

The process for taking FarisAgent from idea to released feature without breaking what already works: **initiation → requirements → development → testing → verification → release**.

Every change to the project follows this playbook. Each stage has a document and an exit gate; a change is not "done" until every gate it triggers has passed.

## Documents

| # | Document | Stage | Question it answers |
| --- | --- | --- | --- |
| 00 | [Project charter](00-project-charter.md) | Initiation | Why does this project exist, what is in scope, how is success measured? |
| 01 | [Requirements and scope](01-requirements-and-scope.md) | Requirements | What are the contracts that must keep working? (FR/NFR baseline) |
| 02 | [Development workflow](02-development-workflow.md) | Development | How do I set up, make a change, and keep existing behaviour intact? |
| 03 | [Testing strategy](03-testing-strategy.md) | Testing | What test levels exist, what do they cover, how do I write new ones? |
| 04 | [Verification and release](04-verification-and-release.md) | Verification | Which gates must pass before/after a change, and how is it released or rolled back? |
| 05 | [Regression checklist](05-regression-checklist.md) | Verification | The feature-by-feature checks with commands, expected results and IDs. |
| 06 | [Change management](06-change-management.md) | All stages | How to classify a change, analyse impact, handle risk and roll back. |
| — | [Architecture](architecture.md) | Living reference | How are the services, tools, stores and external dependencies wired today? **(Update with every feature — §9)** |
| — | [Screenshots](../README.md#screenshots) | Living reference | What does the UI look like today? **(Refresh after every feature that changes what the UI shows)** |

## Gates at a glance

```
          ┌─────────────┐
idea ────▶│ G0 Baseline │  scripts/verify.py (+ --live) before touching code
          └──────┬──────┘
                 ▼
          ┌─────────────┐
 develop │ G1 Unit     │  all pytest suites pass (gateway, rag, agent, ui)
          └──────┬──────┘
                 ▼
          ┌─────────────┐
 verify  │ G2 Live     │  scripts/verify.py --live against running services
          └──────┬──────┘
                 ▼
          ┌─────────────┐
 verify  │ G3 Manual   │  walk the regression checklist rows touched by the change
          └──────┬──────┘
                 ▼
          ┌─────────────┐
 release │ G4 Hygiene  │  docs + architecture diagram + screenshots updated, no secrets staged, tag/push/release
          └─────────────┘
```

> **Architecture diagram rule:** every new feature / endpoint / tool / store / external dependency / flow change must update [`docs/architecture.md`](architecture.md) and `docs/architecture.svg` in the same commit. `scripts/verify.py` enforces this automatically via the `U-docs` check. See [architecture.md §9](architecture.md#9-keeping-the-architecture-diagram-current).
>
> **Screenshot rule:** every feature update that changes what the UI shows must refresh the README screenshots in `docs/screenshots/` (`.venv/bin/python scripts/capture_screenshots.py`) in the same commit. `scripts/verify.py` enforces freshness via the `U-shots` check (`docs/screenshots/ui.sha256` must match the current UI HTML).

## One-command verification

```bash
# from the repository root, using the project virtualenv
.venv/bin/python scripts/verify.py             # G1: unit suites only
.venv/bin/python scripts/verify.py --live      # G1 + G2 quick live smoke
.venv/bin/python scripts/verify.py --live --network   # adds weather/web checks (external network)
.venv/bin/python scripts/verify.py --json      # machine-readable summary
```

`scripts/verify.py --live` expects the four services to be running (`uv run python scripts/dev.py`). It only uses unique `verify-*` session ids and deletes the sessions it creates, so it does not pollute your conversation history.
