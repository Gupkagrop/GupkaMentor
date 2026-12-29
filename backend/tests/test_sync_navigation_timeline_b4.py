"""Тесты фазы B4: синхронизация навигации, таймлайн project_events и маршрут /dashboard."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy import delete

from app.config import Settings
from app.core.frontend_serving import mount_frontend_dist
from app.storage.models import Dialog


def _auth(token: str) -> dict[str, str]:
    """Формирует заголовок Bearer-авторизации."""
    return {"Authorization": f"Bearer {token}"}


async def _register(client: AsyncClient, email: str, name: str) -> tuple[str, str]:
    """Регистрирует пользователя и возвращает (token, user_id)."""
    resp = await client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "strong-password-123"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return str(data["access_token"]), str(data["user"]["id"])


async def _create_project(client: AsyncClient, token: str, title: str) -> str:
    """Создаёт проект и возвращает его id."""
    resp = await client.post(
        "/api/v1/projects",
        headers=_auth(token),
        json={"title": title},
    )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


async def test_preferences_navigation_sync_conflicts_and_legacy_compat(
    client: AsyncClient,
) -> None:
    """Проверяет совместимость legacy theory_seen_tools, ревизии, 409 и запрет Canvas-координат."""
    token, _uid = await _register(client, "nav-owner@example.com", "Владелец Нав")
    headers = _auth(token)
    project_id = await _create_project(client, token, "Проект А")

    # 1. Начальное состояние (пустая навигация, ревизия 0).
    init_resp = await client.get("/api/v1/users/me/preferences", headers=headers)
    assert init_resp.status_code == 200, init_resp.text
    init_data = init_resp.json()
    assert init_data["theory_seen_tools"] == []
    assert init_data["navigation_revision"] == 0
    assert init_data["navigation"] == {
        "favorites": [],
        "desktop": {"quick": [], "collapsed": []},
        "mobile": {"quick": [], "collapsed": []},
    }

    # 2. Legacy PUT только с theory_seen_tools не ломает navigation_revision.
    legacy_resp = await client.put(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"theory_seen_tools": ["ikr"]},
    )
    assert legacy_resp.status_code == 200, legacy_resp.text
    assert legacy_resp.json()["theory_seen_tools"] == ["ikr"]
    assert legacy_resp.json()["navigation_revision"] == 0

    # 3. Запрет передачи navigation без expected_navigation_revision.
    missing_rev = await client.put(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"navigation": {"favorites": ["module:projects"]}},
    )
    assert missing_rev.status_code == 422

    # 4. Запрет координат Canvas внутри navigation (extra='forbid').
    bad_canvas = await client.put(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={
            "expected_navigation_revision": 0,
            "navigation": {
                "favorites": ["module:projects"],
                "zoom": 1.25,
                "x": 120,
                "y": 40,
            },
        },
    )
    assert bad_canvas.status_code == 422

    # 5. Независимое обновление navigation сохраняет theory_seen_tools, порядок и раскладки.
    nav_payload = {
        "favorites": [f"tool:{project_id}:backlog", "module:projects", f"project:{project_id}"],
        "desktop": {"quick": ["module:dashboard", "module:projects"], "collapsed": ["research"]},
        "mobile": {"quick": ["module:projects"], "collapsed": ["sections", "delivery"]},
    }
    update_resp = await client.put(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"expected_navigation_revision": 0, "navigation": nav_payload},
    )
    assert update_resp.status_code == 200, update_resp.text
    updated = update_resp.json()
    assert updated["theory_seen_tools"] == ["ikr"]
    assert updated["navigation_revision"] == 1
    assert updated["navigation"] == nav_payload

    # 6. Повторное обновление theory_seen_tools сохраняет navigation и ревизию 1.
    legacy2 = await client.put(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={"theory_seen_tools": ["smarter"]},
    )
    assert legacy2.status_code == 200, legacy2.text
    assert legacy2.json()["theory_seen_tools"] == ["ikr", "smarter"]
    assert legacy2.json()["navigation_revision"] == 1
    assert legacy2.json()["navigation"] == nav_payload

    # 7. Конфликт двух устройств при устаревшей ревизии -> 409 PREFERENCES_VERSION_CONFLICT.
    conflict_resp = await client.put(
        "/api/v1/users/me/preferences",
        headers=headers,
        json={
            "expected_navigation_revision": 0,
            "navigation": {"favorites": ["module:chat"]},
        },
    )
    assert conflict_resp.status_code == 409, conflict_resp.text
    err = conflict_resp.json()["error"]
    assert err["code"] == "PREFERENCES_VERSION_CONFLICT"
    assert err["details"]["current_revision"] == 1
    assert err["details"]["current_navigation"] == nav_payload


async def test_preferences_role_access_filtering_and_deleted_dialog_resilience(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    """Скрывает недоступные проекты, чаты, module:admin и очищает удалённый active_dialog_id."""
    owner_token, owner_id = await _register(client, "nav-a@example.com", "Алиса")
    other_token, _other_id = await _register(client, "nav-b@example.com", "Борис")

    # Создаём проект владельца, общий проект и чужой проект.
    shared_project_id = await _create_project(client, owner_token, "Общий проект")
    foreign_project_id = await _create_project(client, other_token, "Чужой проект")

    # Добавляем Бориса в общий проект.
    add_resp = await client.post(
        f"/api/v1/projects/{shared_project_id}/members",
        headers=_auth(owner_token),
        json={"email": "nav-b@example.com"},
    )
    assert add_resp.status_code == 201, add_resp.text

    # Создаём чат Бориса и временно делаем Алису админом.
    chat_resp = await client.post(
        "/api/v1/chat/threads",
        headers=_auth(other_token),
        json={"title": "Личный чат Бориса"},
    )
    assert chat_resp.status_code == 201, chat_resp.text
    boris_chat_id = str(chat_resp.json()["id"])

    session_factory = app.state.session_factory
    app.state.settings.admin_user_ids = owner_id

    # Сохраняем избранное Алисы с module:admin, чужим проектом и чужим чатом.
    save_owner = await client.put(
        "/api/v1/users/me/preferences",
        headers=_auth(owner_token),
        json={
            "expected_navigation_revision": 0,
            "navigation": {
                "favorites": [
                    "module:admin",
                    f"project:{shared_project_id}",
                    f"project:{foreign_project_id}",
                    f"tool:{foreign_project_id}:backlog",
                    f"chat:{boris_chat_id}",
                ],
                "desktop": {"quick": ["module:admin", "module:projects"], "collapsed": []},
                "mobile": {"quick": ["module:admin"], "collapsed": []},
            },
        },
    )
    assert save_owner.status_code == 200, save_owner.text
    assert save_owner.json()["navigation"]["favorites"] == [
        "module:admin",
        f"project:{shared_project_id}",
    ]

    # Отзываем права admin -> module:admin скрывается на чтении.
    app.state.settings.admin_user_ids = ""

    after_revoke_admin = await client.get(
        "/api/v1/users/me/preferences", headers=_auth(owner_token)
    )
    assert after_revoke_admin.status_code == 200
    assert after_revoke_admin.json()["navigation"]["favorites"] == [f"project:{shared_project_id}"]
    assert after_revoke_admin.json()["navigation"]["desktop"]["quick"] == ["module:projects"]
    assert after_revoke_admin.json()["navigation"]["mobile"]["quick"] == []

    # Борис закрепляет общий проект и инструмент, затем его исключают -> оба скрываются.
    boris_save = await client.put(
        "/api/v1/users/me/preferences",
        headers=_auth(other_token),
        json={
            "expected_navigation_revision": 0,
            "navigation": {
                "favorites": [
                    f"project:{shared_project_id}",
                    f"tool:{shared_project_id}:backlog",
                    f"chat:{boris_chat_id}",
                ],
            },
        },
    )
    assert boris_save.status_code == 200
    kick_resp = await client.delete(
        f"/api/v1/projects/{shared_project_id}/members/{_other_id}",
        headers=_auth(owner_token),
    )
    assert kick_resp.status_code == 204
    boris_after = await client.get("/api/v1/users/me/preferences", headers=_auth(other_token))
    assert boris_after.status_code == 200
    assert boris_after.json()["navigation"]["favorites"] == [f"chat:{boris_chat_id}"]

    # Удалённый active_dialog_id очищается в GET /workspace и GET /projects/hub.
    dlg_resp = await client.post(
        f"/api/v1/projects/{shared_project_id}/dialogs",
        headers=_auth(owner_token),
        json={"module_type": "ikr", "title": "Временный диалог"},
    )
    assert dlg_resp.status_code == 201, dlg_resp.text
    dlg_id = str(dlg_resp.json()["id"])

    ws_save = await client.put(
        f"/api/v1/projects/{shared_project_id}/workspace",
        headers=_auth(owner_token),
        json={
            "expected_revision": 0,
            "state": {"active_dialog_id": dlg_id},
        },
    )
    assert ws_save.status_code == 200, ws_save.text

    async with session_factory() as session:
        await session.execute(delete(Dialog).where(Dialog.id == dlg_id))
        await session.commit()

    ws_after = await client.get(
        f"/api/v1/projects/{shared_project_id}/workspace",
        headers=_auth(owner_token),
    )
    assert ws_after.status_code == 200
    assert ws_after.json()["state"]["active_dialog_id"] is None

    hub_after = await client.get("/api/v1/projects/hub", headers=_auth(owner_token))
    assert hub_after.status_code == 200
    assert hub_after.json()["resume_target"]["active_dialog_id"] is None


async def test_sprint_actual_timestamps_and_project_timeline_milestones(
    client: AsyncClient,
) -> None:
    """Проверяет фактические даты спринтов, все ключевые вехи, 0 PII, автора != исполнителя."""
    owner_token, owner_id = await _register(client, "tl-owner@example.com", "Ольга")
    member_token, member_id = await _register(client, "tl-member@example.com", "Пётр")
    outsider_token, _outsider_id = await _register(client, "tl-out@example.com", "Посторонний")

    project_id = await _create_project(client, owner_token, "Хронология проекта")

    # 1. member_joined
    add_m = await client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=_auth(owner_token),
        json={"email": "tl-member@example.com"},
    )
    assert add_m.status_code == 201, add_m.text

    # 2. artifact_version_saved
    art_resp = await client.put(
        f"/api/v1/projects/{project_id}/artifacts/ikr",
        headers=_auth(owner_token),
        json={
            "expected_version": 0,
            "data": {"level_1_self_service": "Ускорить релизы команды в 2 раза"},
        },
    )
    assert art_resp.status_code == 200, art_resp.text

    # 3. backlog_item_created (назначен на Петра, с PII в названии для проверки редактирования)
    item_resp = await client.post(
        f"/api/v1/projects/{project_id}/backlog",
        headers=_auth(owner_token),
        json={
            "title": "Написать спеку и прислать на secret@example.org",
            "assignee_user_id": member_id,
            "estimate_hours": 4,
        },
    )
    assert item_resp.status_code == 201, item_resp.text
    item_id = str(item_resp.json()["id"])

    # 4. backlog_status_changed (меняет Ольга, а исполнитель Пётр — actor != assignee!)
    patch_item = await client.patch(
        f"/api/v1/projects/{project_id}/backlog/{item_id}",
        headers=_auth(owner_token),
        json={"expected_version": 1, "status": "done"},
    )
    assert patch_item.status_code == 200, patch_item.text

    # 5. sprint_started & sprint_completed (фактические даты отдельно от плановых start/end_date)
    sprint_resp = await client.post(
        f"/api/v1/projects/{project_id}/sprints",
        headers=_auth(owner_token),
        json={
            "title": "Спринт 1",
            "start_date": "2026-12-20",
            "end_date": "2026-12-30",
            "capacity_unit": "hours",
            "capacity_limit": 20,
            "backlog_item_ids": [item_id],
        },
    )
    assert sprint_resp.status_code == 201, sprint_resp.text
    sprint_data = sprint_resp.json()
    sprint_id = str(sprint_data["id"])
    assert sprint_data["started_at"] is None
    assert sprint_data["completed_at"] is None

    start_resp = await client.post(
        f"/api/v1/projects/{project_id}/sprints/{sprint_id}/start",
        headers=_auth(owner_token),
    )
    assert start_resp.status_code == 200, start_resp.text
    assert start_resp.json()["started_at"] is not None
    assert start_resp.json()["completed_at"] is None
    assert start_resp.json()["start_date"] == "2026-12-20"

    # 6. team_review_created
    rev_resp = await client.post(
        f"/api/v1/projects/{project_id}/team-reviews",
        headers=_auth(owner_token),
        json={
            "kind": "retro",
            "sprint_id": sprint_id,
            "summary": "Обсудили итоги первого спринта",
        },
    )
    assert rev_resp.status_code == 201, rev_resp.text

    complete_resp = await client.post(
        f"/api/v1/projects/{project_id}/sprints/{sprint_id}/complete",
        headers=_auth(owner_token),
    )
    assert complete_resp.status_code == 200, complete_resp.text
    assert complete_resp.json()["started_at"] is not None
    assert complete_resp.json()["completed_at"] is not None
    assert complete_resp.json()["end_date"] == "2026-12-30"

    # 7. draft_applied (через mock ИИ)
    dlg_resp = await client.post(
        f"/api/v1/projects/{project_id}/dialogs",
        headers=_auth(owner_token),
        json={"module_type": "ikr", "title": "Диалог ИКР"},
    )
    assert dlg_resp.status_code == 201
    dlg_id = str(dlg_resp.json()["id"])
    msg_resp = await client.post(
        f"/api/v1/projects/{project_id}/dialogs/{dlg_id}/messages",
        headers=_auth(owner_token),
        json={
            "client_message_id": "b4-timeline-msg-1",
            "mode": "ikr",
            "content": "Подготовь черновик ИКР",
        },
    )
    assert msg_resp.status_code == 200, msg_resp.text
    draft_obj = msg_resp.json()["assistant_message"]["draft"]
    assert draft_obj is not None, msg_resp.text
    apply_resp = await client.post(
        f"/api/v1/projects/{project_id}/drafts/{draft_obj['id']}/apply",
        headers=_auth(owner_token),
        json={},
    )
    assert apply_resp.status_code == 200, apply_resp.text

    # 8. project_archived & project_unarchived (идемпотентные повторы не плодят дубли)
    assert (
        await client.post(f"/api/v1/projects/{project_id}/archive", headers=_auth(owner_token))
    ).status_code == 200
    assert (
        await client.post(f"/api/v1/projects/{project_id}/archive", headers=_auth(owner_token))
    ).status_code == 200
    # Чтение таймлайна в архиве доступно участникам.
    archived_tl = await client.get(
        f"/api/v1/projects/{project_id}/timeline",
        headers=_auth(member_token),
    )
    assert archived_tl.status_code == 200
    assert (
        await client.post(f"/api/v1/projects/{project_id}/unarchive", headers=_auth(owner_token))
    ).status_code == 200
    assert (
        await client.post(f"/api/v1/projects/{project_id}/unarchive", headers=_auth(owner_token))
    ).status_code == 200

    # Чужой пользователь получает 404.
    outsider_tl = await client.get(
        f"/api/v1/projects/{project_id}/timeline",
        headers=_auth(outsider_token),
    )
    assert outsider_tl.status_code == 404

    # Некорректный курсор -> 422.
    bad_cursor = await client.get(
        f"/api/v1/projects/{project_id}/timeline?cursor=not-a-cursor",
        headers=_auth(owner_token),
    )
    assert bad_cursor.status_code == 422

    # Полный обход по keyset-курсору с limit=3.
    all_events: list[dict[str, object]] = []
    cursor: str | None = None
    while True:
        url = f"/api/v1/projects/{project_id}/timeline?limit=3"
        if cursor:
            url += f"&cursor={cursor}"
        page_resp = await client.get(url, headers=_auth(owner_token))
        assert page_resp.status_code == 200, page_resp.text
        page = page_resp.json()
        all_events.extend(page["items"])
        if not page["has_more"]:
            assert page["next_cursor"] is None
            break
        cursor = str(page["next_cursor"])

    event_types = [str(ev["event_type"]) for ev in all_events]
    assert "member_joined" in event_types
    assert "artifact_version_saved" in event_types
    assert "draft_applied" in event_types
    assert "backlog_item_created" in event_types
    assert "backlog_status_changed" in event_types
    assert "sprint_started" in event_types
    assert "sprint_completed" in event_types
    assert "team_review_created" in event_types
    assert event_types.count("project_archived") == 1
    assert event_types.count("project_unarchived") == 1

    # Проверяем, что автор смены статуса = Ольга (не Пётр), и email скрыт (0 PII).
    status_ev = next(ev for ev in all_events if ev["event_type"] == "backlog_status_changed")
    assert status_ev["actor_user_id"] == owner_id
    assert status_ev["actor_name"] == "Ольга"
    assert "secret@example.org" not in str(all_events)
    assert "tl-owner@example.com" not in str(all_events)
    assert "tl-member@example.com" not in str(all_events)

    # Фильтр по event_type.
    filtered = await client.get(
        f"/api/v1/projects/{project_id}/timeline?event_type=sprint_completed",
        headers=_auth(owner_token),
    )
    assert filtered.status_code == 200
    assert [ev["event_type"] for ev in filtered.json()["items"]] == ["sprint_completed"]


def test_dashboard_private_spa_route_headers(tmp_path: Path) -> None:
    """Проверяет раздачу приватного маршрута /dashboard через FastAPI mount_frontend_dist."""
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>GupkaMentor</body></html>", encoding="utf-8")
    (dist_dir / "landing.html").write_text(
        '<link rel="modulepreload" href="/assets/LandingPage.js">', encoding="utf-8"
    )

    spa_app = FastAPI()
    settings = Settings(jwt_secret="x" * 32, frontend_dist_dir=str(dist_dir))
    assert mount_frontend_dist(spa_app, settings) is True

    test_client = TestClient(spa_app)
    resp = test_client.get("/dashboard")
    assert resp.status_code == 200
    assert "GupkaMentor" in resp.text
    assert resp.headers.get("cache-control") == "no-cache"
    assert resp.headers.get("x-robots-tag") == "noindex, nofollow"
    assert "LandingPage.js" not in resp.text
    assert "LandingPage.js" in test_client.get("/").text
