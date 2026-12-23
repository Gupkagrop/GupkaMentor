"""TDD-тесты периметра безопасности: S2/S3, S4/Storage DoS, prod и защита логов."""

import io
import logging
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from alembic import command
from app.config import Settings
from app.core import security
from app.core.errors import AppError, ErrorResponse
from app.core.logging import SecretRedactingFilter, _JsonRedactingFormatter, configure_logging
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.llm.parser import parse_and_validate_envelope
from app.main import create_app
from app.storage.database import begin_immediate
from app.storage.models import AgentRun, Dialog, Material, Project, ProjectMember, User
from tests.conftest import ClientOpener

_ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


async def test_prod_mode_hides_docs_skips_create_all_and_sets_synchronous_normal(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    tmp_path: Path,
) -> None:
    """При LLM_ENV=prod: без create_all(), без /docs и /openapi.json, synchronous=NORMAL."""
    # 1. Пустая не мигрированная БД в LLM_ENV=prod не создаёт таблицы через create_all().
    empty_prod = test_settings_factory(db_name="empty_prod.sqlite", llm_env="prod")
    empty_app = create_app(settings=empty_prod)
    with pytest.raises(OperationalError, match="no such table"):
        async with empty_app.router.lifespan_context(empty_app):
            pass

    # 2. После alembic upgrade head prod стартует, скрывает /docs и включает synchronous=NORMAL.
    prod_db = tmp_path / "migrated_prod.sqlite"
    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{prod_db.as_posix()}")
    command.upgrade(cfg, "head")

    prod_settings = test_settings_factory(db_name="migrated_prod.sqlite", llm_env="prod")
    async with app_client_factory(settings=prod_settings) as (prod_app, client):
        for hidden_path in ("/docs", "/redoc", "/openapi.json"):
            resp = await client.get(hidden_path)
            assert resp.status_code == 404

        async with prod_app.state.session_factory() as session:
            sync_mode = await session.scalar(text("PRAGMA synchronous;"))
            assert sync_mode == 1  # NORMAL == 1


async def test_startup_reaper_clears_fresh_running_and_auth_401_edges(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Startup reaper при 1 воркере сбрасывает любые running; удалённый юзер и не-Bearer -> 401."""
    settings = test_settings_factory(db_name="startup_reap.sqlite", rate_limit_enabled=False)
    async with app_client_factory(settings=settings) as (app1, client1):
        reg = await client1.post(
            "/api/v1/auth/register",
            json={"name": "Reap", "email": "reap@example.com", "password": "strong-password-123"},
        )
        assert reg.status_code == 201
        tok = reg.json()["access_token"]
        uid = reg.json()["user"]["id"]

        # Не-Bearer заголовок -> 401.
        non_bearer = await client1.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Basic {tok}"},
        )
        assert non_bearer.status_code == 401

        async with begin_immediate(app1.state.session_factory) as session:
            session.add(Project(id="p-reap", owner_id=uid, title="Reap"))
            await session.flush()
            session.add(ProjectMember(project_id="p-reap", user_id=uid, role="owner"))
            session.add(Dialog(id="d-reap", project_id="p-reap", module_type=None, title="Общий"))
            await session.flush()
            session.add(
                AgentRun(
                    turn_id="t-reap",
                    project_id="p-reap",
                    dialog_id="d-reap",
                    owner_id=uid,
                    client_message_id="cm-reap",
                    provider="mock",
                    model_id="mock-1",
                    prompt_version="v2",
                    status="running",
                )
            )

    # Перезапуск приложения сразу сбрасывает даже свежий running-ход (stale_seconds=0).
    async with app_client_factory(settings=settings) as (app2, client2):
        async with app2.state.session_factory() as session:
            run = await session.get(AgentRun, "t-reap")
            assert run is not None
            assert run.status == "failed"
            assert run.error_code == "LLM_TIMEOUT"

        # Удаление пользователя аннулирует существующий валидный JWT -> 401.
        async with begin_immediate(app2.state.session_factory) as session:
            user_row = await session.get(User, uid)
            assert user_row is not None
            await session.delete(user_row)

        deleted_me = await client2.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert deleted_me.status_code == 401
        assert ErrorResponse.model_validate(deleted_me.json()).error.code == (
            "AUTH_INVALID_CREDENTIALS"
        )


async def test_s2_s3_invite_domain_precheck_and_rate_limits_before_argon2(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S2/S3: invite/domain, дубль email, per-IP rate-limit и login backoff работают до Argon2."""
    settings = test_settings_factory(
        db_name="sec_auth.sqlite",
        registration_invite_code="SECRET-2026",
        registration_allowed_email_domains="urfu.ru",
        rate_limit_enabled=True,
        auth_register_rate_limit_per_min=20,
        auth_login_rate_limit_per_min=20,
        trainer_message_rate_limit_per_min=1,
        auth_login_backoff_threshold=2,
    )
    async with app_client_factory(settings=settings) as (_app, client):
        argon_calls = 0
        orig_hash = security._password_hash.hash
        orig_verify = security._password_hash.verify

        def _spy_hash(password: Any) -> str:
            nonlocal argon_calls
            argon_calls += 1
            return orig_hash(password)

        def _spy_verify(password: Any, hashed: Any) -> bool:
            nonlocal argon_calls
            argon_calls += 1
            return orig_verify(password, hashed)

        monkeypatch.setattr(security._password_hash, "hash", _spy_hash)
        monkeypatch.setattr(security._password_hash, "verify", _spy_verify)

        # 1. Неверный инвайт (включая кириллицу / non-ASCII) -> 403 без 500 и без Argon2.
        for bad_code in ("wrong", "кириллица-код"):
            bad_inv = await client.post(
                "/api/v1/auth/register",
                json={
                    "name": "A",
                    "email": "student@urfu.ru",
                    "password": "strong-password-123",
                    "invite_code": bad_code,
                },
            )
            assert bad_inv.status_code == 403
            assert (
                ErrorResponse.model_validate(bad_inv.json()).error.code
                == "REGISTRATION_INVITE_REQUIRED"
            )
        assert argon_calls == 0

        # 2. Неразрешённый домен -> 403 без вызова Argon2.
        bad_dom = await client.post(
            "/api/v1/auth/register",
            json={
                "name": "A",
                "email": "student@gmail.com",
                "password": "strong-password-123",
                "invite_code": "SECRET-2026",
            },
        )
        assert bad_dom.status_code == 403
        assert argon_calls == 0

        # 3. Успешная регистрация -> 1 вызов Argon2.
        ok_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "name": "Студент",
                "email": "student@urfu.ru",
                "password": "strong-password-123",
                "invite_code": "SECRET-2026",
            },
        )
        assert ok_reg.status_code == 201
        assert argon_calls == 1
        token = ok_reg.json()["access_token"]

        # 4. Дубль email -> 409 ДО Argon2 (счётчик не растёт!).
        dup_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "name": "Дубль",
                "email": "STUDENT@URFU.RU",
                "password": "strong-password-123",
                "invite_code": "SECRET-2026",
            },
        )
        assert dup_reg.status_code == 409
        assert argon_calls == 1

        # 5. Backoff на /login: 1 неудача, затем успех сбрасывает счётчик; 2 неудачи -> блок.
        fail_1 = await client.post(
            "/api/v1/auth/login",
            json={"email": "student@urfu.ru", "password": "wrong-password"},
        )
        assert fail_1.status_code == 401
        reset_ok = await client.post(
            "/api/v1/auth/login",
            json={"email": "student@urfu.ru", "password": "strong-password-123"},
        )
        assert reset_ok.status_code == 200

        for _ in range(2):
            bad_try = await client.post(
                "/api/v1/auth/login",
                json={"email": "student@urfu.ru", "password": "wrong-password"},
            )
            assert bad_try.status_code == 401

        calls_before_block = argon_calls
        blocked_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "student@urfu.ru", "password": "strong-password-123"},
        )
        assert blocked_login.status_code == 429
        assert ErrorResponse.model_validate(blocked_login.json()).error.code == (
            "AUTH_RATE_LIMITED"
        )
        assert int(blocked_login.headers["retry-after"]) >= 1
        assert argon_calls == calls_before_block

        # 6. Per-IP rate limit на сообщения тренера (limit=1).
        pid = (
            await client.post(
                "/api/v1/projects",
                headers={"Authorization": f"Bearer {token}"},
                json={"title": "RL"},
            )
        ).json()["id"]
        fm1 = await client.post(
            f"/api/v1/projects/{pid}/dialogs/first-message",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "dialog_id": str(uuid.uuid4()),
                "client_message_id": "cm-1",
                "content": "Первый",
                "mode": "general",
            },
        )
        assert fm1.status_code == 200
        fm2 = await client.post(
            f"/api/v1/projects/{pid}/dialogs/first-message",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "dialog_id": str(uuid.uuid4()),
                "client_message_id": "cm-2",
                "content": "Второй",
                "mode": "general",
            },
        )
        assert fm2.status_code == 429
        assert ErrorResponse.model_validate(fm2.json()).error.code == "RATE_LIMITED"
        assert int(fm2.headers["retry-after"]) >= 1


async def test_storage_dos_s4_envelope_and_sanitized_logs(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Проверяет P1 Storage DoS лимиты артефакта, S4 парсер и защиту логов (SQL + httpx/uvicorn)."""
    settings = test_settings_factory(db_name="storage_dos.sqlite", log_format="json")
    extra = APIRouter(prefix="/api/v1/test-sec", tags=["test"])

    @extra.get("/sql-boom")
    async def sql_boom() -> dict[str, str]:
        raise OperationalError(
            "INSERT INTO materials (content) VALUES (?)",
            params={"content": "SENSITIVE_MATERIAL_BODY_SHOULD_NOT_LOG"},
            orig=RuntimeError("db fail"),
        )

    uv_handler = logging.StreamHandler(io.StringIO())
    uv_logger = logging.getLogger("uvicorn.error")
    uv_logger.addHandler(uv_handler)
    log_buf = io.StringIO()
    try:
        async with app_client_factory(
            settings=settings,
            extra_routers=[extra],
            raise_app_exceptions=False,
        ) as (_test_app, client):
            gm_logger = logging.getLogger("gupkamentor")
            gm_handler = gm_logger.handlers[0]
            assert isinstance(gm_handler, logging.StreamHandler)
            old_stream = gm_handler.setStream(log_buf)
            try:
                boom = await client.get("/api/v1/test-sec/sql-boom")
                assert boom.status_code == 500
            finally:
                gm_handler.setStream(old_stream)

            # Фильтры подключены и на uvicorn.error / httpx / httpcore.
            assert any(isinstance(f, SecretRedactingFilter) for f in uv_logger.filters)
            assert isinstance(uv_handler.formatter, _JsonRedactingFormatter)
            assert any(
                isinstance(f, SecretRedactingFilter) for f in logging.getLogger("httpx").filters
            )
            assert any(
                isinstance(f, SecretRedactingFilter) for f in logging.getLogger("httpcore").filters
            )

            assert "SENSITIVE_MATERIAL_BODY_SHOULD_NOT_LOG" not in log_buf.getvalue()

            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "name": "DoS",
                    "email": "dos@example.com",
                    "password": "strong-password-123",
                },
            )
            tok = reg.json()["access_token"]
            pid = (
                await client.post(
                    "/api/v1/projects",
                    headers={"Authorization": f"Bearer {tok}"},
                    json={"title": "Bounds"},
                )
            ).json()["id"]

            # 1. Строка > max_length в ИКР -> 422.
            over_len = await client.put(
                f"/api/v1/projects/{pid}/artifacts/ikr",
                headers={"Authorization": f"Bearer {tok}"},
                json={"expected_version": 0, "data": {"level_1_self_service": "Б" * 4001}},
            )
            assert over_len.status_code == 422

            # 2. > 500 узлов в target_audience -> 422.
            huge_dict = {f"seg_{i}": [1, 2, 3, 4, 5, 6] for i in range(90)}
            over_nodes = await client.put(
                f"/api/v1/projects/{pid}/artifacts/research_plan",
                headers={"Authorization": f"Bearer {tok}"},
                json={"expected_version": 0, "data": {"target_audience": huge_dict}},
            )
            assert over_nodes.status_code == 422

            # 3. Раздутый > 64 КБ JSON план исследования -> 422.
            huge_goals = ["Г" * 490 for _ in range(45)]
            huge_questions = ["В" * 490 for _ in range(45)]
            over_64kb = await client.put(
                f"/api/v1/projects/{pid}/artifacts/research_plan",
                headers={"Authorization": f"Bearer {tok}"},
                json={
                    "expected_version": 0,
                    "data": {"goals": huge_goals, "research_questions": huge_questions},
                },
            )
            assert over_64kb.status_code == 422

        # S4: пустой reply, reply > 16 000 и scope='full' с пустым patch -> 502 LLM_INVALID_JSON.
        for bad_json in (
            '{"mode": "general", "reply": "   "}',
            '{"mode": "general", "reply": "' + ("x" * 16_001) + '"}',
            (
                '{"mode": "ikr", "reply": "ok", "draft": {"artifact_type": "ikr", '
                '"scope": "full", "summary": "пусто", "patch": {}}}'
            ),
        ):
            with pytest.raises(AppError) as exc_info:
                parse_and_validate_envelope(
                    raw_text=bad_json,
                    requested_mode="ikr" if '"ikr"' in bad_json else "general",
                    read_source_codes=set(),
                    current_artifact_data={},
                )
            assert exc_info.value.code == "LLM_INVALID_JSON"

        # Проверка ленивого хеша в helper.
        assert await hash_password("x" * 8)
    finally:
        uv_logger.removeHandler(uv_handler)
        configure_logging(log_format="text")


async def test_logging_text_access_formatter_httpcore_children_and_rate_limit_edges(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Проверяет uvicorn.access AccessFormatter, httpcore.http11, '@' домен и IP rate limit."""
    from uvicorn.logging import AccessFormatter

    # 1. Настройка '@' не должна давать frozenset({""}).
    at_only = Settings(  # type: ignore[call-arg]
        _env_file=None,
        jwt_secret=test_settings_factory().jwt_secret,
        registration_allowed_email_domains=" @ , ",
    )
    assert at_only.allowed_email_domain_set == frozenset()

    # 2. RateLimiter LRU eviction (max_keys=2).
    limiter = RateLimiter(max_keys=2)
    limiter.check_ip_limit("auth_login", "10.0.0.1", 5)
    limiter.check_ip_limit("auth_login", "10.0.0.2", 5)
    limiter.check_ip_limit("auth_login", "10.0.0.3", 5)
    assert len(limiter._ip_windows) == 2
    assert ("auth_login", "10.0.0.1") not in limiter._ip_windows

    # 3. AccessFormatter в text-режиме + httpcore.http11 на root handler.
    root_buf = io.StringIO()
    root_handler = logging.StreamHandler(root_buf)
    root_logger = logging.getLogger()
    root_logger.addHandler(root_handler)
    old_root_level = root_logger.level
    root_logger.setLevel(logging.DEBUG)
    settings = test_settings_factory(
        db_name="rl_auth.sqlite",
        auth_register_rate_limit_per_min=1,
        auth_login_rate_limit_per_min=1,
        log_format="text",
    )
    try:
        async with app_client_factory(settings=settings) as (_app, client):
            access_fmt = AccessFormatter()
            access_filter = SecretRedactingFilter()
            rec = logging.LogRecord(
                name="uvicorn.access",
                level=logging.INFO,
                pathname="",
                lineno=0,
                msg='%s - "%s %s HTTP/%s" %d',
                args=("127.0.0.1:1234", "GET", "/api/v1/health?token=secret123", "1.1", 200),
                exc_info=None,
            )
            assert access_filter.filter(rec) is True
            formatted_access = access_fmt.format(rec)
            assert "secret123" not in formatted_access
            assert "[REDACTED]" in formatted_access

            logging.getLogger("httpcore.http11").debug("send Authorization: Bearer leak-token-123")
            assert "leak-token-123" not in root_buf.getvalue()

            # active_field > 100 символов в mode="general" отклоняется (422).
            reg1 = await client.post(
                "/api/v1/auth/register",
                json={"name": "A", "email": "rl1@example.com", "password": "strong-password-123"},
            )
            assert reg1.status_code == 201
            tok1 = reg1.json()["access_token"]
            reg2 = await client.post(
                "/api/v1/auth/register",
                json={"name": "B", "email": "rl2@example.com", "password": "strong-password-123"},
            )
            assert reg2.status_code == 429
            assert ErrorResponse.model_validate(reg2.json()).error.code == "RATE_LIMITED"

            l1 = await client.post(
                "/api/v1/auth/login",
                json={"email": "rl1@example.com", "password": "strong-password-123"},
            )
            assert l1.status_code == 200
            l2 = await client.post(
                "/api/v1/auth/login",
                json={"email": "rl1@example.com", "password": "strong-password-123"},
            )
            assert l2.status_code == 429
            assert ErrorResponse.model_validate(l2.json()).error.code == "RATE_LIMITED"

            pid = (
                await client.post(
                    "/api/v1/projects",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"title": "P"},
                )
            ).json()["id"]
            did = (
                await client.get(
                    f"/api/v1/projects/{pid}/dialogs",
                    headers={"Authorization": f"Bearer {tok1}"},
                )
            ).json()[0]["id"]
            over_af = await client.post(
                f"/api/v1/projects/{pid}/dialogs/{did}/messages",
                headers={"Authorization": f"Bearer {tok1}"},
                json={
                    "client_message_id": "cm-over-af",
                    "content": "Привет",
                    "mode": "general",
                    "active_field": "f" * 101,
                },
            )
            assert over_af.status_code == 422
    finally:
        root_logger.removeHandler(root_handler)
        root_logger.setLevel(old_root_level)
        configure_logging(log_format="text")


async def test_parameterized_log_redaction_and_sqlalchemy_hide_parameters(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Параметризованные логи не падают TypeError, а SQL-параметры скрыты и в uvicorn parent."""
    import sys

    settings = test_settings_factory(db_name="hide_params.sqlite", log_format="json")
    uv_parent = logging.getLogger("uvicorn")
    uv_parent_buf = io.StringIO()
    uv_parent_handler = logging.StreamHandler(uv_parent_buf)
    uv_parent.addHandler(uv_parent_handler)
    gm_buf = io.StringIO()
    try:
        async with app_client_factory(settings=settings) as (test_app, client):
            gm_logger = logging.getLogger("gupkamentor")
            gm_handler = gm_logger.handlers[0]
            assert isinstance(gm_handler, logging.StreamHandler)
            old_stream = gm_handler.setStream(gm_buf)
            try:
                # 1. Обычный параметризованный лог с token=%s и invite_code=%s не бросает TypeError.
                gm_logger.info("token=%s invite_code=%s", "super-secret-value", "MY-INVITE")
            finally:
                gm_handler.setStream(old_stream)

            gm_out = gm_buf.getvalue()
            assert "super-secret-value" not in gm_out
            assert "MY-INVITE" not in gm_out
            assert "[REDACTED]" in gm_out

            # 2. Сбой Material: hide_parameters=True скрывает content из str(exc) и traceback.
            assert test_app.state.engine.engine.hide_parameters is True
            reg = await client.post(
                "/api/v1/auth/register",
                json={"name": "U", "email": "hp@example.com", "password": "strong-password-123"},
            )
            assert reg.status_code == 201
            tok = reg.json()["access_token"]
            pid = (
                await client.post(
                    "/api/v1/projects",
                    headers={"Authorization": f"Bearer {tok}"},
                    json={"title": "HideParams"},
                )
            ).json()["id"]

            async with begin_immediate(test_app.state.session_factory) as session:
                session.add(
                    Material(
                        project_id=pid,
                        code="M01",
                        title="Первый",
                        kind="note",
                        content="NORMAL_CONTENT",
                    )
                )

            with pytest.raises(IntegrityError) as exc_info:
                async with begin_immediate(test_app.state.session_factory) as session:
                    session.add(
                        Material(
                            project_id=pid,
                            code="M01",
                            title="Дубль",
                            kind="note",
                            content="SUPER_SECRET_MATERIAL_BODY_999",
                        )
                    )

            err_text = str(exc_info.value)
            assert "SUPER_SECRET_MATERIAL_BODY_999" not in err_text

            try:
                raise exc_info.value
            except IntegrityError:
                logging.getLogger("uvicorn.error").error(
                    "Exception in ASGI application",
                    exc_info=sys.exc_info(),
                )

            assert "SUPER_SECRET_MATERIAL_BODY_999" not in uv_parent_buf.getvalue()
    finally:
        uv_parent.removeHandler(uv_parent_handler)
        configure_logging(log_format="text")


async def test_project_invite_join_rate_limited(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """POST /project-invites/join ограничен 20 попытками в минуту на пользователя."""
    settings = test_settings_factory(rate_limit_enabled=True)
    async with app_client_factory(settings=settings) as (_, client):
        owner_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "invite-owner@example.com",
                "password": "StrongPassword1",
                "name": "Owner",
            },
        )
        assert owner_reg.status_code == 201
        owner_headers = {"Authorization": f"Bearer {owner_reg.json()['access_token']}"}
        proj = await client.post(
            "/api/v1/projects",
            headers=owner_headers,
            json={"title": "Invite RL Project"},
        )
        assert proj.status_code == 201
        pid = proj.json()["id"]
        assert (
            await client.post(f"/api/v1/projects/{pid}/invite", headers=owner_headers)
        ).status_code == 201

        caller_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "invite-caller@example.com",
                "password": "StrongPassword1",
                "name": "Caller",
            },
        )
        assert caller_reg.status_code == 201
        caller_headers = {"Authorization": f"Bearer {caller_reg.json()['access_token']}"}

        bad_token = "INVALID_TOKEN_" + "0" * 29
        for _ in range(20):
            resp = await client.post(
                "/api/v1/project-invites/join",
                headers=caller_headers,
                json={"token": bad_token},
            )
            assert resp.status_code == 404

        limited = await client.post(
            "/api/v1/project-invites/join",
            headers=caller_headers,
            json={"token": bad_token},
        )
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "RATE_LIMITED"
        assert "Retry-After" in limited.headers


def test_logging_redacts_bare_jwt_resend_key_and_uvicorn_error_text(
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Маскирование JWT, ключей re_*, reset_code, x-api-key, exc_text и uvicorn.error."""
    bare_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyLTEyMyJ9.sIgNaTuRe_123456"
    resend_key = "re_1234567890ABCDEFGHIJKLMN"
    raw = (
        f"jwt={bare_jwt} key={resend_key} reset_code=123456 "
        "verification_code=654321 email_code=112233 refresh_token=rf_secret x-api-key: sec_val"
    )
    redacted = SecretRedactingFilter.redact(raw)
    assert bare_jwt not in redacted
    assert "[REDACTED_JWT]" in redacted
    assert resend_key not in redacted
    assert "[REDACTED_API_KEY]" in redacted
    for secret_frag in ("123456", "654321", "112233", "rf_secret", "sec_val"):
        assert secret_frag not in redacted

    filt = SecretRedactingFilter()
    record = logging.LogRecord("gupkamentor", logging.ERROR, __file__, 1, "ошибка", (), None)
    record.exc_text = f"Traceback auth={bare_jwt} token=raw_tok_value"
    assert filt.filter(record) is True
    assert bare_jwt not in (record.exc_text or "")
    assert "raw_tok_value" not in (record.exc_text or "")

    uv_err = logging.getLogger("uvicorn.error")
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    uv_err.addHandler(handler)
    old_propagate = uv_err.propagate
    uv_err.propagate = False
    try:
        configure_logging(log_format="text")
        try:
            raise RuntimeError(f"leaked {bare_jwt} and {resend_key}")
        except RuntimeError:
            import sys

            uv_err.error("Unhandled ASGI error", exc_info=sys.exc_info())
        output = buf.getvalue()
        assert bare_jwt not in output
        assert resend_key not in output
        assert "[REDACTED_JWT]" in output
        assert "[REDACTED_API_KEY]" in output
    finally:
        uv_err.removeHandler(handler)
        uv_err.propagate = old_propagate
        configure_logging(log_format="text")


async def test_foreign_project_isolation_across_endpoints(
    app_client_factory: ClientOpener,
) -> None:
    """Чужой пользователь получает 404 NOT_FOUND по проектным ресурсам и [] в поиске."""
    async with app_client_factory() as (_, client):
        owner_reg = await client.post(
            "/api/v1/auth/register",
            json={"email": "iso-owner@example.com", "password": "StrongPassword1", "name": "Owner"},
        )
        outsider_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "iso-outsider@example.com",
                "password": "StrongPassword1",
                "name": "Outsider",
            },
        )
        assert owner_reg.status_code == 201 and outsider_reg.status_code == 201
        owner_h = {"Authorization": f"Bearer {owner_reg.json()['access_token']}"}
        outsider_h = {"Authorization": f"Bearer {outsider_reg.json()['access_token']}"}
        outsider_id = outsider_reg.json()["user"]["id"]

        proj = await client.post(
            "/api/v1/projects",
            headers=owner_h,
            json={"title": "SecretIsoKeyword Project"},
        )
        assert proj.status_code == 201
        pid = proj.json()["id"]

        mat = await client.post(
            f"/api/v1/projects/{pid}/materials",
            headers=owner_h,
            json={
                "title": "SecretIsoKeyword Note",
                "kind": "note",
                "content": "SecretIsoKeyword body",
            },
        )
        assert mat.status_code == 201
        mid = mat.json()["id"]

        put_art = await client.put(
            f"/api/v1/projects/{pid}/artifacts/ikr",
            headers=owner_h,
            json={"expected_version": 0, "data": {"level_1_self_service": "SecretIsoKeyword"}},
        )
        assert put_art.status_code == 200

        item = await client.post(
            f"/api/v1/projects/{pid}/backlog",
            headers=owner_h,
            json={"title": "SecretIsoKeyword Task"},
        )
        assert item.status_code == 201
        bid = item.json()["id"]

        sprint = await client.post(
            f"/api/v1/projects/{pid}/sprints",
            headers=owner_h,
            json={"title": "SecretIsoKeyword Sprint"},
        )
        assert sprint.status_code == 201
        sid = sprint.json()["id"]

        review = await client.post(
            f"/api/v1/projects/{pid}/team-reviews",
            headers=owner_h,
            json={"kind": "demo", "items": {"completed": ["SecretIsoKeyword"]}},
        )
        assert review.status_code == 201
        rid = review.json()["id"]

        dialog = await client.post(
            f"/api/v1/projects/{pid}/dialogs",
            headers=owner_h,
            json={"module_type": "ikr", "title": "SecretIsoKeyword Dialog"},
        )
        assert dialog.status_code == 201
        did = dialog.json()["id"]

        fake_draft_id = str(uuid.uuid4())
        checks: list[tuple[str, str, dict[str, Any] | None]] = [
            ("GET", f"/api/v1/projects/{pid}", None),
            ("PATCH", f"/api/v1/projects/{pid}", {"title": "Hijack"}),
            ("PUT", f"/api/v1/projects/{pid}/onboarding", {"experience_level": "beginner"}),
            ("GET", f"/api/v1/projects/{pid}/overview", None),
            ("GET", f"/api/v1/projects/{pid}/members", None),
            ("POST", f"/api/v1/projects/{pid}/members", {"email": "outsider@example.com"}),
            ("DELETE", f"/api/v1/projects/{pid}/members/{outsider_id}", None),
            ("GET", f"/api/v1/projects/{pid}/invite", None),
            ("POST", f"/api/v1/projects/{pid}/invite", None),
            ("DELETE", f"/api/v1/projects/{pid}/invite", None),
            ("GET", f"/api/v1/projects/{pid}/workspace", None),
            (
                "PUT",
                f"/api/v1/projects/{pid}/workspace",
                {"expected_revision": 1, "state": {"panels": []}},
            ),
            ("GET", f"/api/v1/projects/{pid}/materials", None),
            (
                "POST",
                f"/api/v1/projects/{pid}/materials",
                {"title": "x", "kind": "note", "content": "y"},
            ),
            ("PATCH", f"/api/v1/projects/{pid}/materials/{mid}", {"title": "x"}),
            ("GET", f"/api/v1/projects/{pid}/artifacts/ikr", None),
            ("PUT", f"/api/v1/projects/{pid}/artifacts/ikr", {"expected_version": 1, "data": {}}),
            ("GET", f"/api/v1/projects/{pid}/artifacts/ikr/versions", None),
            ("GET", f"/api/v1/projects/{pid}/artifacts/ikr/versions/1", None),
            (
                "POST",
                f"/api/v1/projects/{pid}/artifacts/ikr/versions/1/restore",
                {"expected_version": 1},
            ),
            ("GET", f"/api/v1/projects/{pid}/backlog", None),
            ("POST", f"/api/v1/projects/{pid}/backlog", {"title": "x"}),
            (
                "POST",
                f"/api/v1/projects/{pid}/backlog/reorder",
                {"item_id": bid, "backlog_version": 1},
            ),
            (
                "PATCH",
                f"/api/v1/projects/{pid}/backlog/{bid}",
                {"expected_version": 1, "title": "x"},
            ),
            ("DELETE", f"/api/v1/projects/{pid}/backlog/{bid}", None),
            ("POST", f"/api/v1/projects/{pid}/backlog/{bid}/agent-brief", None),
            ("GET", f"/api/v1/projects/{pid}/sprints", None),
            ("POST", f"/api/v1/projects/{pid}/sprints", {"title": "x"}),
            ("GET", f"/api/v1/projects/{pid}/sprints/{sid}", None),
            (
                "PATCH",
                f"/api/v1/projects/{pid}/sprints/{sid}",
                {"expected_version": 1, "title": "x"},
            ),
            (
                "PUT",
                f"/api/v1/projects/{pid}/sprints/{sid}/items",
                {"expected_version": 1, "backlog_item_ids": []},
            ),
            ("POST", f"/api/v1/projects/{pid}/sprints/{sid}/start", None),
            ("POST", f"/api/v1/projects/{pid}/sprints/{sid}/complete", None),
            ("GET", f"/api/v1/projects/{pid}/team-reviews", None),
            ("POST", f"/api/v1/projects/{pid}/team-reviews", {"kind": "demo", "items": {}}),
            (
                "PATCH",
                f"/api/v1/projects/{pid}/team-reviews/{rid}",
                {"expected_version": 1, "summary": "x"},
            ),
            ("GET", f"/api/v1/projects/{pid}/dialogs", None),
            ("POST", f"/api/v1/projects/{pid}/dialogs", {"module_type": "ikr"}),
            ("GET", f"/api/v1/projects/{pid}/dialogs/{did}", None),
            ("GET", f"/api/v1/projects/{pid}/modules/ikr/dialog", None),
            (
                "POST",
                f"/api/v1/projects/{pid}/dialogs/first-message",
                {
                    "dialog_id": did,
                    "client_message_id": str(uuid.uuid4()),
                    "content": "hi",
                    "mode": "ikr",
                },
            ),
            (
                "POST",
                f"/api/v1/projects/{pid}/dialogs/{did}/messages",
                {"client_message_id": str(uuid.uuid4()), "content": "hi", "mode": "ikr"},
            ),
            ("POST", f"/api/v1/projects/{pid}/drafts/{fake_draft_id}/apply", {"rationale": "x"}),
            ("POST", f"/api/v1/projects/{pid}/drafts/{fake_draft_id}/dismiss", None),
        ]
        for method, path, body in checks:
            resp = await client.request(method, path, headers=outsider_h, json=body)
            assert resp.status_code == 404, (
                f"{method} {path} returned {resp.status_code}: {resp.text}"
            )
            assert resp.json()["error"]["code"] == "NOT_FOUND"

        search_resp = await client.get("/api/v1/search?q=SecretIsoKeyword", headers=outsider_h)
        assert search_resp.status_code == 200
        assert search_resp.json() == []


def _read_caddyfile_text() -> str:
    return (Path(__file__).resolve().parents[2] / "deploy" / "Caddyfile").read_text(
        encoding="utf-8"
    )


async def test_security_headers_frontend_dist_and_caddyfile_native(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    tmp_path: Path,
) -> None:
    """ASGI-проверка security headers (вкл. 413/500/HTTPS), SPA/SEO dist и нативного Caddyfile."""
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><body>SPA</body></html>", "utf-8")
    (dist_dir / "404.html").write_text("<!doctype html><html><body>404</body></html>", "utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", "utf-8")
    (dist_dir / "og-cover.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (dist_dir / "robots.txt").write_text("User-agent: *\nAllow: /\n", "utf-8")
    (dist_dir / "manifest.webmanifest").write_text('{"name":"GupkaMentor"}', "utf-8")
    (dist_dir / "theme-init.js").write_text(
        "document.documentElement.setAttribute('data-theme','light');", "utf-8"
    )
    (dist_dir / "secret_in_dist.txt").write_text("DIST_CANARY", "utf-8")
    secret_outside = tmp_path / "secret_outside.txt"
    secret_outside.write_text("OUTSIDE_CANARY", "utf-8")

    extra = APIRouter(prefix="/api/v1/test-sec", tags=["test"])

    @extra.get("/runtime-boom")
    async def runtime_boom() -> dict[str, str]:
        raise RuntimeError("unexpected failure")

    settings = test_settings_factory(
        max_body_size_bytes=256,
        frontend_dist_dir=str(dist_dir),
    )
    async with app_client_factory(
        settings=settings,
        extra_routers=[extra],
        raise_app_exceptions=False,
    ) as (_, client):
        health = await client.get("/api/v1/health")
        assert health.status_code == 200
        assert "no-store" in health.headers.get("cache-control", "").lower()
        assert health.headers.get("x-robots-tag") == "noindex, nofollow"
        assert "object-src 'none'" in health.headers.get("content-security-policy", "")
        assert health.headers.get("x-frame-options") == "DENY"
        assert health.headers.get("x-content-type-options") == "nosniff"
        assert health.headers.get("cross-origin-opener-policy") == "same-origin"
        assert health.headers.get("cross-origin-resource-policy") == "same-origin"
        assert "server" not in health.headers
        assert "strict-transport-security" not in health.headers

        reg = await client.post(
            "/api/v1/auth/register",
            json={"email": "cache@example.com", "password": "StrongPassword1", "name": "CacheUser"},
        )
        assert reg.status_code == 201
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "cache@example.com", "password": "StrongPassword1"},
        )
        assert login.status_code == 200
        assert "no-store" in login.headers.get("cache-control", "").lower()

        token = login.json()["access_token"]
        me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert "no-store" in me.headers.get("cache-control", "").lower()

        too_big = await client.post(
            "/api/v1/auth/login",
            content=b'{"email":"x@example.com","password":"' + b"A" * 350 + b'"}',
            headers={
                "Content-Type": "application/json",
                "Origin": "http://localhost:5173",
            },
        )
        assert too_big.status_code == 413
        assert "no-store" in too_big.headers.get("cache-control", "").lower()
        assert too_big.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert "object-src 'none'" in too_big.headers.get("content-security-policy", "")

        boom = await client.get(
            "/api/v1/test-sec/runtime-boom",
            headers={"Origin": "http://localhost:5173"},
        )
        assert boom.status_code == 500
        assert "no-store" in boom.headers.get("cache-control", "").lower()
        assert boom.headers.get("x-robots-tag") == "noindex, nofollow"
        assert boom.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert boom.headers.get("x-frame-options") == "DENY"
        assert "object-src 'none'" in boom.headers.get("content-security-policy", "")

        # Проверка unknown /api/* не перехватывается SPA fallback (и сохраняет 404/405).
        api_missing = await client.get("/api/v1/does-not-exist")
        assert api_missing.status_code == 404
        assert api_missing.headers["content-type"].startswith("application/json")
        assert api_missing.json()["error"]["code"] == "NOT_FOUND"
        assert api_missing.headers.get("x-robots-tag") == "noindex, nofollow"

        api_missing_post = await client.post("/api/v1/does-not-exist", json={})
        assert api_missing_post.status_code == 404
        assert api_missing_post.headers["content-type"].startswith("application/json")
        assert api_missing_post.json()["error"]["code"] == "NOT_FOUND"
        assert api_missing_post.headers.get("x-robots-tag") == "noindex, nofollow"

        api_missing_delete = await client.delete("/api/nope")
        assert api_missing_delete.status_code == 404
        assert api_missing_delete.headers["content-type"].startswith("application/json")
        assert api_missing_delete.json()["error"]["code"] == "NOT_FOUND"

        api_wrong_method = await client.post("/api/v1/health", json={})
        assert api_wrong_method.status_code == 405
        assert api_wrong_method.headers["content-type"].startswith("application/json")
        assert api_wrong_method.json()["error"]["code"] == "METHOD_NOT_ALLOWED"

        # Проверка /index.html -> 301 /.
        redir = await client.get("/index.html", follow_redirects=False)
        assert redir.status_code == 301
        assert redir.headers["location"] == "/"

        # Проверка /assets/* (вкл. path traversal защиту).
        asset = await client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "max-age=31536000" in asset.headers.get("cache-control", "")
        assert "immutable" in asset.headers.get("cache-control", "")
        assert asset.headers["content-type"].startswith("text/javascript")
        traversal_dist = await client.get("/assets/%2e%2e/secret_in_dist.txt")
        assert traversal_dist.status_code == 404
        assert "DIST_CANARY" not in traversal_dist.text
        traversal_outside = await client.get("/assets/%2e%2e/%2e%2e/secret_outside.txt")
        assert traversal_outside.status_code == 404
        assert "OUTSIDE_CANARY" not in traversal_outside.text
        traversal_raw = await client.get("/assets/../secret_in_dist.txt")
        assert traversal_raw.status_code == 404
        assert "DIST_CANARY" not in traversal_raw.text

        # Проверка SEO и /og-cover.png CORP cross-origin + manifest media type.
        robots = await client.get("/robots.txt")
        assert robots.status_code == 200
        assert "max-age=3600" in robots.headers.get("cache-control", "")
        manifest = await client.get("/manifest.webmanifest")
        assert manifest.status_code == 200
        assert "application/manifest+json" in manifest.headers["content-type"]
        theme_init = await client.get("/theme-init.js")
        assert theme_init.status_code == 200
        assert theme_init.headers["content-type"].startswith("text/javascript")
        assert "script-src 'self'" in theme_init.headers.get("content-security-policy", "")
        og = await client.get("/og-cover.png")
        assert og.status_code == 200
        assert og.headers.get("cross-origin-resource-policy") == "cross-origin"
        assert "max-age=86400" in og.headers.get("cache-control", "")

        # Публичный и приватный SPA маршруты.
        pub = await client.get("/login")
        assert pub.status_code == 200
        assert pub.headers.get("cache-control") == "no-cache"
        assert "x-robots-tag" not in pub.headers
        priv = await client.get("/projects")
        assert priv.status_code == 200
        assert priv.headers.get("cache-control") == "no-cache"
        assert priv.headers.get("x-robots-tag") == "noindex, nofollow"

        # Неизвестный non-API путь -> 404.html.
        not_found = await client.get("/no-such-page")
        assert not_found.status_code == 404
        assert "404" in not_found.text
        assert "no-store" in not_found.headers.get("cache-control", "").lower()
        assert not_found.headers.get("x-robots-tag") == "noindex, nofollow"

    # Проверка HSTS при HTTPS scheme.
    from httpx import ASGITransport, AsyncClient

    https_settings = test_settings_factory(
        db_name="hsts_check.sqlite",
        frontend_dist_dir=str(dist_dir),
    )
    from app.main import create_app

    https_app = create_app(settings=https_settings)
    async with (
        https_app.router.lifespan_context(https_app),
        AsyncClient(
            transport=ASGITransport(app=https_app),
            base_url="https://gupkamentor.example",
        ) as https_client,
    ):
        https_resp = await https_client.get("/api/v1/health")
        assert https_resp.status_code == 200
        assert (
            https_resp.headers.get("strict-transport-security")
            == "max-age=31536000; includeSubDomains"
        )

    import asyncio

    caddyfile = await asyncio.to_thread(_read_caddyfile_text)
    assert "backend:8000" not in caddyfile


def test_resolve_contained_file_security_checks(tmp_path: Path) -> None:
    """Unit-проверка _resolve_contained_file: traversal, двоеточие, NUL, backslash, symlink."""
    from app.core.frontend_serving import _resolve_contained_file

    base_dir = tmp_path / "assets"
    sub_dir = base_dir / "sub"
    sub_dir.mkdir(parents=True)
    ok_file = sub_dir / "ok.js"
    ok_file.write_text("ok", "utf-8")
    outside_file = tmp_path / "outside.js"
    outside_file.write_text("CANARY", "utf-8")

    assert _resolve_contained_file(base_dir, "sub/ok.js") == ok_file.resolve()
    assert _resolve_contained_file(base_dir, "") is None
    assert _resolve_contained_file(base_dir, "../outside.js") is None
    assert _resolve_contained_file(base_dir, "sub/../../outside.js") is None
    assert _resolve_contained_file(base_dir, "sub\\ok.js") is None
    assert _resolve_contained_file(base_dir, "sub/ok.js\x00.png") is None
    assert _resolve_contained_file(base_dir, "C:/Windows/win.ini") is None
    assert _resolve_contained_file(base_dir, "sub/stream:name") is None
    assert _resolve_contained_file(base_dir, "/sub/ok.js") is None

    link_path = base_dir / "escape.js"
    try:
        link_path.symlink_to(outside_file)
    except OSError:
        pass
    else:
        assert _resolve_contained_file(base_dir, "escape.js") is None


async def test_csp_docs_exemption_only_when_docs_enabled(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """CSP пропускается на /docs только в dev (docs_enabled=True); в prod CSP принудителен."""
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    dev_settings = test_settings_factory(db_name="csp_dev.sqlite", llm_env="dev")
    async with app_client_factory(settings=dev_settings) as (_, dev_client):
        dev_docs = await dev_client.get("/docs")
        assert dev_docs.status_code == 200
        assert "content-security-policy" not in dev_docs.headers

    prod_settings = test_settings_factory(db_name="csp_prod.sqlite", llm_env="prod")
    prod_app = create_app(settings=prod_settings)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=prod_app),
            base_url="http://test",
        ) as prod_client:
            prod_docs = await prod_client.get("/docs")
            assert prod_docs.status_code == 404
            assert "object-src 'none'" in prod_docs.headers.get("content-security-policy", "")
    finally:
        await prod_app.state.llm_provider.aclose()
        await prod_app.state.engine.dispose()


async def test_public_spa_prerendered_shells_media_types_and_traversal(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    tmp_path: Path,
) -> None:
    """Публичные маршруты отдают <slug>/index.html или fallback, .jpg/.webp MIME и 404 traversal."""
    dist_dir = tmp_path / "dist_seo"
    assets_dir = dist_dir / "assets"
    faq_dir = dist_dir / "faq"
    assets_dir.mkdir(parents=True)
    faq_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><body>HOME</body></html>", "utf-8")
    (faq_dir / "index.html").write_text(
        "<!doctype html><html><body>FAQ_SHELL</body></html>", "utf-8"
    )
    (assets_dir / "hero.jpg").write_bytes(b"\xff\xd8\xff\xe0")
    (assets_dir / "scene.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
    (tmp_path / "secret").write_text("TOP_SECRET_CANARY", "utf-8")

    settings = test_settings_factory(
        db_name="spa_shells.sqlite",
        frontend_dist_dir=str(dist_dir),
    )
    async with app_client_factory(settings=settings) as (_, client):
        faq_resp = await client.get("/faq")
        assert faq_resp.status_code == 200
        assert faq_resp.headers["content-type"].startswith("text/html")
        assert faq_resp.headers.get("cache-control") == "no-cache"
        assert "x-robots-tag" not in faq_resp.headers
        assert "FAQ_SHELL" in faq_resp.text

        terms_resp = await client.get("/terms")
        assert terms_resp.status_code == 200
        assert terms_resp.headers["content-type"].startswith("text/html")
        assert terms_resp.headers.get("cache-control") == "no-cache"
        assert "x-robots-tag" not in terms_resp.headers
        assert "HOME" in terms_resp.text

        jpg_resp = await client.get("/assets/hero.jpg")
        assert jpg_resp.status_code == 200
        assert jpg_resp.headers["content-type"] == "image/jpeg"

        webp_resp = await client.get("/assets/scene.webp")
        assert webp_resp.status_code == 200
        assert webp_resp.headers["content-type"] == "image/webp"

        traversal_spa = await client.get("/../secret")
        assert traversal_spa.status_code == 404
        assert "TOP_SECRET_CANARY" not in traversal_spa.text

        traversal_encoded = await client.get("/%2e%2e/secret")
        assert traversal_encoded.status_code == 404
        assert "TOP_SECRET_CANARY" not in traversal_encoded.text
