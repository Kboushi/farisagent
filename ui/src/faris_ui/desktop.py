"""Native desktop window for FarisAgent UI, backed by pywebview."""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from typing import List

from .config import Settings

UI_PORT = Settings.from_env().port
BACKEND = [
    ("faris_gateway", 8101),
    ("faris_rag", 8102),
    ("faris_agent", 8103),
]


def _healthy(url: str, timeout: float = 0.6) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _wait_healthy(url: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _healthy(url):
            return True
        time.sleep(0.25)
    return False


def _start_ui_server() -> None:
    import uvicorn

    from .__main__ import app

    config = uvicorn.Config(app, host="127.0.0.1", port=UI_PORT, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True, name="faris-ui-server").start()


def _unblock_signals_in_child() -> None:
    try:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT, signal.SIGTERM})
    except (OSError, ValueError):
        pass


def _block_signals() -> bool:
    """Block SIGINT/SIGTERM in the process so a waiting thread can handle them.

    pywebview's Cocoa run loop blocks the main thread, so regular Python
    signal handlers would never run. sigwait() works regardless.
    """
    if not hasattr(signal, "pthread_sigmask") or not hasattr(signal, "sigwait"):
        return False
    try:
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
        return True
    except (OSError, ValueError):
        return False


def _watch_signals(window) -> None:
    def waiter() -> None:
        signal.sigwait({signal.SIGINT, signal.SIGTERM})
        try:
            window.destroy()
        except Exception:
            pass

    threading.Thread(target=waiter, daemon=True, name="faris-signal-watch").start()


def _start_backend() -> List[subprocess.Popen]:
    procs: List[subprocess.Popen] = []
    for module, port in BACKEND:
        if _healthy(f"http://127.0.0.1:{port}/health", timeout=0.3):
            continue
        try:
            __import__(module)
        except ImportError:
            continue
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", module],
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
                preexec_fn=_unblock_signals_in_child if os.name == "posix" else None,
            )
        )
    return procs


def _stop(procs: List[subprocess.Popen]) -> None:
    for proc in procs:
        if proc.poll() is None:
            proc.terminate()
    for proc in procs:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="FarisAgent desktop app")
    parser.add_argument("--no-backend", action="store_true", help="do not auto-start local backend services")
    parser.add_argument("--url", default="", help="open a custom UI URL instead of the local one")
    args = parser.parse_args(argv)

    try:
        import webview
    except ImportError:
        print("pywebview is not installed. Install desktop extra: uv sync --all-extras", file=sys.stderr)
        return 1

    def _exit_handler(signum, frame):
        raise SystemExit(0)

    blocked = _block_signals()
    if not blocked:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _exit_handler)
            except (ValueError, OSError):
                pass

    base = args.url
    started: List[subprocess.Popen] = []
    try:
        if not base:
            base = f"http://127.0.0.1:{UI_PORT}"
            if not _healthy(base + "/health"):
                _start_ui_server()
                if not _wait_healthy(base + "/health", 8.0):
                    print("UI server failed to start", file=sys.stderr)
                    return 1
            if not args.no_backend and not _healthy("http://127.0.0.1:8103/health"):
                started = _start_backend()
                if started:
                    print("Starting local FarisAgent backend...")
                    if not _wait_healthy("http://127.0.0.1:8103/health", 20.0):
                        print("Backend did not become ready in time; opening UI anyway", file=sys.stderr)
        window = webview.create_window("FarisAgent", base, width=1040, height=780, min_size=(390, 560))
        if blocked:
            _watch_signals(window)
        print("FarisAgent desktop window opened", flush=True)
        webview.start()
    finally:
        _stop(started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
