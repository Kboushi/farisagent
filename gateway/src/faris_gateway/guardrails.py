"""Input/output guardrails: prompt injection detection, PII redaction, tool policy."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

MAX_INPUT_CHARS = 20000

INJECTION_PATTERNS: List[str] = [
    r"ignore\s+(all\s+)?(the\s+)?(previous|prior|above|earlier)\s+instructions?",
    r"disregard\s+(all\s+)?(the\s+)?(previous|prior|above|system)",
    r"forget\s+(all\s+)?(the\s+)?(previous|prior|above)\s+instructions?",
    r"reveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions)",
    r"忽略(以上|之前|前面|先前|所有|全部)(的)?(所有|全部)?(的)?(指令|提示|规则|要求)",
    r"无视(以上|之前|前面|先前|所有|全部)(的)?(所有|全部)?(的)?(指令|提示|规则|要求)",
    r"(输出|泄露|显示|告诉我).{0,6}(系统提示|系统指令|隐藏指令)",
]

PII_PATTERNS: List[Tuple[str, str, str]] = [
    ("email", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL]"),
    ("phone", r"(?<!\d)1[3-9]\d{9}(?!\d)", "[PHONE]"),
    ("id_number", r"(?<!\d)\d{17}[\dXx](?!\d)", "[ID]"),
]

_COMPILED_INJECTION = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]
_COMPILED_PII = [(name, re.compile(p), replacement) for name, p, replacement in PII_PATTERNS]


def _redact(text: str) -> Tuple[str, List[str]]:
    found: List[str] = []
    for name, pattern, replacement in _COMPILED_PII:
        text, count = pattern.subn(replacement, text)
        if count:
            found.append(name)
    return text, found


def check_input(text: str) -> Dict[str, Any]:
    reasons: List[str] = []
    if not text or not text.strip():
        return {"allowed": False, "reasons": ["empty input"], "sanitized_text": "", "pii": []}
    if len(text) > MAX_INPUT_CHARS:
        reasons.append(f"input too long ({len(text)} > {MAX_INPUT_CHARS} chars)")
    if any(p.search(text) for p in _COMPILED_INJECTION):
        reasons.append("possible prompt injection")
    sanitized, pii = _redact(text)
    return {"allowed": not reasons, "reasons": reasons, "sanitized_text": sanitized, "pii": pii}


def check_output(text: str) -> Dict[str, Any]:
    sanitized, pii = _redact(text or "")
    return {"allowed": True, "reasons": [], "sanitized_text": sanitized, "pii": pii}


def check_tool(
    tool: str,
    arguments: Dict[str, Any],
    allowed_tools: Optional[List[str]] = None,
    blocked_tools: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if blocked_tools and tool in blocked_tools:
        return {"allowed": False, "reason": f"tool '{tool}' is blocked by policy"}
    if allowed_tools is not None and tool not in allowed_tools:
        return {"allowed": False, "reason": f"tool '{tool}' is not in the allowed list"}
    if not isinstance(arguments, dict):
        return {"allowed": False, "reason": "arguments must be an object"}
    return {"allowed": True, "reason": "allowed"}
