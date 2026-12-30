#!/usr/bin/env python3
"""Generate docs/architecture.svg (FarisAgent architecture snapshot).

Run after changing docs/architecture.md or the service topology:
    .venv/bin/python scripts/architecture_diagram.py
"""
import math
from pathlib import Path
from html import escape

W, H = 1280, 920
FONT = "-apple-system, 'SF Pro Text', 'Helvetica Neue', Arial, sans-serif"
parts = []


def add(s):
    parts.append(s)


def box(x, y, w, h, fill, stroke, dash=False, rx=10):
    d = ' stroke-dasharray="5 4"' if dash else ""
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{d}/>')


def text(x, y, s, size=12, fill="#374151", weight="400", anchor="start"):
    add(f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(s)}</text>')


def panel(x, y, w, h, title, lines, fill, stroke, title_size=14.5, line_size=11.5):
    box(x, y, w, h, fill, stroke)
    text(x + 14, y + 24, title, title_size, "#111827", "700")
    for i, line in enumerate(lines):
        text(x + 14, y + 45 + i * 16, line, line_size, "#374151")


def arrow(points, color="#64748b", label=None, label_xy=None, dash=False):
    pts = list(points)
    ex, ey = pts[-1]
    px, py = pts[-2]
    dx, dy = ex - px, ey - py
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    # trim the line so the arrowhead tip sits on the target point
    trimmed = pts[:-1] + [(ex - ux * 8, ey - uy * 8)]
    d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in trimmed)
    da = ' stroke-dasharray="6 4"' if dash else ""
    add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"{da}/>')
    bx, by = ex - ux * 10, ey - uy * 10
    nx, ny = -uy, ux
    add(f'<polygon points="{ex:.1f},{ey:.1f} {bx + nx * 5:.1f},{by + ny * 5:.1f} {bx - nx * 5:.1f},{by - ny * 5:.1f}" fill="{color}"/>')
    if label and label_xy:
        w = len(label) * 5.9 + 10
        x, y = label_xy
        add(f'<rect x="{x - w / 2:.1f}" y="{y - 11}" width="{w:.1f}" height="15" rx="3" fill="#f7f8fa" fill-opacity="0.92"/>')
        text(x, y, label, 11, "#475569", "600", "middle")


add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">')
add('<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b"/></marker></defs>')
add(f'<rect width="{W}" height="{H}" fill="#f7f8fa"/>')
text(32, 38, "FarisAgent Architecture", 23, "#0f172a", "700")
text(32, 60, "Local-first AI agent platform · four standalone FastAPI services on localhost · keyless by default (mock / Ollama)", 12.5, "#475569")
add(f'<line x1="32" y1="72" x2="{W-32}" y2="72" stroke="#e2e8f0" stroke-width="1"/>')

# Clients
panel(30, 96, 230, 175, "UI service :8108", [
    "index.html (web chat + PWA)",
    "manifest + service worker + icons",
    "pywebview desktop window",
    "faris-ui-desktop launcher",
    "localStorage: session, model",
], "#e0f2fe", "#0284c7")
panel(30, 300, 230, 90, "API callers", [
    "curl · scripts/verify.py",
    "gateway evals (/v1/runs)",
], "#f1f5f9", "#64748b", 13.5)

# Agent
panel(330, 96, 430, 300, "agent :8103 — PydanticAI", [], "#eef4ff", "#3b82f6")
panel(350, 132, 185, 112, "Prompt builder", [
    "guardrail input",
    "RAG context + facts",
    "history + web results",
    "weather pre-fetch data",
], "#ffffff", "#93c5fd", 12.5, 11)
panel(555, 132, 185, 112, "PydanticAI loop", [
    "OpenAIChatModel → gateway",
    "UsageLimits(6 steps)",
    "tool loop · retries=2",
    "reasoning extraction",
], "#ffffff", "#93c5fd", 12.5, 11)
panel(350, 256, 185, 112, "In-process tools", [
    "calculator · get_current_time",
    "get_weather (wttr.in)",
    "read_file / write_file / list_files",
    "sandbox + confirmation gate",
], "#ffffff", "#93c5fd", 12.5, 11)
panel(555, 256, 185, 112, "Web search chain", [
    "Baidu → 360 → Toutiao → Bing",
    "5-min captcha cooldown",
    "10-min result cache",
    "injected into user prompt",
], "#ffffff", "#93c5fd", 12.5, 11)
text(344, 385, "GET /v1/models · /v1/tools · /health · Pause: /v1/agent/cancel (HTTP 499)", 10.5, "#475569")

# Gateway
panel(330, 456, 430, 222, "gateway :8101 — LiteLLM Router", [], "#ecfdf5", "#10b981")
panel(350, 492, 185, 112, "Router", [
    "POST /v1/chat/completions",
    "groups: faris-default,",
    "faris-fallback, faris-thinking",
    "reasoning passthrough",
], "#ffffff", "#6ee7b7", 12, 11)
panel(555, 492, 185, 112, "Guardrails", [
    "/v1/check/input",
    "/v1/check/output",
    "/v1/check/tool",
    "injection · PII · tool policy",
], "#ffffff", "#6ee7b7", 12.5, 11)
text(344, 628, "/v1/models · /v1/usage · /v1/traces · /v1/stats · /v1/runs · /health", 10.5, "#475569")
text(344, 646, "traces: gateway/data/evals.db · usage counters in-memory", 10.5, "#64748b")

# RAG
panel(840, 96, 390, 295, "rag :8102 — LlamaIndex + Chroma + SQLite", [], "#fff7ed", "#f59e0b")
panel(858, 132, 172, 112, "LlamaIndex index", [
    "VectorStoreIndex",
    "SentenceSplitter 256/40",
    "hashing | OpenAI embed",
], "#ffffff", "#fcd34d", 12.5, 11)
panel(1046, 132, 166, 112, "Chroma", [
    "persistent vectors",
    "rag/data/chroma",
    "doc_id / title metadata",
], "#ffffff", "#fcd34d", 12.5, 11)
panel(858, 256, 354, 116, "REST API + memory", [
    "/v1/ingest · /v1/ingest_dir · /v1/search",
    "/v1/context · /v1/docs · /v1/docs/{doc_id}",
    "/v1/sessions/{session_id}/messages · /v1/facts",
    "SQLite: rag/data/memory.db · /health",
], "#ffffff", "#fcd34d", 12.5, 11)

# External
panel(840, 456, 390, 140, "External HTTP (keyless, best-effort)", [
    "wttr.in  ?format=j1  — get_weather",
    "Search chain: Baidu mobile → 360 mobile",
    "→ Toutiao → Bing (last resort)",
    "captcha cooldown · result cache",
], "#f1f5f9", "#64748b", 13.5, 11.5)

# Providers
panel(330, 720, 900, 140, "LLM providers (OpenAI-compatible /v1)", [], "#f5f3ff", "#8b5cf6")
panel(350, 756, 255, 80, "MockLLM (offline)", [
    "mock/mock-1 · deterministic",
    "no key · default in code",
], "#ffffff", "#c4b5fd", 12.5, 11)
panel(625, 756, 270, 80, "Ollama (local, free)", [
    "qwen2.5:3b fast · qwen3:4b thinking",
    "127.0.0.1:11434/v1",
], "#ffffff", "#c4b5fd", 12.5, 11)
panel(915, 756, 295, 80, "OpenAI / any compatible /v1", [
    "OPENAI_BASE_URL · OPENAI_API_KEY",
    "FARIS_GATEWAY_PROVIDER=openai",
], "#ffffff", "#c4b5fd", 12.5, 11)

# Arrows
arrow([(260, 150), (330, 150)], label="HTTP", label_xy=(295, 140))
arrow([(260, 340), (330, 320)], label="HTTP", label_xy=(292, 358))
arrow([(545, 396), (545, 456)], label="chat · check · trace · models", label_xy=(650, 430))
arrow([(760, 188), (840, 188)], label="search · history · facts", label_xy=(800, 176))
arrow([(741, 305), (900, 456)], label="wttr.in · search HTML", label_xy=(806, 420), dash=True)
arrow([(545, 678), (545, 720)], label="faris-default / faris-thinking", label_xy=(690, 704))
arrow([(1030, 188), (1046, 188)], "#d97706")

text(32, 896, "Source of truth: docs/architecture.md · update this diagram in the same commit as any new endpoint, tool, service, store, external dependency or flow change · enforced by scripts/verify.py U-docs", 10.5, "#64748b")
add("</svg>")

OUT = Path(__file__).resolve().parent.parent / "docs" / "architecture.svg"
OUT.write_text("\n".join(parts), encoding="utf-8")
print(f"wrote {OUT}")
