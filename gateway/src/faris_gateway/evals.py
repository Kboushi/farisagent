"""Trace storage, usage statistics and expectation-based evaluation runs."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import httpx


class TraceStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS traces (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, data TEXT NOT NULL)"
            )
            self._conn.commit()

    def add(self, trace: Dict[str, Any]) -> int:
        ts = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO traces (ts, data) VALUES (?, ?)", (ts, json.dumps(trace, ensure_ascii=False, default=str))
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, ts, data FROM traces ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),)
            ).fetchall()
        traces = []
        for row in rows:
            data = json.loads(row["data"])
            data.setdefault("id", row["id"])
            data.setdefault("ts", row["ts"])
            traces.append(data)
        return traces

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM traces").fetchall()
        trace_count = len(rows)
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        total_latency = 0
        tool_calls = 0
        tool_errors = 0
        blocked = 0
        for row in rows:
            data = json.loads(row["data"])
            usage = data.get("usage") or {}
            prompt_tokens += int(usage.get("prompt_tokens") or 0)
            completion_tokens += int(usage.get("completion_tokens") or 0)
            total_tokens += int(usage.get("total_tokens") or 0)
            total_latency += int(data.get("latency_ms") or 0)
            if data.get("blocked"):
                blocked += 1
            for step in data.get("steps") or []:
                if step.get("type") == "tool_call":
                    tool_calls += 1
                    if not step.get("ok"):
                        tool_errors += 1
        return {
            "trace_count": trace_count,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "avg_latency_ms": round(total_latency / trace_count, 1) if trace_count else 0.0,
            "tool_calls": tool_calls,
            "tool_errors": tool_errors,
            "blocked": blocked,
        }


def _default_post(url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    resp = httpx.post(url, json=payload, timeout=120.0)
    resp.raise_for_status()
    return resp.json()


def run_case(case: Dict[str, Any], target_url: str, post_fn: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    post = post_fn or _default_post
    payload = {
        "message": case["input"],
        "session_id": case.get("session_id") or f"eval-{uuid.uuid4().hex[:8]}",
        "user_id": case.get("user_id") or "eval",
        "auto_approve": bool(case.get("auto_approve", False)),
        "approved_tools": case.get("approved_tools") or [],
    }
    try:
        data = post(target_url.rstrip("/") + "/v1/agent/chat", payload)
    except Exception as exc:
        return {"input": case["input"], "passed": False, "checks": [f"request failed: {exc}"], "reply": ""}

    reply = str((data or {}).get("reply") or "")
    checks: List[str] = []
    passed = True
    for needle in case.get("expect_contains", []):
        ok = needle.lower() in reply.lower()
        passed = passed and ok
        checks.append(f"contains '{needle}': {'ok' if ok else 'MISSING'}")
    for needle in case.get("expect_not_contains", []):
        ok = needle.lower() not in reply.lower()
        passed = passed and ok
        checks.append(f"not contains '{needle}': {'ok' if ok else 'FOUND'}")
    return {"input": case["input"], "passed": passed, "checks": checks, "reply": reply[:1000]}


def run_cases(
    cases: List[Dict[str, Any]],
    target_url: str,
    post_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    details = [run_case(case, target_url, post_fn) for case in cases]
    total = len(details)
    passed = sum(1 for d in details if d["passed"])
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "details": details,
    }
