"""Тесты фазы B1: жизненный цикл проектов, шаблоны, hub, пульс, задачи, FTS и agent_spec."""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import event, text

from app.config import Settings
from tests.conftest import ClientOpener


async def _register(client: AsyncClient, email: str, name: str) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "Password123!"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


async def _add_member(
    client: AsyncClient,
    owner_headers: dict[str, str],
    project_id: str,
    member_email: str,
) -> None:
    resp = await client.post(
        f"/api/v1/projects/{project_id}/members",
        headers=owner_headers,
        json={"email": member_email},
    )
    assert resp.status_code in (200, 201), resp.text


async def test_templates_and_project_creation(client: AsyncClient) -> None:
    headers, _uid = await _register(client, "tpl-owner@example.com", "Template Owner")

    tpl_resp = await client.get("/api/v1/projects/templates", headers=headers)
    assert tpl_resp.status_code == 200
    templates = tpl_resp.json()
    ids = {tpl["id"] for tpl in templates}
    assert ids == {"saas_b2b", "mobile_app", "edu_cohort", "internal_tool"}

    # Создаём проект из каждого шаблона.
    for tpl_id in sorted(ids):
        create_resp = await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": f"Проект {tpl_id}", "template_id": tpl_id},
        )
        assert create_resp.status_code == 201, create_resp.text
        proj = create_resp.json()
        assert proj["onboarding_completed"] is True
        assert proj["role"] == "owner"
        assert proj["member_count"] == 1
        assert proj["archived_at"] is None
        assert proj["backlog_version"] == 1

        ikr_resp = await client.get(f"/api/v1/projects/{proj['id']}/artifacts/ikr", headers=headers)
        assert ikr_resp.status_code == 200
        assert ikr_resp.json()["version"] == 1

        bl_resp = await client.get(f"/api/v1/projects/{proj['id']}/backlog", headers=headers)
        assert bl_resp.status_code == 200
        assert len(bl_resp.json()["items"]) >= 2

    # Неизвестный шаблон возвращает 422.
    bad_resp = await client.post(
        "/api/v1/projects",
        headers=headers,
        json={"title": "Bad", "template_id": "unknown_tpl"},
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_archive_readonly_permissions_and_scopes(client: AsyncClient) -> None:
    owner_h, _owner_id = await _register(client, "arc-owner@example.com", "Owner")
    member_h, member_id = await _register(client, "arc-member@example.com", "Member")

    proj_resp = await client.post(
        "/api/v1/projects",
        headers=owner_h,
        json={"title": "Archive Project", "description": "desc"},
    )
    assert proj_resp.status_code == 201
    pid = proj_resp.json()["id"]
    await _add_member(client, owner_h, pid, "arc-member@example.com")

    # Создаём приглашение до архивации, чтобы проверить отказ на join после архивации.
    inv_resp = await client.post(f"/api/v1/projects/{pid}/invite", headers=owner_h)
    assert inv_resp.status_code == 201
    invite_token = inv_resp.json()["token"]

    # Member не может архивировать проект.
    deny_resp = await client.post(f"/api/v1/projects/{pid}/archive", headers=member_h)
    assert deny_resp.status_code == 403

    # Owner архивирует проект.
    arc_resp = await client.post(f"/api/v1/projects/{pid}/archive", headers=owner_h)
    assert arc_resp.status_code == 200
    assert arc_resp.json()["archived_at"] is not None

    # По умолчанию GET /projects возвращает только active.
    active_list = (await client.get("/api/v1/projects", headers=owner_h)).json()
    assert active_list == []
    archived_list = (await client.get("/api/v1/projects?scope=archived", headers=owner_h)).json()
    assert [p["id"] for p in archived_list] == [pid]
    all_list = (await client.get("/api/v1/projects?scope=all", headers=owner_h)).json()
    assert [p["id"] for p in all_list] == [pid]

    # Все мутации в архивном проекте возвращают 409 PROJECT_ARCHIVED.
    mutations = [
        ("PATCH", f"/api/v1/projects/{pid}", {"title": "New"}, owner_h),
        ("PUT", f"/api/v1/projects/{pid}/onboarding", {"idea_summary": "x"}, owner_h),
        ("POST", f"/api/v1/projects/{pid}/open", None, owner_h),
        (
            "PUT",
            f"/api/v1/projects/{pid}/workspace",
            {"expected_revision": 0, "state": {"panels": []}},
            owner_h,
        ),
        (
            "PUT",
            f"/api/v1/projects/{pid}/artifacts/ikr",
            {"expected_version": 0, "data": {"level_1_self_service": "x"}},
            owner_h,
        ),
        (
            "POST",
            f"/api/v1/projects/{pid}/materials",
            {"title": "M", "kind": "note", "status": "conducted", "content": "text"},
            owner_h,
        ),
        (
            "POST",
            f"/api/v1/projects/{pid}/memory",
            {"kind": "fact", "content": "Some memory fact"},
            owner_h,
        ),
        ("POST", f"/api/v1/projects/{pid}/backlog", {"title": "Task"}, owner_h),
        ("POST", f"/api/v1/projects/{pid}/sprints", {"title": "S1"}, owner_h),
        ("POST", f"/api/v1/projects/{pid}/dialogs", {"title": "D1"}, owner_h),
        ("POST", f"/api/v1/projects/{pid}/invite", None, owner_h),
        ("DELETE", f"/api/v1/projects/{pid}/invite", None, owner_h),
        ("DELETE", f"/api/v1/projects/{pid}/members/{member_id}", None, owner_h),
    ]
    for method, url, body, hdrs in mutations:
        resp = await client.request(method, url, json=body, headers=hdrs)
        assert resp.status_code == 409, f"{method} {url} -> {resp.status_code} {resp.text}"
        assert resp.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # Вступление по старому приглашению в архивный проект также запрещено.
    stranger_h, _ = await _register(client, "stranger@example.com", "Stranger")
    join_resp = await client.post(
        "/api/v1/project-invites/join",
        headers=stranger_h,
        json={"token": invite_token},
    )
    assert join_resp.status_code == 409
    assert join_resp.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # Чтение и экспорт разрешены.
    assert (await client.get(f"/api/v1/projects/{pid}", headers=member_h)).status_code == 200
    exp = await client.get(f"/api/v1/projects/{pid}/export?format=agent_spec", headers=owner_h)
    assert exp.status_code == 200

    # Member не может восстановить из архива.
    assert (
        await client.post(f"/api/v1/projects/{pid}/unarchive", headers=member_h)
    ).status_code == 403

    # Owner восстанавливает проект.
    unarc = await client.post(f"/api/v1/projects/{pid}/unarchive", headers=owner_h)
    assert unarc.status_code == 200
    assert unarc.json()["archived_at"] is None


async def test_separate_active_and_archived_quotas(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    settings = test_settings_factory(
        db_name="quotas_b1.sqlite",
        max_projects_per_user=1,
        max_archived_projects_per_user=1,
    )
    async with app_client_factory(settings=settings) as (_app, client):
        h, _ = await _register(client, "quota@example.com", "Quota User")

        p1 = (await client.post("/api/v1/projects", headers=h, json={"title": "P1"})).json()["id"]
        # Активная квота = 1 исчерпана.
        r2 = await client.post("/api/v1/projects", headers=h, json={"title": "P2"})
        assert r2.status_code == 409
        assert r2.json()["error"]["code"] == "QUOTA_EXCEEDED"

        # Архивируем P1 — теперь активных 0, можно создать P2.
        assert (await client.post(f"/api/v1/projects/{p1}/archive", headers=h)).status_code == 200
        p2_resp = await client.post("/api/v1/projects", headers=h, json={"title": "P2"})
        assert p2_resp.status_code == 201
        p2 = p2_resp.json()["id"]

        # Восстановление P1 упирается в лимит активных.
        unarc_fail = await client.post(f"/api/v1/projects/{p1}/unarchive", headers=h)
        assert unarc_fail.status_code == 409
        assert unarc_fail.json()["error"]["details"]["resource"] == "projects"

        # Архивация P2 упирается в отдельный лимит архивных (= 1).
        arc_fail = await client.post(f"/api/v1/projects/{p2}/archive", headers=h)
        assert arc_fail.status_code == 409
        assert arc_fail.json()["error"]["details"]["resource"] == "archived_projects"


async def test_duplicate_delete_and_fts_cleanup(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    settings = test_settings_factory(db_name="dup_del_b1.sqlite")
    async with app_client_factory(settings=settings) as (test_app, client):
        owner_h, owner_id = await _register(client, "dup-owner@example.com", "Dup Owner")
        member_h, member_id = await _register(client, "dup-mem@example.com", "Dup Member")

        p_resp = await client.post(
            "/api/v1/projects",
            headers=owner_h,
            json={"title": "Origin Project", "description": "Source desc"},
        )
        pid = p_resp.json()["id"]
        await _add_member(client, owner_h, pid, "dup-mem@example.com")

        # Добавляем артефакт (2 версии), материал (индексируется в materials_fts), задачу, память.
        await client.put(
            f"/api/v1/projects/{pid}/artifacts/ikr",
            headers=owner_h,
            json={"expected_version": 0, "data": {"level_1_self_service": "v1"}},
        )
        await client.put(
            f"/api/v1/projects/{pid}/artifacts/ikr",
            headers=owner_h,
            json={"expected_version": 1, "data": {"level_1_self_service": "v2"}},
        )
        await client.post(
            f"/api/v1/projects/{pid}/materials",
            headers=owner_h,
            json={
                "title": "Interview",
                "kind": "interview",
                "status": "conducted",
                "content": "УникальныйТокенДляFTS",
            },
        )
        await client.post(
            f"/api/v1/projects/{pid}/memory",
            headers=owner_h,
            json={"kind": "decision", "content": "Не копировать память"},
        )
        await client.post(
            f"/api/v1/projects/{pid}/backlog",
            headers=owner_h,
            json={
                "title": "Assigned Done Task",
                "status": "done",
                "assignee_user_id": member_id,
                "result_url": "https://example.com/result",
                "acceptance_criteria": ["Check 1"],
            },
        )
        await client.post(
            f"/api/v1/projects/{pid}/sprints",
            headers=owner_h,
            json={"title": "Sprint 1"},
        )

        # Копирование из архива разрешено и доступно member как новому owner.
        assert (
            await client.post(f"/api/v1/projects/{pid}/archive", headers=owner_h)
        ).status_code == 200
        dup_resp = await client.post(
            f"/api/v1/projects/{pid}/duplicate",
            headers=member_h,
            json={"title": "Cloned Project"},
        )
        assert dup_resp.status_code == 201, dup_resp.text
        dup = dup_resp.json()
        dup_id = dup["id"]
        assert dup["role"] == "owner"
        assert dup["member_count"] == 1
        assert dup["archived_at"] is None

        dup_ikr = (
            await client.get(f"/api/v1/projects/{dup_id}/artifacts/ikr", headers=member_h)
        ).json()
        assert dup_ikr["version"] == 1
        assert dup_ikr["data"]["level_1_self_service"] == "v2"

        dup_bl = (await client.get(f"/api/v1/projects/{dup_id}/backlog", headers=member_h)).json()
        assert len(dup_bl["items"]) == 1
        assert dup_bl["items"][0]["status"] == "todo"
        assert dup_bl["items"][0]["assignee_user_id"] is None
        assert dup_bl["items"][0]["result_url"] is None

        assert (
            await client.get(f"/api/v1/projects/{dup_id}/materials", headers=member_h)
        ).json() == []
        assert (
            await client.get(f"/api/v1/projects/{dup_id}/memory", headers=member_h)
        ).json() == []
        assert (
            await client.get(f"/api/v1/projects/{dup_id}/sprints", headers=member_h)
        ).json() == []

        # Удаление требует владельца и точного совпадения названия.
        assert (
            await client.request(
                "DELETE",
                f"/api/v1/projects/{pid}",
                headers=member_h,
                json={"confirm_title": "Origin Project"},
            )
        ).status_code == 403
        assert (
            await client.request(
                "DELETE",
                f"/api/v1/projects/{pid}",
                headers=owner_h,
                json={"confirm_title": "Wrong Title"},
            )
        ).status_code == 400

        del_ok = await client.request(
            "DELETE",
            f"/api/v1/projects/{pid}",
            headers=owner_h,
            json={"confirm_title": "Origin Project"},
        )
        assert del_ok.status_code == 204

        # Проверяем, что в standalone materials_fts не осталось сирот.
        async with test_app.state.session_factory() as session:
            fts_left = await session.scalar(
                text("SELECT count(*) FROM materials_fts WHERE project_id = :pid"),
                {"pid": pid},
            )
            assert fts_left == 0

        # Проверяем очистку materials_fts при erase_account для соло-проекта.
        solo_h, _solo_id = await _register(client, "solo-del@example.com", "Solo Del")
        solo_pid = (
            await client.post("/api/v1/projects", headers=solo_h, json={"title": "Solo FTS"})
        ).json()["id"]
        await client.post(
            f"/api/v1/projects/{solo_pid}/materials",
            headers=solo_h,
            json={"title": "Note", "kind": "note", "status": "conducted", "content": "СекретFTS"},
        )
        del_acc = await client.request(
            "DELETE",
            "/api/v1/auth/me",
            headers=solo_h,
            json={"current_password": "Password123!"},
        )
        assert del_acc.status_code == 204
        async with test_app.state.session_factory() as session:
            solo_fts_left = await session.scalar(
                text("SELECT count(*) FROM materials_fts WHERE project_id = :pid"),
                {"pid": solo_pid},
            )
            assert solo_fts_left == 0
        assert owner_id != member_id


async def test_hub_resume_target_no_n_plus_1_and_pulse(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    settings = test_settings_factory(db_name="hub_pulse_b1.sqlite")
    async with app_client_factory(settings=settings) as (test_app, client):
        h, uid = await _register(client, "hub@example.com", "Hub User")

        # Без проектов resume_target == null.
        empty_hub = (await client.get("/api/v1/projects/hub", headers=h)).json()
        assert empty_hub["projects"] == []
        assert empty_hub["resume_target"] is None
        assert len(empty_hub["activity_weeks"]) == 8

        pids: list[str] = []
        for idx in range(3):
            p = (
                await client.post("/api/v1/projects", headers=h, json={"title": f"Hub {idx}"})
            ).json()
            pids.append(p["id"])

        # До явного открытия — recent_fallback и last_opened_at == null.
        fb_hub = (await client.get("/api/v1/projects/hub", headers=h)).json()
        assert fb_hub["resume_target"]["source"] == "recent_fallback"
        assert fb_hub["resume_target"]["last_opened_at"] is None

        # Явно открываем первый проект и сохраняем workspace.
        assert (await client.post(f"/api/v1/projects/{pids[0]}/open", headers=h)).status_code == 200
        dlgs = (await client.get(f"/api/v1/projects/{pids[0]}/dialogs", headers=h)).json()
        ws_resp = await client.put(
            f"/api/v1/projects/{pids[0]}/workspace",
            headers=h,
            json={
                "expected_revision": 0,
                "state": {
                    "panels": [
                        {
                            "id": "main",
                            "width_ratio": 1.0,
                            "active_tab_id": "tab-backlog",
                            "tabs": [
                                {"id": "tab-backlog", "kind": "tool", "module_key": "backlog"}
                            ],
                        }
                    ],
                    "active_panel_id": "main",
                    "active_dialog_id": dlgs[0]["id"],
                },
            },
        )
        assert ws_resp.status_code == 200

        # Добавляем 25 задач в бэклог -> action_items ограничены 20.
        for i in range(25):
            await client.post(
                f"/api/v1/projects/{pids[0]}/backlog",
                headers=h,
                json={
                    "title": f"Task {i}",
                    "assignee_user_id": uid,
                    "executor": "agent" if i < 2 else "human",
                    "acceptance_criteria": ["AC"] if i < 2 else [],
                },
            )

        # Замеряем число SQL-запросов для GET /projects/hub на 3 проектах.
        sql_count_3 = await _count_sql(test_app, client, "/api/v1/projects/hub", h)
        hub_data = (await client.get("/api/v1/projects/hub", headers=h)).json()
        assert hub_data["resume_target"]["source"] == "last_opened"
        assert hub_data["resume_target"]["project_id"] == pids[0]
        assert hub_data["resume_target"]["active_module_key"] == "backlog"
        assert hub_data["resume_target"]["active_dialog_id"] == dlgs[0]["id"]
        assert len(hub_data["action_items"]) == 20

        # Добавляем ещё 3 проекта и убеждаемся, что число SQL не растёт.
        for idx in range(3, 6):
            await client.post("/api/v1/projects", headers=h, json={"title": f"Hub {idx}"})
        sql_count_6 = await _count_sql(test_app, client, "/api/v1/projects/hub", h)
        assert sql_count_6 == sql_count_3

        # Пульс проекта.
        pulse = (await client.get(f"/api/v1/projects/{pids[0]}/pulse", headers=h)).json()
        assert pulse["project_id"] == pids[0]
        assert pulse["is_solo"] is True
        assert pulse["agent_ready_tasks_count"] == 2
        assert pulse["total_open_tasks_count"] == 25


async def _count_sql(
    test_app: FastAPI,
    client: AsyncClient,
    url: str,
    headers: dict[str, str],
) -> int:
    count = 0

    def _listener(*_args: Any) -> None:
        nonlocal count
        count += 1

    sync_engine = test_app.state.engine.sync_engine
    event.listen(sync_engine, "before_cursor_execute", _listener)
    try:
        resp = await client.get(url, headers=headers)
        assert resp.status_code == 200
    finally:
        event.remove(sync_engine, "before_cursor_execute", _listener)
    return count


async def test_user_tasks_dedup_priority_and_agent_spec(client: AsyncClient) -> None:
    h, uid = await _register(client, "tasks@example.com", "Tasks User")
    p_active = (
        await client.post("/api/v1/projects", headers=h, json={"title": "Alpha App"})
    ).json()["id"]
    p_arch = (await client.post("/api/v1/projects", headers=h, json={"title": "Old App"})).json()[
        "id"
    ]

    # Задача в архивном проекте не должна появляться в /users/me/tasks.
    await client.post(
        f"/api/v1/projects/{p_arch}/backlog",
        headers=h,
        json={"title": "Archived Task", "assignee_user_id": uid},
    )
    assert (await client.post(f"/api/v1/projects/{p_arch}/archive", headers=h)).status_code == 200

    # Создаём задачу, добавляем её в 2 спринта (active и draft) -> не дублируется, берётся active.
    item = (
        await client.post(
            f"/api/v1/projects/{p_active}/backlog",
            headers=h,
            json={
                "title": "Build API <script>",
                "priority": "high",
                "executor": "agent",
                "assignee_user_id": uid,
                "acceptance_criteria": ["Contact user@example.com handled"],
            },
        )
    ).json()
    s1 = (
        await client.post(
            f"/api/v1/projects/{p_active}/sprints",
            headers=h,
            json={
                "title": "Sprint Active",
                "end_date": "2026-12-31",
                "capacity_unit": "hours",
                "capacity_limit": 20,
                "backlog_item_ids": [item["id"]],
            },
        )
    ).json()
    assert (
        await client.post(
            f"/api/v1/projects/{p_active}/sprints/{s1['id']}/start",
            headers=h,
            json={"expected_version": s1["version"]},
        )
    ).status_code == 200
    await client.post(
        f"/api/v1/projects/{p_active}/sprints",
        headers=h,
        json={"title": "Sprint Draft", "backlog_item_ids": [item["id"]]},
    )

    tasks_resp = await client.get("/api/v1/users/me/tasks?priority=high&limit=10", headers=h)
    assert tasks_resp.status_code == 200, tasks_resp.text
    tasks_data = tasks_resp.json()
    assert tasks_data["total"] == 1
    assert len(tasks_data["items"]) == 1
    row = tasks_data["items"][0]
    assert row["id"] == item["id"]
    assert row["sprint_id"] == s1["id"]
    assert row["sprint_status"] == "active"
    assert row["sprint_end_date"] == "2026-12-31"
    assert "due_date" not in row

    # PATCH с устаревшей версией даёт 409.
    stale_patch = await client.patch(
        f"/api/v1/projects/{p_active}/backlog/{item['id']}",
        headers=h,
        json={"expected_version": 99, "status": "done"},
    )
    assert stale_patch.status_code == 409

    # Экспорт agent_spec: имя файла, экранирование HTML и маскировка PII.
    spec_resp = await client.get(
        f"/api/v1/projects/{p_active}/export?format=agent_spec",
        headers=h,
    )
    assert spec_resp.status_code == 200
    assert 'alpha-app-agent-spec.md"' in spec_resp.headers["content-disposition"]
    body = spec_resp.text
    assert "<script>" not in body
    assert "&lt;script&gt;" in body
    assert "user@example.com" not in body
    assert "# Agent Spec" in body
