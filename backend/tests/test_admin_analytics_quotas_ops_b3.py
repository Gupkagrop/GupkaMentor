"""Комплексные тесты фазы B3: аналитика, квоты UTC+5, аудит, экспорт, баннеры и ops."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.config import Settings
from app.llm.mock import MockLLMProvider
from app.services.admin import csv_safe_cell
from app.services.quotas import UTC5_TZ, touch_user_activity, utc5_day_bounds
from app.storage.database import begin_immediate
from app.storage.models import (
    AgentRun,
    ChatLlmRun,
    ChatThread,
    Dialog,
    ModerationEvent,
    User,
    UserDailyActivity,
    utc_now,
)
from tests.conftest import ClientOpener


class _BillableMockProvider(MockLLMProvider):
    """Тестовый транспорт под именем openrouter для проверки квот и телеметрии (без mock)."""

    provider_name = "openrouter"


async def _register(
    client: object, *, email: str, name: str, password: str = "StrongPass123!"
) -> tuple[dict[str, str], str]:
    from httpx import AsyncClient

    assert isinstance(client, AsyncClient)
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": name, "password": password},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, str(data["user"]["id"])


async def test_platform_policy(test_settings_factory, app_client_factory):
    settings = test_settings_factory(db_name="policy.sqlite")
    async with app_client_factory(settings=settings) as (app, client):
        h, uid = await _register(client, email="policy@example.com", name="Admin")
        path = "/api/v1/admin/policy"
        assert (await client.get(path, headers=h)).status_code == 403
        app.state.settings.admin_user_ids = uid
        initial = (await client.get(path, headers=h)).json()
        config = initial["config"]
        config.update(chat=False, budget=10)
        assert (await client.put(path, headers=h, json=config)).status_code == 422
        config.update(input_rate=20, output_rate=40)
        config["groups"] = [{"name": "Тест", "users": ["absent"], "limit": 7}]
        assert (await client.put(path, headers=h, json=config)).status_code == 422
        config["groups"][0]["users"] = [uid]
        result = await client.put(path, headers=h, json=config)
        assert result.status_code == 200
        assert (await client.get(path, headers=h)).json()["config"] == config
        assert result.json()["spent"] == 0
        blocked = await client.post(
            "/api/v1/chat/threads/first-message",
            headers=h,
            json={"client_message_id": "blocked-1", "content": "Проверка отключения"},
        )
        assert blocked.status_code == 403, blocked.text
        assert blocked.json()["error"]["code"] == "FEATURE_DISABLED"
        stream = await client.post(
            "/api/v1/chat/threads/first-message/stream",
            headers=h,
            json={"client_message_id": "blocked-2", "content": "Проверка отключения"},
        )
        assert "FEATURE_DISABLED" in stream.text
        assert (await client.put(path, headers=h, json={**config, "budget": -1})).status_code == 422


def test_csv_formula_injection_escaping() -> None:
    """Формульные префиксы (=, +, -, @, TAB, CR) экранируются апострофом."""
    assert csv_safe_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert csv_safe_cell("+1+1") == "'+1+1"
    assert csv_safe_cell("-2+3") == "'-2+3"
    assert csv_safe_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert csv_safe_cell("  =1+1") == "'  =1+1"
    assert csv_safe_cell("\tcmd") == "'\tcmd"
    assert csv_safe_cell("\rcmd") == "'\rcmd"
    assert csv_safe_cell("обычный текст") == "обычный текст"


async def test_unified_quota_utc5_trainer_chat_mock_byok_and_overrides(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Единая квота (тренер + /chat) в UTC+5, исключения mock/BYOK, override и runtime-лимит."""
    settings = test_settings_factory(
        db_name="b3_quotas.sqlite",
        daily_turn_limit_per_user=2,
        daily_turn_limit_global=100,
    )
    async with app_client_factory(settings=settings, llm_provider=_BillableMockProvider()) as (
        test_app,
        client,
    ):
        admin_h, admin_id = await _register(client, email="admin-b3@example.com", name="Admin")
        user_h, user_id = await _register(client, email="user-b3@example.com", name="User")
        test_app.state.settings.admin_user_ids = admin_id

        proj = (
            await client.post("/api/v1/projects", headers=user_h, json={"title": "QuotaP"})
        ).json()
        proj_id = proj["id"]
        dlg_id = (
            await client.post(f"/api/v1/projects/{proj_id}/dialogs", headers=user_h, json={})
        ).json()["id"]
        thread_id = (
            await client.post("/api/v1/chat/threads", headers=user_h, json={"title": "QuotaChat"})
        ).json()["id"]

        # 1. Ход #1 в тренере.
        r1 = await client.post(
            f"/api/v1/projects/{proj_id}/dialogs/{dlg_id}/messages",
            headers=user_h,
            json={"client_message_id": "t-1", "content": "Вопрос 1", "mode": "general"},
        )
        assert r1.status_code == 200, r1.text

        # 2. Ход #2 в /chat — делит ту же квоту 2/сутки!
        r2 = await client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            headers=user_h,
            json={"client_message_id": "c-1", "content": "Вопрос в чате"},
        )
        assert r2.status_code == 200, r2.text

        # 3. Ход #3 (в /chat и в тренере) блокируется с 429 AI_DAILY_QUOTA_EXCEEDED.
        r3_chat = await client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            headers=user_h,
            json={"client_message_id": "c-2", "content": "Лишний чат"},
        )
        assert r3_chat.status_code == 429
        assert r3_chat.json()["error"]["code"] == "AI_DAILY_QUOTA_EXCEEDED"

        # 4. SSE-ответ тоже возвращает безопасный код AI_DAILY_QUOTA_EXCEEDED.
        sse_resp = await client.post(
            f"/api/v1/chat/threads/{thread_id}/messages/stream",
            headers=user_h,
            json={"client_message_id": "c-sse", "content": "SSE сверх лимита"},
        )
        assert sse_resp.status_code == 200
        assert "AI_DAILY_QUOTA_EXCEEDED" in sse_resp.text

        # 5. Запись телеметрии /chat не хранит текст переписки.
        async with test_app.state.session_factory() as session:
            chat_runs = (await session.scalars(select(ChatLlmRun))).all()
            assert len(chat_runs) == 1
            assert chat_runs[0].provider == "openrouter"
            assert chat_runs[0].status == "succeeded"

        # 6. Вчерашний (UTC+5) run и mock/BYOK не расходуют квоту.
        _day_str, day_start_utc5, _next = utc5_day_bounds()
        async with begin_immediate(test_app.state.session_factory) as session:
            session.add(
                ChatLlmRun(
                    user_id=user_id,
                    thread_id=thread_id,
                    provider="openrouter",
                    model_id="test",
                    is_byok=False,
                    status="succeeded",
                    model_requests_cnt=1,
                    created_at=day_start_utc5 - timedelta(seconds=1),
                )
            )
            session.add(
                ChatLlmRun(
                    user_id=user_id,
                    thread_id=thread_id,
                    provider="byok",
                    model_id="custom",
                    is_byok=True,
                    status="succeeded",
                    model_requests_cnt=1,
                )
            )
            session.add(
                ChatLlmRun(
                    user_id=user_id,
                    thread_id=thread_id,
                    provider="mock",
                    model_id="mock",
                    is_byok=False,
                    status="succeeded",
                    model_requests_cnt=1,
                )
            )

        # 7. Валидация override: 0, -2, 10001 -> 422.
        for bad_val in (0, -2, 10001):
            bad = await client.put(
                f"/api/v1/admin/users/{user_id}/quota",
                headers=admin_h,
                json={"daily_ai_limit_override": bad_val},
            )
            assert bad.status_code == 422

        # 8. override = -1 снимает лимит; runtime default = 5 работает при override = null.
        unlim = await client.put(
            f"/api/v1/admin/users/{user_id}/quota",
            headers=admin_h,
            json={"daily_ai_limit_override": -1, "reason": "Тестовый безлимит"},
        )
        assert unlim.status_code == 200
        assert unlim.json()["effective_daily_ai_limit"] is None

        r4 = await client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            headers=user_h,
            json={"client_message_id": "c-3", "content": "После безлимита"},
        )
        assert r4.status_code == 200

        inherit = await client.put(
            f"/api/v1/admin/users/{user_id}/quota",
            headers=admin_h,
            json={"daily_ai_limit_override": None},
        )
        assert inherit.status_code == 200
        assert inherit.json()["effective_daily_ai_limit"] == 2

        ops_upd = await client.patch(
            "/api/v1/admin/ops",
            headers=admin_h,
            json={"daily_turn_limit_per_user": 5, "daily_turn_limit_global": 50},
        )
        assert ops_upd.status_code == 200
        assert ops_upd.json()["runtime"]["daily_turn_limit_per_user"] == 5

        r5 = await client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            headers=user_h,
            json={"client_message_id": "c-4", "content": "В пределах runtime-лимита"},
        )
        assert r5.status_code == 200


async def test_mock_provider_excluded_from_quota_and_activity_throttle_utc5(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """mock исключён из квоты, а last_active_at обновляется не чаще 1 раза в 15 минут."""
    settings = test_settings_factory(
        db_name="b3_mock_activity.sqlite",
        daily_turn_limit_per_user=1,
        daily_turn_limit_global=1,
    )
    async with app_client_factory(settings=settings) as (test_app, client):
        user_h, user_id = await _register(client, email="mockq@example.com", name="MockUser")
        thread_id = (
            await client.post("/api/v1/chat/threads", headers=user_h, json={"title": "T"})
        ).json()["id"]
        for i in range(3):
            resp = await client.post(
                f"/api/v1/chat/threads/{thread_id}/messages",
                headers=user_h,
                json={"client_message_id": f"m-{i}", "content": f"mock {i}"},
            )
            assert resp.status_code == 200

        # Проверка 15-минутного троттлинга и смены суток UTC+5 (19:05 UTC = 00:05 UTC+5).
        t1 = datetime(2026, 12, 22, 18, 55, 0, tzinfo=UTC5_TZ).astimezone()
        t_same = t1 + timedelta(minutes=5)
        t_next_day_utc5 = t1.replace(hour=23, minute=58) + timedelta(minutes=5)

        await touch_user_activity(test_app.state.session_factory, user_id, None, now_utc=t1)
        async with test_app.state.session_factory() as session:
            u = await session.get(User, user_id)
            assert u is not None and u.last_active_at is not None
            first_seen = u.last_active_at

        await touch_user_activity(
            test_app.state.session_factory, user_id, first_seen, now_utc=t_same
        )
        async with test_app.state.session_factory() as session:
            u = await session.get(User, user_id)
            assert u is not None and u.last_active_at == first_seen

        await touch_user_activity(
            test_app.state.session_factory, user_id, first_seen, now_utc=t_next_day_utc5
        )
        async with test_app.state.session_factory() as session:
            rows = (
                await session.scalars(
                    select(UserDailyActivity).where(UserDailyActivity.user_id == user_id)
                )
            ).all()
            assert len(rows) >= 2


async def test_admin_rbac_users_revoke_audit_exports_banners_feedback_and_modes(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Проверяет RBAC, Zero-PII карточку, revoke, аудит, CSV-экспорт, баннеры, режимы и ops."""
    settings = test_settings_factory(
        db_name="b3_admin_full.sqlite",
        registration_invite_code="SECRET-INVITE",
    )
    async with app_client_factory(settings=settings) as (test_app, client):
        # Сначала тестируем registration_mode="env" (требует инвайт).
        no_inv = await client.post(
            "/api/v1/auth/register",
            json={"email": "first@example.com", "name": "First", "password": "StrongPassword1!"},
        )
        assert no_inv.status_code == 403

        admin_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "admin-ops@example.com",
                "name": "AdminOps",
                "password": "StrongPassword1!",
                "invite_code": "SECRET-INVITE",
            },
        )
        assert admin_reg.status_code == 201
        admin_h = {"Authorization": f"Bearer {admin_reg.json()['access_token']}"}
        admin_id = str(admin_reg.json()["user"]["id"])
        test_app.state.settings.admin_user_ids = admin_id

        # Режим "open" снимает требование инвайта.
        assert (
            await client.patch(
                "/api/v1/admin/ops", headers=admin_h, json={"registration_mode": "open"}
            )
        ).status_code == 200
        member_h, member_id = await _register(
            client, email="member-b3@example.com", name="=FormulaUser"
        )

        # Режим "closed" блокирует регистрацию.
        assert (
            await client.patch(
                "/api/v1/admin/ops", headers=admin_h, json={"registration_mode": "closed"}
            )
        ).status_code == 200
        closed_reg = await client.post(
            "/api/v1/auth/register",
            json={"email": "blocked@example.com", "name": "Blk", "password": "StrongPassword1!"},
        )
        assert closed_reg.status_code == 403
        assert closed_reg.json()["error"]["code"] == "REGISTRATION_CLOSED"

        # Режим "invite_only" требует инвайт.
        assert (
            await client.patch(
                "/api/v1/admin/ops", headers=admin_h, json={"registration_mode": "invite_only"}
            )
        ).status_code == 200
        assert (
            await client.post(
                "/api/v1/auth/register",
                json={"email": "needinv@example.com", "name": "NI", "password": "StrongPassword1!"},
            )
        ).status_code == 403

        # Обычному пользователю закрыты все новые /admin/* эндпоинты.
        for path in (
            "/api/v1/admin/triage",
            "/api/v1/admin/analytics/product",
            "/api/v1/admin/analytics/ai",
            f"/api/v1/admin/users/{member_id}",
            "/api/v1/admin/audit",
            "/api/v1/admin/exports/users",
            "/api/v1/admin/feedback/reports",
            "/api/v1/admin/feedback/ai",
            "/api/v1/admin/ops",
            "/api/v1/admin/announcements",
        ):
            assert (await client.get(path, headers=member_h)).status_code == 403, path

        # Поиск/фильтр/сортировка + Zero-PII карточка (без приватного текста проекта).
        proj_id = (
            await client.post(
                "/api/v1/projects",
                headers=member_h,
                json={"title": "СЕКРЕТНЫЙ ПРОЕКТ", "description": "ПРИВАТНЫЙ ТЕКСТ"},
            )
        ).json()["id"]
        users_filtered = await client.get(
            "/api/v1/admin/users?q=member-b3&status=active&sort=last_active_desc",
            headers=admin_h,
        )
        assert users_filtered.status_code == 200
        assert len(users_filtered.json()) == 1
        card = await client.get(f"/api/v1/admin/users/{member_id}", headers=admin_h)
        assert card.status_code == 200
        assert "СЕКРЕТНЫЙ ПРОЕКТ" not in card.text
        assert "ПРИВАТНЫЙ ТЕКСТ" not in card.text

        # Баннеры: создание, отображение, скрытие после прочтения, обновление, удаление.
        ann = await client.post(
            "/api/v1/admin/announcements",
            headers=admin_h,
            json={"title": "Обновление", "text": "Новые функции B3", "is_banner": True},
        )
        assert ann.status_code == 201
        ann_id = ann.json()["id"]
        banner = await client.get("/api/v1/notifications/banner", headers=member_h)
        assert banner.status_code == 200 and banner.json()["id"] == ann_id
        assert (
            await client.put(f"/api/v1/notifications/{ann_id}/read", headers=member_h)
        ).status_code == 204
        assert (await client.get("/api/v1/notifications/banner", headers=member_h)).json() is None
        assert (
            await client.patch(
                f"/api/v1/admin/announcements/{ann_id}",
                headers=admin_h,
                json={"title": "Обновление v2", "is_banner": False},
            )
        ).status_code == 200
        assert (
            await client.delete(f"/api/v1/admin/announcements/{ann_id}", headers=admin_h)
        ).status_code == 204

        # Обратная связь: пользователь создаёт репорт, админ меняет статус.
        fb = await client.post(
            "/api/v1/feedback/reports",
            headers=member_h,
            json={"kind": "bug", "message": "=DROP TABLE", "route": "/dashboard"},
        )
        assert fb.status_code == 201
        fb_id = fb.json()["id"]
        inbox = await client.get("/api/v1/admin/feedback/reports?status=new", headers=admin_h)
        assert inbox.status_code == 200 and inbox.json()["total"] == 1
        upd = await client.patch(
            f"/api/v1/admin/feedback/reports/{fb_id}",
            headers=admin_h,
            json={"status": "resolved", "note": "Исправлено"},
        )
        assert upd.status_code == 200 and upd.json()["status"] == "resolved"

        # Экспорт CSV с защитой от формул и Cache-Control: no-store.
        exp_csv = await client.get("/api/v1/admin/exports/users?format=csv", headers=admin_h)
        assert exp_csv.status_code == 200
        assert exp_csv.headers["cache-control"] == "no-store"
        assert "'=FormulaUser" in exp_csv.text

        exp_json = await client.get("/api/v1/admin/exports/audit?format=json", headers=admin_h)
        assert exp_json.status_code == 200
        assert isinstance(exp_json.json(), list) and len(exp_json.json()) >= 5

        # Зависшие запуски в AgentRun и ChatLlmRun + reap_stale_runs_now.
        dlg_id = (
            await client.post(f"/api/v1/projects/{proj_id}/dialogs", headers=member_h, json={})
        ).json()["id"]
        old_ts = utc_now() - timedelta(seconds=3600)
        async with begin_immediate(test_app.state.session_factory) as session:
            session.add(
                AgentRun(
                    project_id=proj_id,
                    dialog_id=dlg_id,
                    owner_id=member_id,
                    client_message_id="stale-a",
                    attempt_no=1,
                    provider="openrouter",
                    model_id="pending",
                    prompt_version="v2",
                    status="running",
                    created_at=old_ts,
                )
            )
            session.add(
                ChatLlmRun(
                    user_id=member_id,
                    provider="openrouter",
                    model_id="pending",
                    is_byok=False,
                    status="running",
                    created_at=old_ts,
                )
            )
        ops_before = (await client.get("/api/v1/admin/ops", headers=admin_h)).json()
        assert ops_before["storage"]["state"] == "disabled"
        assert ops_before["stale_agent_runs"] == 1
        assert ops_before["stale_chat_runs"] == 1
        ops_reaped = (
            await client.patch(
                "/api/v1/admin/ops", headers=admin_h, json={"reap_stale_runs_now": True}
            )
        ).json()
        assert ops_reaped["reaped_count"] == 2
        assert ops_reaped["stale_agent_runs"] == 0
        assert ops_reaped["stale_chat_runs"] == 0

        # Режим обслуживания: 503 на мутации обычных юзеров, но чтение/login/health/admin работают.
        assert (
            await client.patch(
                "/api/v1/admin/ops",
                headers=admin_h,
                json={"maintenance_mode": True, "maintenance_message": "Техработы"},
            )
        ).status_code == 200
        blocked_mut = await client.post(
            "/api/v1/projects", headers=member_h, json={"title": "During maint"}
        )
        assert blocked_mut.status_code == 503
        assert blocked_mut.json()["error"]["code"] == "MAINTENANCE_MODE"
        assert (await client.get("/api/v1/health")).status_code == 200
        assert (await client.get("/api/v1/auth/me", headers=member_h)).status_code == 200
        assert (await client.get("/api/v1/projects", headers=member_h)).status_code == 200
        # Авторизация на /admin/* НЕ обходится при maintenance_mode=True.
        assert (
            await client.patch(
                "/api/v1/admin/ops", headers=member_h, json={"maintenance_mode": False}
            )
        ).status_code == 403
        # Админ успешно выключает maintenance_mode.
        assert (
            await client.patch(
                "/api/v1/admin/ops", headers=admin_h, json={"maintenance_mode": False}
            )
        ).status_code == 200
        assert (
            await client.post("/api/v1/projects", headers=member_h, json={"title": "After maint"})
        ).status_code == 201

        # revoke-sessions отзывает старый JWT пользователя.
        assert (
            await client.post(
                f"/api/v1/admin/users/{member_id}/revoke-sessions",
                headers=admin_h,
                json={"reason": "Проверка безопасности"},
            )
        ).status_code == 204
        assert (await client.get("/api/v1/auth/me", headers=member_h)).status_code == 401

        # Аудит содержит выполненные действия.
        async with test_app.state.session_factory() as session:
            actions = set((await session.scalars(select(ModerationEvent.action))).all())
        assert {
            "ops_update",
            "announcement_create",
            "announcement_update",
            "announcement_delete",
            "feedback_report_status",
            "export_data",
            "revoke_sessions",
        }.issubset(actions)


async def test_analytics_queries_under_50ms_and_combined_ai_breakdown(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Аналитика (/triage, /analytics/product, /analytics/ai) корректна и быстрее 50 мс."""
    settings = test_settings_factory(db_name="b3_analytics_perf.sqlite")
    async with app_client_factory(settings=settings) as (test_app, client):
        admin_h, admin_id = await _register(client, email="perf-admin@example.com", name="Perf")
        test_app.state.settings.admin_user_ids = admin_id
        proj_id = (
            await client.post("/api/v1/projects", headers=admin_h, json={"title": "PerfP"})
        ).json()["id"]

        async with begin_immediate(test_app.state.session_factory) as session:
            dlg_id = await session.scalar(select(Dialog.id).where(Dialog.project_id == proj_id))
            assert dlg_id is not None
            thread = ChatThread(user_id=admin_id, title="PerfThread")
            session.add(thread)
            await session.flush()
            for i in range(40):
                session.add(
                    AgentRun(
                        project_id=proj_id,
                        dialog_id=dlg_id,
                        owner_id=admin_id,
                        client_message_id=f"perf-{i}",
                        attempt_no=1,
                        provider="openrouter" if i % 2 == 0 else "mock",
                        model_id="openrouter/free" if i % 2 == 0 else "mock",
                        prompt_version="v2",
                        status="succeeded" if i % 5 != 0 else "failed",
                        model_requests_cnt=1,
                        prompt_tokens=100,
                        completion_tokens=40,
                        total_duration_ms=250,
                        error_code="LLM_TIMEOUT" if i % 5 == 0 else None,
                    )
                )
                session.add(
                    ChatLlmRun(
                        user_id=admin_id,
                        thread_id=thread.id,
                        provider="byok" if i % 3 == 0 else "cloudru",
                        model_id="custom" if i % 3 == 0 else "qwen",
                        is_byok=(i % 3 == 0),
                        status="succeeded",
                        model_requests_cnt=1,
                        prompt_tokens=80,
                        completion_tokens=30,
                        total_duration_ms=180,
                    )
                )

        # Прогрев + замер 3 аналитических эндпоинтов.
        for path in (
            "/api/v1/admin/triage",
            "/api/v1/admin/analytics/product?days=30",
            "/api/v1/admin/analytics/ai?days=14",
        ):
            warm = await client.get(path, headers=admin_h)
            assert warm.status_code == 200, warm.text
            t0 = time.perf_counter()
            res = await client.get(path, headers=admin_h)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert res.status_code == 200
            assert elapsed_ms < 50.0, f"{path} took {elapsed_ms:.1f} ms"

        ai_data = (await client.get("/api/v1/admin/analytics/ai?days=14", headers=admin_h)).json()
        assert ai_data["mock"]["turns"] == 20
        assert ai_data["byok"]["turns"] == 14
        assert ai_data["billable"]["turns"] == 46
        assert ai_data["errors_by_code"]["LLM_TIMEOUT"] == 8

        prod_data = (
            await client.get("/api/v1/admin/analytics/product?days=30", headers=admin_h)
        ).json()
        assert len(prod_data["funnel"]) == 7
        assert [r["period"] for r in prod_data["retention"]] == ["D1", "D7", "D30"]

        # Проверяем, что параллельные запросы к /chat и тренеру корректно считаются в БД.
        async with test_app.state.session_factory() as session:
            assert (await session.scalar(select(func.count(ChatLlmRun.id)))) == 40


async def test_concurrent_trainer_and_chat_share_quota_atomically(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Конкурентные запросы к тренеру и /chat при лимите 1 дают строго один 200 и один 429."""
    settings = test_settings_factory(
        db_name="b3_concurrent_quota.sqlite",
        daily_turn_limit_per_user=1,
        daily_turn_limit_global=10,
    )
    async with app_client_factory(settings=settings, llm_provider=_BillableMockProvider()) as (
        _test_app,
        client,
    ):
        user_h, _user_id = await _register(client, email="race-b3@example.com", name="RaceUser")
        proj_id = (
            await client.post("/api/v1/projects", headers=user_h, json={"title": "RaceP"})
        ).json()["id"]
        dlg_id = (
            await client.post(f"/api/v1/projects/{proj_id}/dialogs", headers=user_h, json={})
        ).json()["id"]
        thread_id = (
            await client.post("/api/v1/chat/threads", headers=user_h, json={"title": "RaceChat"})
        ).json()["id"]

        resp_trainer, resp_chat = await asyncio.gather(
            client.post(
                f"/api/v1/projects/{proj_id}/dialogs/{dlg_id}/messages",
                headers=user_h,
                json={"client_message_id": "rc-t", "content": "Тренер", "mode": "general"},
            ),
            client.post(
                f"/api/v1/chat/threads/{thread_id}/messages",
                headers=user_h,
                json={"client_message_id": "rc-c", "content": "Чат"},
            ),
        )
        assert sorted([resp_trainer.status_code, resp_chat.status_code]) == [200, 429]
        rejected = resp_trainer if resp_trainer.status_code == 429 else resp_chat
        assert rejected.json()["error"]["code"] == "AI_DAILY_QUOTA_EXCEEDED"


async def test_active_reservation_settlement_and_private_keys(
    test_settings_factory, app_client_factory
):
    """Занятый резерв нельзя повторно потратить, личные модели не учитываются."""
    settings = test_settings_factory(db_name="reserve.sqlite")
    async with app_client_factory(settings=settings) as (app, client):
        headers, uid = await _register(client, email="reserve@example.com", name="Админ")
        app.state.settings.admin_user_ids = uid
        path = "/api/v1/admin/policy"
        config = {
            "input_rate": 10,
            "output_rate": 20,
            "budget": 3,
            "reserve_input": 10000,
            "reserve_output": 5000,
            "rates": [{"model": "pro", "input_rate": 100, "output_rate": 200}],
        }
        assert (await client.put(path, headers=headers, json=config)).status_code == 200
        async with begin_immediate(app.state.session_factory) as session:
            active = ChatLlmRun(
                user_id=uid, provider="cloudru", model_id="pending", status="running"
            )
            session.add_all(
                [
                    active,
                    ChatLlmRun(
                        user_id=uid, provider="byok", model_id="pro", status="running", is_byok=True
                    ),
                ]
            )
            await session.flush()
            run_id = active.id
        assert (await client.get(path, headers=headers)).json()["reserved"] == 2
        async with begin_immediate(app.state.session_factory) as session:
            row = await session.get(ChatLlmRun, run_id)
            row.status = "succeeded"
            row.model_id = "pro"
            row.model_requests_cnt = 1
            row.prompt_tokens = row.completion_tokens = 1000
        data = (await client.get(path, headers=headers)).json()
        assert data["reserved"] == 0 and data["spent"] == 0.3
