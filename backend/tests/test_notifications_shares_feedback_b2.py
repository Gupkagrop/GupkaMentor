"""Тесты фазы B2: уведомления (5 событий), публичная витрина /share, отзывы ИИ и репорты."""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from httpx import AsyncClient
from sqlalchemy import select, update

from app.config import Settings
from app.services.notifications import sanitize_internal_path
from app.storage.models import ProjectShare, UserNotification, utc_now
from tests.conftest import ClientOpener


async def _register(client: AsyncClient, email: str, name: str) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "Password123!"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


async def _create_project(client: AsyncClient, headers: dict[str, str], title: str) -> str:
    resp = await client.post("/api/v1/projects", headers=headers, json={"title": title})
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


async def _add_member(
    client: AsyncClient,
    owner_h: dict[str, str],
    pid: str,
    email: str,
) -> None:
    resp = await client.post(
        f"/api/v1/projects/{pid}/members",
        headers=owner_h,
        json={"email": email},
    )
    assert resp.status_code in (200, 201), resp.text


async def test_notifications_5_events_dedup_rollback_and_revoked_access(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    settings = test_settings_factory(db_name="notif_b2.sqlite")
    async with app_client_factory(settings=settings) as (test_app, client):
        owner_h, owner_id = await _register(client, "n-owner@example.com", "Owner")
        member_h, member_id = await _register(client, "n-member@example.com", "Member")
        pid = await _create_project(client, owner_h, "Notif Project")

        # 1. member_joined уведомляет существующих участников, исключая инициатора.
        await _add_member(client, owner_h, pid, "n-member@example.com")
        owner_cnt = (await client.get("/api/v1/notifications/unread-count", headers=owner_h)).json()
        member_cnt = (
            await client.get("/api/v1/notifications/unread-count", headers=member_h)
        ).json()
        assert owner_cnt["events_unread"] == 1
        assert member_cnt["events_unread"] == 0

        # 2. task_assigned уведомляет нового исполнителя, а проваленный запрос откатывает запись.
        task_resp = await client.post(
            f"/api/v1/projects/{pid}/backlog",
            headers=owner_h,
            json={"title": "Task A", "assignee_user_id": member_id},
        )
        assert task_resp.status_code == 201
        task_id = task_resp.json()["id"]
        assert (await client.get("/api/v1/notifications/unread-count", headers=member_h)).json()[
            "events_unread"
        ] == 1

        # Откат: попытка PATCH с устаревшей версией не создаёт уведомлений.
        fail_patch = await client.patch(
            f"/api/v1/projects/{pid}/backlog/{task_id}",
            headers=owner_h,
            json={"expected_version": 999, "assignee_user_id": member_id},
        )
        assert fail_patch.status_code == 409
        assert (await client.get("/api/v1/notifications/unread-count", headers=member_h)).json()[
            "events_unread"
        ] == 1

        # Дедупликация 15 минут: переназначение туда-обратно не плодит непрочитанные дубли.
        await client.patch(
            f"/api/v1/projects/{pid}/backlog/{task_id}",
            headers=owner_h,
            json={"expected_version": 1, "assignee_user_id": None},
        )
        await client.patch(
            f"/api/v1/projects/{pid}/backlog/{task_id}",
            headers=owner_h,
            json={"expected_version": 2, "assignee_user_id": member_id},
        )
        assert (await client.get("/api/v1/notifications/unread-count", headers=member_h)).json()[
            "events_unread"
        ] == 1

        # 3. needs_review: сначала создаём smarter v1, потом меняем upstream ikr.
        sm = await client.put(
            f"/api/v1/projects/{pid}/artifacts/smarter",
            headers=owner_h,
            json={"expected_version": 0, "data": {"specific": "Goal v1"}},
        )
        assert sm.status_code == 200
        ikr = await client.put(
            f"/api/v1/projects/{pid}/artifacts/ikr",
            headers=owner_h,
            json={"expected_version": 0, "data": {"level_1_self_service": "IKR v1"}},
        )
        assert ikr.status_code == 200

        # 4. sprint_started
        spr = (
            await client.post(
                f"/api/v1/projects/{pid}/sprints",
                headers=owner_h,
                json={"title": "Sprint 1", "capacity_unit": "hours", "capacity_limit": 10},
            )
        ).json()
        assert (
            await client.post(
                f"/api/v1/projects/{pid}/sprints/{spr['id']}/start",
                headers=owner_h,
                json={"expected_version": spr["version"]},
            )
        ).status_code == 200

        # 5. draft_applied (через реальный mock-ход тренера).
        dlg = (await client.get(f"/api/v1/projects/{pid}/dialogs", headers=owner_h)).json()[0]
        turn_resp = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{dlg['id']}/messages",
            headers=owner_h,
            json={
                "client_message_id": "b2-draft-msg-1",
                "content": "Предложи формулировку ИКР",
                "mode": "ikr",
            },
        )
        assert turn_resp.status_code == 200, turn_resp.text
        draft_obj = turn_resp.json()["assistant_message"]["draft"]
        if draft_obj is not None:
            apply_resp = await client.post(
                f"/api/v1/projects/{pid}/drafts/{draft_obj['id']}/apply",
                headers=owner_h,
                json={},
            )
            assert apply_resp.status_code == 200

        feed_member = (
            await client.get(
                "/api/v1/notifications/feed?kind=event&unread_only=true", headers=member_h
            )
        ).json()
        event_types = {item["event_type"] for item in feed_member["items"]}
        assert {"task_assigned", "needs_review", "sprint_started"}.issubset(event_types)
        if draft_obj is not None:
            assert "draft_applied" in event_types

        # Отметка одного события прочитанным и проверка read-all.
        first_event_id = feed_member["items"][0]["id"]
        assert (
            await client.put(
                f"/api/v1/notifications/events/{first_event_id}/read",
                headers=member_h,
            )
        ).status_code == 204
        assert (
            await client.put("/api/v1/notifications/read-all", headers=member_h)
        ).status_code == 200
        assert (await client.get("/api/v1/notifications/unread-count", headers=member_h)).json()[
            "events_unread"
        ] == 0

        # После удаления участника события проекта скрываются из его ленты.
        assert (
            await client.delete(f"/api/v1/projects/{pid}/members/{member_id}", headers=owner_h)
        ).status_code == 204
        revoked_feed = (
            await client.get("/api/v1/notifications/feed?kind=event", headers=member_h)
        ).json()
        assert revoked_feed["items"] == []

        # Проверка санитизации внутренних путей.
        assert sanitize_internal_path("https://evil.example/steal") == "/dashboard"
        assert sanitize_internal_path("//evil.example") == "/dashboard"
        assert sanitize_internal_path("/projects/123?tool=backlog") == "/projects/123?tool=backlog"

        # Исключаем неиспользуемую переменную.
        async with test_app.state.session_factory() as session:
            owner_rows = (
                await session.scalars(
                    select(UserNotification).where(UserNotification.user_id == owner_id)
                )
            ).all()
            assert all(row.actor_user_id != owner_id for row in owner_rows)


async def test_public_share_allowlist_pii_headers_and_spa(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    tmp_path: Path,
) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>SPA</body></html>", encoding="utf-8")
    settings = test_settings_factory(
        db_name="share_b2.sqlite",
        frontend_dist_dir=str(dist_dir),
    )
    async with app_client_factory(settings=settings) as (test_app, client):
        owner_h, owner_id = await _register(client, "sh-owner@example.com", "SecretOwnerName")
        member_h, member_id = await _register(client, "sh-mem@example.com", "SecretMemberName")
        pid = await _create_project(client, owner_h, "Showcase test.pii@example.com")
        await _add_member(client, owner_h, pid, "sh-mem@example.com")

        # Добавляем синтетические PII-маркеры и приватные сущности.
        await client.put(
            f"/api/v1/projects/{pid}/artifacts/ikr",
            headers=owner_h,
            json={
                "expected_version": 0,
                "data": {"level_1_self_service": "Call +7 999 123-45-67 or test.pii@example.com"},
            },
        )
        await client.post(
            f"/api/v1/projects/{pid}/materials",
            headers=owner_h,
            json={
                "title": "PrivateMat",
                "kind": "note",
                "status": "conducted",
                "content": "SECRETMAT",
            },
        )
        await client.post(
            f"/api/v1/projects/{pid}/memory",
            headers=owner_h,
            json={"kind": "decision", "content": "SECRETMEM"},
        )
        task_resp = await client.post(
            f"/api/v1/projects/{pid}/backlog",
            headers=owner_h,
            json={
                "title": "PublicTask test.pii@example.com",
                "assignee_user_id": member_id,
                "executor": "agent",
                "result_url": "https://secret.example.com/private-result",
                "acceptance_criteria": ["Check +7 999 123-45-67"],
            },
        )
        assert task_resp.status_code == 201
        await client.post(
            f"/api/v1/projects/{pid}/sprints",
            headers=owner_h,
            json={
                "title": "Sprint 1",
                "goal": "Goal test.pii@example.com",
                "backlog_item_ids": [task_resp.json()["id"]],
            },
        )

        # Ответственного назначает только владелец, только участника проекта.
        owner_path = f"/api/v1/projects/{pid}/approvals/ikr/owner"
        assert (
            await client.put(owner_path, headers=member_h, json={"user_id": member_id})
        ).status_code == 403
        assert (
            await client.put(owner_path, headers=owner_h, json={"user_id": member_id})
        ).status_code == 204
        owners = await client.get(f"/api/v1/projects/{pid}/approvals/owners", headers=member_h)
        assert owners.status_code == 200
        assert owners.json() == [{"module_type": "ikr", "user_id": member_id}]
        assert (
            await client.put(owner_path, headers=owner_h, json={"user_id": None})
        ).status_code == 204

        # Согласование привязано к версии и выбранному участнику.
        approval_path = f"/api/v1/projects/{pid}/approvals/ikr"
        request = await client.put(
            approval_path, headers=owner_h, json={"reviewer_id": member_id, "expected_version": 1}
        )
        assert request.status_code == 200, request.text
        assert request.json()["status"] == "pending"
        assert (
            await client.post(
                approval_path + "/decision",
                headers=owner_h,
                json={"decision": "approved", "expected_version": 1},
            )
        ).status_code == 403
        decision = await client.post(
            approval_path + "/decision",
            headers=member_h,
            json={"decision": "approved", "expected_version": 1},
        )
        assert decision.status_code == 200, decision.text
        assert decision.json()["status"] == "approved"
        assert (
            await client.post(
                approval_path + "/decision",
                headers=member_h,
                json={"decision": "approved", "expected_version": 1},
            )
        ).status_code == 409

        history = await client.get(f"/api/v1/projects/{pid}/approvals/history", headers=member_h)
        assert history.status_code == 200
        assert {event["action"] for event in history.json()} == {"requested", "approved"}
        assert {event["actor_id"] for event in history.json()} == {owner_id, member_id}

        comment_url = approval_path + "/comments"
        comment = await client.post(
            comment_url,
            headers=member_h,
            json={"expected_version": 1, "excerpt": "Call", "comment": "Уточнить основание"},
        )
        assert comment.status_code == 200, comment.text
        assert comment.json()["excerpt"] == "Call"
        assert (
            await client.post(
                comment_url,
                headers=member_h,
                json={
                    "expected_version": 1,
                    "excerpt": "Несуществующий фрагмент",
                    "comment": "Уточнить",
                },
            )
        ).status_code == 422
        assert (
            await client.post(
                comment_url,
                headers=member_h,
                json={"expected_version": 2, "excerpt": "Call", "comment": "Уточнить"},
            )
        ).status_code == 409

        # После изменения документа утверждение старой версии невозможно.
        changed = await client.put(
            f"/api/v1/projects/{pid}/artifacts/ikr",
            headers=owner_h,
            json={"expected_version": 1, "data": {"level_1_self_service": "Новая версия"}},
        )
        assert changed.status_code == 200
        approvals = await client.get(f"/api/v1/projects/{pid}/approvals", headers=member_h)
        assert approvals.status_code == 200
        assert approvals.json()[0]["current"] is False
        assert (
            await client.put(
                approval_path,
                headers=owner_h,
                json={"reviewer_id": member_id, "expected_version": 1},
            )
        ).status_code == 409
        outsider_h, _ = await _register(client, "sh-outsider@example.com", "Outsider")
        assert (
            await client.get(f"/api/v1/projects/{pid}/approvals", headers=outsider_h)
        ).status_code == 404
        assert (
            await client.put(
                approval_path,
                headers=outsider_h,
                json={"reviewer_id": member_id, "expected_version": 2},
            )
        ).status_code == 404

        # Персональный доступ связан с аккаунтом и отдельным набором разделов.
        grant_path = f"/api/v1/projects/{pid}/personal-shares"
        payload = {
            "email": "sh-outsider@example.com",
            "role": "customer",
            "sections": ["overview"],
            "days": 7,
        }
        assert (await client.post(grant_path, headers=member_h, json=payload)).status_code == 403
        grant = await client.post(grant_path, headers=owner_h, json=payload)
        assert grant.status_code == 200, grant.text
        grant_id = grant.json()["id"]
        feed_url = "/api/v1/notifications/feed?kind=event"
        feed = await client.get(feed_url, headers=outsider_h)
        assert feed.status_code == 200 and "/dashboard?shared=1" in feed.text
        my_shares = await client.get("/api/v1/shared-with-me", headers=outsider_h)
        assert my_shares.status_code == 200 and my_shares.json()[0]["id"] == grant_id
        view = await client.get(f"/api/v1/shared-with-me/{grant_id}", headers=outsider_h)
        assert view.status_code == 200 and view.json()["sections"] == ["overview"]
        assert (
            await client.get(f"/api/v1/shared-with-me/{grant_id}", headers=member_h)
        ).status_code == 404
        assert (await client.delete(f"{grant_path}/{grant_id}", headers=owner_h)).status_code == 204
        assert (
            await client.get(f"/api/v1/shared-with-me/{grant_id}", headers=member_h)
        ).status_code == 404

        assert (
            await client.get(f"/api/v1/shared-with-me/{grant_id}", headers=outsider_h)
        ).status_code == 404
        assert "/dashboard?shared=1" not in (await client.get(feed_url, headers=outsider_h)).text

        # Member не может управлять витриной.
        assert (
            await client.get(f"/api/v1/projects/{pid}/share", headers=member_h)
        ).status_code == 403

        # Создаём витрину с секциями по умолчанию (backlog и sprints выключены).
        put_default = await client.put(
            f"/api/v1/projects/{pid}/share",
            headers=owner_h,
            json={"expires_in_days": 7},
        )
        assert put_default.status_code == 200
        cfg = put_default.json()
        assert cfg["sections"] == ["overview", "ikr", "smarter", "canvas"]
        token = cfg["token"]
        assert isinstance(token, str) and len(token) >= 32

        # Смена разделов сохраняет срок, а явное null отключает его.
        original_expiry = cfg["expires_at"]
        updated = await client.put(
            f"/api/v1/projects/{pid}/share", headers=owner_h, json={"sections": ["overview"]}
        )
        assert updated.status_code == 200
        assert updated.json()["expires_at"] == original_expiry
        unlimited = await client.put(
            f"/api/v1/projects/{pid}/share", headers=owner_h, json={"expires_in_days": None}
        )
        assert unlimited.status_code == 200
        assert unlimited.json()["expires_at"] is None
        assert (
            await client.put(
                f"/api/v1/projects/{pid}/share", headers=owner_h, json={"expires_in_days": 366}
            )
        ).status_code == 422
        assert (
            await client.put(
                f"/api/v1/projects/{pid}/share", headers=member_h, json={"expires_in_days": 90}
            )
        ).status_code == 403
        await client.put(
            f"/api/v1/projects/{pid}/share", headers=owner_h, json={"expires_in_days": 7}
        )

        # HTML-маршрут /share/<token> отдаёт no-store + noindex, а пустой /share — 404.
        html_resp = await client.get(f"/share/{token}")
        assert html_resp.status_code == 200
        assert html_resp.headers["cache-control"] == "no-store"
        assert "noindex" in html_resp.headers["x-robots-tag"]
        assert (await client.get("/share")).status_code == 404

        # Анонимный запрос к витрине по умолчанию не включает backlog/sprints.
        pub_resp = await client.get(f"/api/v1/public/share/{token}")
        assert pub_resp.status_code == 200
        assert pub_resp.headers["cache-control"] == "no-store"
        assert "noindex" in pub_resp.headers["x-robots-tag"]
        pub_default = pub_resp.json()
        assert pub_default["backlog"] is None
        assert pub_default["sprints"] is None

        # Включаем backlog и sprints opt-in и проверяем строгий allowlist 0 PII.
        await client.put(
            f"/api/v1/projects/{pid}/share",
            headers=owner_h,
            json={"sections": ["overview", "ikr", "backlog", "sprints"], "expires_in_days": 30},
        )
        pub_full_text = (await client.get(f"/api/v1/public/share/{token}")).text
        for forbidden in (
            "test.pii@example.com",
            "+7 999 123-45-67",
            "SECRETMAT",
            "SECRETMEM",
            "secret.example.com",
            "SecretOwnerName",
            "SecretMemberName",
            owner_id,
            member_id,
        ):
            assert forbidden not in pub_full_text, f"Утечка {forbidden} в публичной витрине!"

        pub_full = (await client.get(f"/api/v1/public/share/{token}")).json()
        assert set(pub_full["backlog"][0].keys()) == {
            "title",
            "item_type",
            "priority",
            "status",
            "epic",
            "executor",
            "acceptance_criteria",
        }
        assert pub_full["sprints"][0]["items_total"] == 1
        assert pub_full["sprints"][0]["items_done"] == 0

        # Ротация инвалидирует старый токен.
        rot = (
            await client.put(
                f"/api/v1/projects/{pid}/share",
                headers=owner_h,
                json={"sections": ["overview"], "rotate": True},
            )
        ).json()
        new_token = rot["token"]
        assert new_token != token
        assert (await client.get(f"/api/v1/public/share/{token}")).status_code == 404
        assert (await client.get(f"/api/v1/public/share/{new_token}")).status_code == 200

        # Истёкший срок -> 404.
        async with test_app.state.session_factory() as session:
            await session.execute(
                update(ProjectShare)
                .where(ProjectShare.project_id == pid)
                .values(expires_at=utc_now() - timedelta(minutes=5))
            )
            await session.commit()
        assert (await client.get(f"/api/v1/public/share/{new_token}")).status_code == 404

        # Истёкший токен нельзя оживить изменением срока.
        renewed = await client.put(
            f"/api/v1/projects/{pid}/share", headers=owner_h, json={"expires_in_days": 90}
        )
        assert renewed.status_code == 200
        renewed_token = renewed.json()["token"]
        assert renewed_token and renewed_token != new_token
        assert (await client.get(f"/api/v1/public/share/{new_token}")).status_code == 404
        assert (await client.get(f"/api/v1/public/share/{renewed_token}")).status_code == 200
        new_token = renewed_token

        # Возвращаем срок, архивируем проект -> 404.
        async with test_app.state.session_factory() as session:
            await session.execute(
                update(ProjectShare)
                .where(ProjectShare.project_id == pid)
                .values(expires_at=utc_now() + timedelta(days=5))
            )
            await session.commit()
        assert (
            await client.post(f"/api/v1/projects/{pid}/archive", headers=owner_h)
        ).status_code == 200
        assert (await client.get(f"/api/v1/public/share/{new_token}")).status_code == 404

        # Отзыв разрешён и для архивного проекта.
        assert (
            await client.delete(f"/api/v1/projects/{pid}/share", headers=owner_h)
        ).status_code == 204
        assert (await client.get(f"/api/v1/public/share/{new_token}")).status_code == 404

        # Неизвестный токен -> тот же 404.
        assert (await client.get("/api/v1/public/share/unknown-token-value")).status_code == 404


async def test_public_share_rate_limit(client: AsyncClient) -> None:
    for _ in range(60):
        resp = await client.get("/api/v1/public/share/nonexistent-rl-token")
        assert resp.status_code == 404
    limited = await client.get("/api/v1/public/share/nonexistent-rl-token")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"


async def test_ai_feedback_and_user_feedback_reports(client: AsyncClient) -> None:
    h1, _ = await _register(client, "fb1@example.com", "FB One")
    h2, _ = await _register(client, "fb2@example.com", "FB Two")
    pid = await _create_project(client, h1, "FB Project")

    # Получаем ответ ассистента в тренере.
    dlg = (await client.get(f"/api/v1/projects/{pid}/dialogs", headers=h1)).json()[0]
    tr_resp = await client.post(
        f"/api/v1/projects/{pid}/dialogs/{dlg['id']}/messages",
        headers=h1,
        json={"client_message_id": "fb-msg-1", "content": "Привет", "mode": "general"},
    )
    assert tr_resp.status_code == 200
    tr_assistant_id = tr_resp.json()["assistant_message"]["id"]

    # Чужой пользователь получает 404.
    assert (
        await client.put(
            "/api/v1/feedback/ai",
            headers=h2,
            json={"source": "trainer", "message_id": tr_assistant_id, "rating": "up"},
        )
    ).status_code == 404

    # Ставим, обновляем и снимаем оценку в тренере.
    assert (
        await client.put(
            "/api/v1/feedback/ai",
            headers=h1,
            json={"source": "trainer", "message_id": tr_assistant_id, "rating": "up"},
        )
    ).status_code == 200
    assert (
        await client.put(
            "/api/v1/feedback/ai",
            headers=h1,
            json={
                "source": "trainer",
                "message_id": tr_assistant_id,
                "rating": "down",
                "reason": "too_generic",
                "comment": "Need more detail",
            },
        )
    ).status_code == 200
    dlg_detail = (
        await client.get(f"/api/v1/projects/{pid}/dialogs/{dlg['id']}", headers=h1)
    ).json()
    assert dlg_detail["turns"][0]["assistant_message"]["my_rating"] == "down"

    assert (
        await client.delete(f"/api/v1/feedback/ai/trainer/{tr_assistant_id}", headers=h1)
    ).status_code == 204
    dlg_after = (await client.get(f"/api/v1/projects/{pid}/dialogs/{dlg['id']}", headers=h1)).json()
    assert dlg_after["turns"][0]["assistant_message"]["my_rating"] is None

    # Свободный чат: ставим оценку и проверяем my_rating.
    chat_resp = await client.post(
        "/api/v1/chat/threads/first-message",
        headers=h1,
        json={"content": "Помоги с задачей", "client_message_id": "chat-fb-1"},
    )
    assert chat_resp.status_code == 200, chat_resp.text
    thread_id = chat_resp.json()["thread"]["id"]
    chat_assistant_id = chat_resp.json()["assistant_message"]["id"]

    assert (
        await client.put(
            "/api/v1/feedback/ai",
            headers=h1,
            json={"source": "chat", "message_id": chat_assistant_id, "rating": "up"},
        )
    ).status_code == 200
    thread_detail = (await client.get(f"/api/v1/chat/threads/{thread_id}", headers=h1)).json()
    assistant_msgs = [m for m in thread_detail["messages"] if m["role"] == "assistant"]
    assert assistant_msgs[0]["my_rating"] == "up"

    # Пользовательские отчёты: query/token срезается, лимит 10/час.
    r1 = await client.post(
        "/api/v1/feedback/reports",
        headers=h1,
        json={
            "kind": "bug",
            "message": "Кнопка не нажимается",
            "route": "/projects/123?token=supersecret#hash",
            "app_version": "0.1.0",
            "viewport": "390x844",
        },
    )
    assert r1.status_code == 201
    assert r1.json()["route"] == "/projects/123"
    assert "supersecret" not in r1.text

    for i in range(9):
        rx = await client.post(
            "/api/v1/feedback/reports",
            headers=h1,
            json={"kind": "idea", "message": f"Идея номер {i}"},
        )
        assert rx.status_code == 201
    rl_resp = await client.post(
        "/api/v1/feedback/reports",
        headers=h1,
        json={"kind": "ux", "message": "Одиннадцатый отчёт"},
    )
    assert rl_resp.status_code == 429
    assert rl_resp.json()["error"]["code"] == "RATE_LIMITED"
