# FarisUI

Chat interface for FarisAgent in three forms from one codebase: web page, installable PWA, and native desktop window.

- Static page, no build step, no framework.
- Sends messages to the agent at `http://<same-host>:8103/v1/agent/chat`.
- Keeps a `session_id` in `localStorage`; "New chat" resets it.
- A model selector (from `/v1/models`), a **Deep think** toggle enabled only for thinking-capable models, a **Web search** toggle, and a **Pause** button that cancels the running request (`/v1/agent/cancel`) and restores the text to the input.
- Shows tool steps (collapsible), retrieved RAG sources and token usage under each reply.
- Follows the system light/dark appearance; responsive layout with safe-area insets for phones.

## Web

```bash
uv run faris-ui            # http://127.0.0.1:8108
```

## PWA (installable app)

The page ships a web app manifest and a service worker:

| File | Purpose |
| --- | --- |
| `static/manifest.webmanifest` | name, icons, standalone display |
| `static/sw.js` | caches the app shell; API calls go straight to the network |
| `static/icons/*` | 192/512 icons, maskable icon, apple-touch-icon |
| `scripts/make_icons.py` | regenerates the icons (pure Python, no deps) |

- **Desktop browsers**: open the site and use the address-bar install icon (Chrome/Edge) to install as a standalone window.
- **iOS/Android**: browser menu → "Add to Home Screen". Opens fullscreen without browser chrome.
- **Offline**: the shell opens without network; chatting still requires the agent and gateway.
- **Note**: service workers and install prompts need a secure context. `http://127.0.0.1` / `http://localhost` count as secure; a phone reaching `http://<LAN-IP>:8108` gets the page and can still "Add to Home Screen", but the service worker (offline shell) only activates over HTTPS.

## Desktop

A native window (macOS WKWebView via pywebview) that loads the same UI.

```bash
uv sync --all-extras         # from farisagent/ root, installs the desktop extra (pywebview)
uv run faris-ui-desktop      # opens the FarisAgent window
```

On launch the desktop app:

1. Starts an in-process static server on `127.0.0.1:8108` if nothing is listening there.
2. If the agent is not reachable, starts whichever local FarisAgent backend services are missing (gateway, rag, agent) as child processes and waits for them.
3. Opens the window; closing the window stops only the services it started.

Flags: `--no-backend` (do not auto-start the backend), `--url <URL>` (open a custom UI URL).

## Environment

Copy `ui/.env.example` to `ui/.env` to override defaults; the file is loaded automatically on startup (real shell env vars win).

| Variable | Default | Meaning |
| --- | --- | --- |
| `FARIS_UI_PORT` | `8108` | listen port |

## Test

```bash
uv run pytest ui/tests
```
