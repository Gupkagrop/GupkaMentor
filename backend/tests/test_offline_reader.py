"""Проверка безопасной раздачи автономного экрана."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.frontend_serving import mount_frontend_dist


def test_offline_reader_static_assets_are_explicit_and_unindexed(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("app shell", encoding="utf-8")
    for name in ("offline.html", "offline-reader.css", "offline-reader.js", "offline-vault.js"):
        (dist / name).write_text(f"content {name}", encoding="utf-8")
    app = FastAPI()
    assert mount_frontend_dist(app, Settings(jwt_secret="x" * 32, frontend_dist_dir=str(dist)))
    client = TestClient(app)
    for name in ("offline.html", "offline-reader.css", "offline-reader.js", "offline-vault.js"):
        response = client.get("/" + name)
        assert response.status_code == 200
        assert response.text == f"content {name}"
        assert response.headers["cache-control"] == "no-cache"
    assert client.get("/offline.html").headers["x-robots-tag"] == "noindex, nofollow"
    assert client.get("/api/v1/offline.html").status_code == 404
