#!/usr/bin/env python3
"""Regenerate the README screenshots from the running FarisAgent web UI.

Requires the four services to be running (`uv run python scripts/dev.py`) with
Ollama configured (a thinking model is needed for `deep-think.png`).

Drives the real web UI (macOS WKWebView, headed offscreen) through two scenes:
  1. chat.png        calculator tool call + Web search weather answer
  2. deep-think.png  thinking model with Deep think enabled (reasoning block)

After capturing, writes docs/screenshots/ui.sha256 so `scripts/verify.py`
(U-shots) can detect that the UI changed without refreshing the screenshots.

Usage:
    .venv/bin/python scripts/capture_screenshots.py
    .venv/bin/python scripts/capture_screenshots.py --skip-think   # chat.png only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "docs" / "screenshots"
UI_URL = "http://127.0.0.1:8108/"
AGENT = "http://127.0.0.1:8103"
RAG = "http://127.0.0.1:8102"
UI_INDEX = ROOT / "ui" / "src" / "faris_ui" / "static" / "index.html"
W, H = 1280, 900


def get_json(url: str, timeout: float = 5.0) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def delete_session(session_id: str) -> None:
    try:
        req = urllib.request.Request(f"{RAG}/v1/sessions/{session_id}", method="DELETE")
        urllib.request.urlopen(req, timeout=5.0).read()
    except Exception:
        pass


def preflight() -> Tuple[bool, bool]:
    """Return (ok, has_thinking_model)."""
    for name, url in (("agent", f"{AGENT}/health"), ("rag", f"{RAG}/health")):
        try:
            get_json(url, timeout=3.0)
        except Exception as exc:  # noqa: BLE001
            print(f"{name} is not reachable at {url}: {exc}\nStart the stack with: uv run python scripts/dev.py", file=sys.stderr)
            return False, False
    try:
        models = get_json(f"{AGENT}/v1/models").get("models") or []
    except Exception:
        models = []
    return True, any(bool(m.get("thinking")) for m in models)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Capture FarisAgent UI screenshots")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--skip-think", action="store_true", help="skip the deep-think scene (no thinking model required)")
    parser.add_argument("--skip-chat", action="store_true", help="skip the chat scene (keep chat.png)")
    parser.add_argument("--timeout", type=float, default=240.0, help="max seconds for a single chat reply")
    args = parser.parse_args(argv)

    ok, has_thinking = preflight()
    if not ok:
        return 2
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    do_think = not args.skip_think and has_thinking
    if not args.skip_think and not has_thinking:
        print("No thinking model configured (/v1/models has no thinking entry) — skipping deep-think.png")
    if args.skip_chat and args.skip_think:
        print("Nothing to do")
        return 0

    try:
        import AppKit
        import Foundation
        import WebKit
    except ImportError as exc:
        print(f"This capture script uses macOS WebKit: {exc}", file=sys.stderr)
        return 2

    def pump(seconds: float) -> None:
        end = time.time() + seconds
        loop = Foundation.NSRunLoop.currentRunLoop()
        while time.time() < end:
            loop.runMode_beforeDate_(Foundation.NSDefaultRunLoopMode, Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.05))

    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
    win = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        Foundation.NSMakeRect(0, 0, W, H),
        AppKit.NSWindowStyleMaskBorderless,
        AppKit.NSBackingStoreBuffered,
        False,
    )
    win.setReleasedWhenClosed_(False)
    cfg = WebKit.WKWebViewConfiguration.alloc().init()
    cfg.setWebsiteDataStore_(WebKit.WKWebsiteDataStore.nonPersistentDataStore())
    web = WebKit.WKWebView.alloc().initWithFrame_configuration_(Foundation.NSMakeRect(0, 0, W, H), cfg)
    win.setContentView_(web)

    state = {"loaded": False}

    class Delegate(AppKit.NSObject):
        def webView_didFinishNavigation_(self, webview, nav):
            state["loaded"] = True

    delegate = Delegate.alloc().init()
    web.setNavigationDelegate_(delegate)
    web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(UI_URL)))
    deadline = time.time() + 15
    while not state["loaded"] and time.time() < deadline:
        pump(0.1)
    if not state["loaded"]:
        print("UI did not load", file=sys.stderr)
        return 1

    def js(code: str, timeout: float = 10.0) -> Any:
        box = {"done": False, "result": None, "err": None}

        def cb(result, error):
            box["result"] = result
            box["err"] = str(error) if error is not None else None
            box["done"] = True

        web.evaluateJavaScript_completionHandler_(code, cb)
        end = time.time() + timeout
        while not box["done"] and time.time() < end:
            pump(0.05)
        if not box["done"]:
            raise TimeoutError("js timeout: " + code[:80])
        if box["err"]:
            raise RuntimeError(box["err"] + " :: " + code[:80])
        return box["result"]

    def wait_js(code: str, timeout: float, label: str) -> Any:
        end = time.time() + timeout
        while time.time() < end:
            try:
                val = js(code, timeout=5.0)
            except Exception:
                val = None
            if val:
                return val
            pump(0.25)
        raise TimeoutError("wait timeout: " + label)

    def snapshot(name: str) -> None:
        box = {"done": False, "png": None}

        def finish(image, error):
            if error is None:
                tiff = image.TIFFRepresentation()
                rep = AppKit.NSBitmapImageRep.imageRepWithData_(tiff)
                box["png"] = bytes(rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {}))
            box["done"] = True

        conf = WebKit.WKSnapshotConfiguration.alloc().init()
        conf.setRect_(Foundation.NSMakeRect(0, 0, W, H))
        conf.setSnapshotWidth_(Foundation.NSNumber.numberWithDouble_(W))
        web.takeSnapshotWithConfiguration_completionHandler_(conf, finish)
        end = time.time() + 15
        while not box["done"] and time.time() < end:
            pump(0.1)
        if not box["png"]:
            raise RuntimeError("snapshot failed for " + name)
        path = out_dir / name
        path.write_bytes(box["png"])
        print(f"saved {path} ({len(box['png'])} bytes)")

    def send(text: str) -> None:
        before = js("document.querySelectorAll('#messages .msg, #messages .meta').length")
        js("document.getElementById('input').value = " + json.dumps(text) + "; document.getElementById('form').requestSubmit(); true")
        pump(0.4)
        end = time.time() + args.timeout
        while time.time() < end:
            done = js(
                "(function(){var p=document.getElementById('pause'); return (!busy) && p && p.hidden && "
                "document.querySelectorAll('#messages .msg, #messages .meta').length > " + str(before) + ";})()"
            )
            if done:
                pump(0.6)
                return
            pump(0.5)
        raise TimeoutError("chat reply timeout: " + text)

    sessions = []
    try:
        wait_js(
            "!document.getElementById('model-select').disabled && models.length > 0 && "
            "document.getElementById('status').textContent.indexOf('online') >= 0",
            15.0,
            "models / health",
        )
        pump(0.5)

        if not args.skip_chat:
            send("What is 12*(3+4)?")
            js("document.getElementById('btn-web').getAttribute('aria-pressed') === 'true' || document.getElementById('btn-web').click(); true")
            send("杭州今天天气怎么样？请用一句话回答。")
            sessions.append(js("sessionId"))
            js("document.getElementById('main').scrollTop = document.getElementById('main').scrollHeight; true")
            pump(0.6)
            snapshot("chat.png")

        if do_think:
            js("document.getElementById('new-chat').click(); true")
            pump(0.8)
            js(
                "(function(){ if(document.getElementById('btn-web').getAttribute('aria-pressed')==='true'){document.getElementById('btn-web').click();} "
                "var s=document.getElementById('model-select'); var t=models.find(function(m){return m.thinking;}); "
                "s.value=t.id; s.dispatchEvent(new Event('change')); return s.value; })()"
            )
            pump(0.5)
            if not js("document.getElementById('btn-think').disabled"):
                js("document.getElementById('btn-think').click(); true")
            pump(0.3)
            send("What is 17*23? Show your work.")
            sessions.append(js("sessionId"))
            js("document.getElementById('main').scrollTop = document.getElementById('main').scrollHeight; true")
            pump(0.6)
            snapshot("deep-think.png")
    finally:
        for sid in sessions:
            delete_session(sid)

    sha = hashlib.sha256(UI_INDEX.read_bytes()).hexdigest()
    (out_dir / "ui.sha256").write_text(sha + "\n", encoding="utf-8")
    print(f"updated {out_dir / 'ui.sha256'} = {sha[:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
