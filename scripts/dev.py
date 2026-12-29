#!/usr/bin/env python3
"""Start all FarisAgent services locally, one process per project."""
import argparse
import os
import subprocess
import sys
import time

SERVICES = [
    ("gateway", "faris_gateway", 8101),
    ("rag", "faris_rag", 8102),
    ("agent", "faris_agent", 8103),
    ("ui", "faris_ui", 8108),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Start FarisAgent services")
    parser.add_argument("--only", default="", help="comma-separated service names, e.g. gateway,rag")
    args = parser.parse_args()

    wanted = {s.strip() for s in args.only.split(",") if s.strip()}
    selected = [s for s in SERVICES if not wanted or s[0] in wanted]
    if not selected:
        print(f"No matching services. Choose from: {', '.join(s[0] for s in SERVICES)}")
        return 2

    procs = []
    for name, module, _port in selected:
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        procs.append((name, subprocess.Popen([sys.executable, "-m", module], env=env)))

    print("FarisAgent services started:")
    for name, _module, port in selected:
        print(f"  {name:13s} http://127.0.0.1:{port}")
    print("Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(0.5)
            dead = [name for name, p in procs if p.poll() is not None]
            if dead:
                print(f"Service exited unexpectedly: {', '.join(dead)}")
                return 1
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        for _name, p in procs:
            if p.poll() is None:
                p.terminate()
        for _name, p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
