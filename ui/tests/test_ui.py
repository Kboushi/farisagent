from fastapi.testclient import TestClient

from faris_ui.__main__ import app


def test_index_has_pwa_hooks():
    html = TestClient(app).get("/").text
    for needle in (
        "manifest.webmanifest",
        "/sw.js",
        "apple-touch-icon",
        "serviceWorker",
        "theme-color",
        "viewport-fit=cover",
        "safe-area-inset-bottom",
        "id=\"model-select\"",
        "thinking: thinking",
        "id=\"pause\"",
        "request_id: requestId",
        "/v1/agent/cancel",
    ):
        assert needle in html, needle


def test_manifest():
    resp = TestClient(app).get("/manifest.webmanifest")
    assert resp.status_code == 200
    assert "manifest" in resp.headers["content-type"]
    data = resp.json()
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"
    purposes = {icon.get("purpose") for icon in data["icons"]}
    assert {"any", "maskable"} <= purposes
    sizes = {icon["sizes"] for icon in data["icons"]}
    assert {"192x192", "512x512"} <= sizes


def test_service_worker():
    resp = TestClient(app).get("/sw.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]
    assert "fetch" in resp.text and "caches" in resp.text


def test_icons_served():
    client = TestClient(app)
    for path in (
        "/icons/icon-192.png",
        "/icons/icon-512.png",
        "/icons/icon-maskable-512.png",
        "/icons/apple-touch-icon.png",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert resp.headers["content-type"] == "image/png"
        assert resp.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_desktop_entry_exists():
    from faris_ui import desktop

    assert callable(desktop.main)
    ports = [port for _module, port in desktop.BACKEND]
    assert ports == [8101, 8102, 8103]
