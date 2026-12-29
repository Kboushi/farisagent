from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings

STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="FarisAgent UI")

ICONS = STATIC / "icons"
if ICONS.is_dir():
    app.mount("/icons", StaticFiles(directory=ICONS), name="icons")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/manifest.webmanifest")
def manifest() -> FileResponse:
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker() -> FileResponse:
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


@app.get("/health")
def health():
    return {"status": "ok", "service": "ui"}


def main() -> None:
    port = Settings.from_env().port
    uvicorn.run("faris_ui.__main__:app", host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
