"""Проверка среды релиза и сводки хранилища."""

import json
import secrets
from datetime import UTC, datetime, timedelta

import pytest

from app.config import Settings
from app.services.storage_health import storage_health
from scripts.preflight import validate


def production(tmp_path, **changes):
    values = dict(
        llm_env="prod",
        jwt_secret=secrets.token_hex(40),
        llm_provider="cloudru",
        cloudru_api_key=secrets.token_hex(32),
        app_build_sha="0123456789ab",
        cors_origins="https://mentor.example.org",
        database_url="sqlite+aiosqlite:///" + (tmp_path / "db.sqlite").as_posix(),
        frontend_dist_dir=str(tmp_path),
    )
    return Settings(_env_file=None, **(values | changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"llm_env": "dev"},
        {"llm_provider_chain": "cloudru,mock"},
        {"app_build_sha": "dev"},
        {"cors_origins": "https://gupkamentor.example"},
        {"rate_limit_enabled": False},
        {"cloudru_api_key": "<ключ>"},
    ],
)
def test_preflight(tmp_path, changes):
    (tmp_path / "index.html").write_text("ok")
    (tmp_path / "sitemap.xml").write_text("<loc>https://mentor.example.org/</loc>")
    validate(production(tmp_path))
    with pytest.raises(ValueError):
        validate(production(tmp_path, **changes))


def test_backup_age_and_disk(tmp_path):
    path = tmp_path / "status.json"
    settings = production(tmp_path, backup_status_file=str(path))
    assert storage_health(settings).state == "missing"
    path.write_text("invalid")
    assert storage_health(settings).state == "unknown"
    for hours, state in [(1, "ok"), (28, "stale")]:
        stamp = datetime.now(UTC) - timedelta(hours=hours)
        path.write_text(json.dumps({"verified_at": stamp.isoformat(), "bytes": 1024}))
        result = storage_health(settings)
        assert result.state == state
        assert result.free_bytes and result.free_bytes > 0
        assert result.backup_bytes == 1024
        assert str(tmp_path) not in result.model_dump_json()
