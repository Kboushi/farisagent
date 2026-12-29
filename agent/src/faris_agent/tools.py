"""Built-in tools: plain functions plus sandbox helpers, exposed through PydanticAI."""
from __future__ import annotations

import ast
import operator
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from .config import PROJECT_ROOT, Settings

WEATHER_URL = "https://wttr.in/{city}"


class ToolError(Exception):
    pass


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def _eval_node(node: ast.AST) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ToolError("exponent too large")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    raise ToolError("unsupported expression")


def calculator(expression: str) -> Any:
    if not isinstance(expression, str):
        raise ToolError("expression must be a string")
    expr = expression.strip().replace("^", "**")
    if len(expr) > 200:
        raise ToolError("expression too long")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ToolError("invalid expression") from exc
    value = _eval_node(tree)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def get_current_time(timezone: str = "UTC") -> Dict[str, str]:
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolError(f"unknown timezone: {timezone}") from exc
    now = datetime.now(tz)
    return {"iso": now.isoformat(timespec="seconds"), "timezone": timezone, "weekday": now.strftime("%A")}


def _num(value: Any) -> Any:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return int(number) if number.is_integer() else number


def _weather_json(city: str) -> Dict[str, Any]:
    try:
        resp = httpx.get(
            WEATHER_URL.format(city=quote(city)),
            params={"format": "j1"},
            timeout=10.0,
            headers={"User-Agent": "curl/8.0"},
        )
    except httpx.HTTPError as exc:
        raise ToolError("weather service unavailable") from exc
    if resp.status_code != 200:
        raise ToolError(f"weather service returned HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise ToolError("invalid weather response") from exc
    if not isinstance(data, dict):
        raise ToolError("invalid weather response")
    return data


def get_weather(city: str) -> Dict[str, Any]:
    if not isinstance(city, str) or not city.strip():
        raise ToolError("city is required")
    name = city.strip()
    if len(name) > 80:
        raise ToolError("city name too long")
    data = _weather_json(name)
    current = (data.get("current_condition") or [{}])[0] or {}
    if not current:
        raise ToolError(f"no weather data for: {name}")
    today = (data.get("weather") or [{}])[0] or {}
    descs = current.get("weatherDesc") or [{}]
    desc = descs[0].get("value") if descs and isinstance(descs[0], dict) else descs
    area = (data.get("nearest_area") or [{}])[0] or {}

    def area_field(key: str) -> str:
        values = area.get(key) or []
        return values[0].get("value", "") if values and isinstance(values[0], dict) else ""

    place = ", ".join(p for p in (area_field("areaName"), area_field("region"), area_field("country")) if p)
    astronomy = (today.get("astronomy") or [{}])[0] or {}
    return {
        "city": place or name,
        "current": {
            "temp_c": _num(current.get("temp_C")),
            "feels_like_c": _num(current.get("FeelsLikeC")),
            "weather": desc or "",
            "humidity_pct": _num(current.get("humidity")),
            "wind_kmph": _num(current.get("windspeedKmph")),
            "wind_dir": current.get("winddir16Point") or "",
            "visibility_km": _num(current.get("visibility")),
            "uv_index": _num(current.get("uvIndex")),
        },
        "today": {
            "date": today.get("date") or "",
            "min_temp_c": _num(today.get("mintempC")),
            "max_temp_c": _num(today.get("maxtempC")),
            "sunrise": astronomy.get("sunrise") or "",
            "sunset": astronomy.get("sunset") or "",
        },
    }


def _resolve(workspace: Path, rel: str) -> Path:
    if not rel or not isinstance(rel, str):
        raise ToolError("path is required")
    root = Path(workspace).resolve()
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise ToolError("path escapes workspace")
    return target


def read_file(workspace: Path, path: str) -> str:
    target = _resolve(workspace, path)
    if not target.is_file():
        raise ToolError("file not found")
    return target.read_text(encoding="utf-8", errors="replace")[:20000]


def write_file(workspace: Path, path: str, content: str) -> Dict[str, Any]:
    if not isinstance(content, str):
        raise ToolError("content must be a string")
    if len(content) > 100_000:
        raise ToolError("content too large")
    target = _resolve(workspace, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"path": path, "bytes": len(content.encode("utf-8"))}


def list_files(workspace: Path) -> List[str]:
    root = Path(workspace).resolve()
    return [str(f.relative_to(root)) for f in sorted(root.rglob("*")) if f.is_file()][:200]


TOOL_SPECS: List[Dict[str, Any]] = [
    {
        "name": "calculator",
        "description": "Evaluate an arithmetic expression, e.g. 12*(3+4).",
        "parameters": {
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "arithmetic expression"}},
            "required": ["expression"],
        },
        "requires_confirmation": False,
    },
    {
        "name": "get_current_time",
        "description": "Get the current date and time for an IANA timezone (default UTC).",
        "parameters": {
            "type": "object",
            "properties": {"timezone": {"type": "string", "description": "IANA timezone, e.g. Asia/Shanghai"}},
        },
        "requires_confirmation": False,
    },
    {
        "name": "get_weather",
        "description": "Get the current weather and today's forecast (temperatures, wind, humidity, sunrise/sunset) for a city, e.g. Hangzhou or 杭州.",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "city name, in English or Chinese"}},
            "required": ["city"],
        },
        "requires_confirmation": False,
    },
    {
        "name": "read_file",
        "description": "Read a text file from the workspace folder.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "path relative to workspace"}},
            "required": ["path"],
        },
        "requires_confirmation": False,
    },
    {
        "name": "list_files",
        "description": "List files in the workspace folder.",
        "parameters": {"type": "object", "properties": {}},
        "requires_confirmation": False,
    },
    {
        "name": "write_file",
        "description": "Write a text file in the workspace folder. Requires user confirmation.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "path relative to workspace"},
                "content": {"type": "string", "description": "file content"},
            },
            "required": ["path", "content"],
        },
        "requires_confirmation": True,
    },
]

CONFIRMATION_TOOLS = {spec["name"] for spec in TOOL_SPECS if spec["requires_confirmation"]}


def describe_tools() -> List[Dict[str, Any]]:
    return [dict(spec) for spec in TOOL_SPECS]


def default_workspace() -> Path:
    settings = Settings.from_env()
    workspace = Path(settings.tools_workspace) if settings.tools_workspace else PROJECT_ROOT / "data" / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace
