"""Проверки доступа, упоминаний и аналитики."""

from tests.test_members_workspace import _auth, _register


async def test_discussion_access(app_client_factory, test_settings_factory):
    async with app_client_factory(
        settings=test_settings_factory(db_name="discussion.sqlite", rate_limit_enabled=False)
    ) as (app, c):
        a, aid = await _register(c, "Автор", "creator@example.com")
        b, bid = await _register(c, "Коллега", "reader@example.com")
        p = (await c.post("/api/v1/projects", headers=_auth(a), json={"title": "Проект"})).json()[
            "id"
        ]
        base = f"/api/v1/projects/{p}"
        url = base + "/discussion"
        payload = {"text": "Давайте проверим", "target": "ikr", "mention": bid}
        assert (await c.get(url, headers=_auth(b))).status_code in (403, 404)
        assert (await c.post(url, headers=_auth(a), json=payload)).status_code == 422
        assert (
            await c.post(base + "/members", headers=_auth(a), json={"email": "reader@example.com"})
        ).status_code == 201
        assert (await c.post(url, headers=_auth(a), json=payload)).status_code == 201
        assert (await c.get(url, headers=_auth(b))).json()["items"][0]["mention"] == bid
        assert (
            await c.post(url, headers=_auth(b), json={**payload, "text": "   "})
        ).status_code == 422
        notices = (await c.get("/api/v1/notifications/feed", headers=_auth(b))).json()["items"]
        assert any(n["event_type"] == "mention" for n in notices)
        assert payload["text"] not in str(notices)
        wrong_task = await c.post(url, headers=_auth(b), json={**payload, "target": "task:missing"})
        assert wrong_task.status_code == 422
        assert (await c.delete(base + "/members/" + bid, headers=_auth(a))).status_code == 204
        assert (await c.get(url, headers=_auth(b))).status_code in (403, 404)
        report = "/api/v1/admin/insights"
        assert (await c.get(report, headers=_auth(a))).status_code == 403
        app.state.settings.admin_user_ids = aid
        response = await c.get(report, headers=_auth(a))
        assert response.status_code == 200, response.text
        assert response.json()["accounts"] == 2
        assert payload["text"] not in response.text


async def test_discussion_threads_and_subscriptions(app_client_factory, test_settings_factory):
    async with app_client_factory(
        settings=test_settings_factory(db_name="threads.sqlite", rate_limit_enabled=False)
    ) as (_, c):
        a, aid = await _register(c, "Автор", "author@example.com")
        b, bid = await _register(c, "Второй", "second@example.com")
        d, did = await _register(c, "Третий", "third@example.com")
        p = (await c.post("/api/v1/projects", headers=_auth(a), json={"title": "Проект"})).json()[
            "id"
        ]
        base = f"/api/v1/projects/{p}"
        for email in ("second@example.com", "third@example.com"):
            assert (
                await c.post(base + "/members", headers=_auth(a), json={"email": email})
            ).status_code == 201
        url = base + "/discussion"
        assert (
            await c.put(
                url + "/subscription", headers=_auth(b), json={"target": "ikr", "subscribed": True}
            )
        ).status_code == 200
        posted = await c.post(
            url, headers=_auth(a), json={"text": "Вопрос", "target": "ikr", "mentions": [bid, did]}
        )
        assert posted.status_code == 201, posted.text
        note = posted.json()
        assert set(note["mentions"]) == {bid, did}
        feed = (await c.get(url, headers=_auth(b))).json()
        assert feed["unread"]["ikr"] == 1
        assert feed["subscriptions"] == ["ikr"]
        reply = await c.post(
            url, headers=_auth(b), json={"text": "Ответ", "target": "ikr", "parent_id": note["id"]}
        )
        assert reply.status_code == 201
        key = "a58958be-c303-44cb-b66e-ef81e8e4e6d6"
        payload = {"text": "Повтор", "target": "canvas", "client_message_id": key}
        first = await c.post(url, headers=_auth(b), json=payload)
        retry = await c.post(url, headers=_auth(b), json=payload)
        assert first.status_code == retry.status_code == 201
        assert first.json()["id"] == retry.json()["id"]
        changed = await c.post(url, headers=_auth(b), json={**payload, "text": "Изменено"})
        assert changed.status_code == 409
        assert reply.json()["parent_id"] == note["id"]
        assert (
            await c.post(
                url,
                headers=_auth(b),
                json={"text": "Ответ", "target": "canvas", "parent_id": note["id"]},
            )
        ).status_code == 422
        assert (
            await c.patch(url + "/" + note["id"], headers=_auth(b), json={"text": "Чужая правка"})
        ).status_code == 403
        edited = await c.patch(
            url + "/" + note["id"], headers=_auth(a), json={"text": "Исправлено"}
        )
        assert edited.status_code == 200 and edited.json()["updated_at"]
        assert (
            await c.put(url + "/read", headers=_auth(b), json={"target": "ikr"})
        ).status_code == 200
        assert (await c.get(url, headers=_auth(b))).json()["unread"].get("ikr", 0) == 0
        assert (await c.delete(base + "/members/" + bid, headers=_auth(a))).status_code == 204
        assert (await c.get(url, headers=_auth(b))).status_code == 404


async def test_subscribed_section_changes_transaction_and_membership(
    app_client_factory, test_settings_factory
):
    from sqlalchemy import func, select

    from app.services.timeline import record_project_event
    from app.storage.database import begin_immediate
    from app.storage.models import UserNotification

    async with app_client_factory(
        settings=test_settings_factory(db_name="section.sqlite", rate_limit_enabled=False)
    ) as (app, c):
        a, aid = await _register(c, "Владелец", "section-owner@example.com")
        b, bid = await _register(c, "Читатель", "section-reader@example.com")
        project = (
            await c.post("/api/v1/projects", headers=_auth(a), json={"title": "Команда"})
        ).json()["id"]
        base = f"/api/v1/projects/{project}"
        await c.post(
            base + "/members", headers=_auth(a), json={"email": "section-reader@example.com"}
        )
        await c.put(
            base + "/discussion/subscription",
            headers=_auth(b),
            json={"target": "ikr", "subscribed": True},
        )
        async with begin_immediate(app.state.session_factory) as session:
            record_project_event(
                session,
                project_id=project,
                event_type="artifact_version_saved",
                actor_user_id=aid,
                meta={"module_type": "ikr"},
            )
        async with app.state.session_factory() as session:
            count = await session.scalar(
                select(func.count(UserNotification.id)).where(
                    UserNotification.user_id == bid,
                    UserNotification.event_type == "section_changed",
                )
            )
            assert count == 1
        await c.delete(base + "/members/" + bid, headers=_auth(a))
        async with begin_immediate(app.state.session_factory) as session:
            record_project_event(
                session,
                project_id=project,
                event_type="artifact_version_saved",
                actor_user_id=aid,
                meta={"module_type": "ikr"},
            )
        async with app.state.session_factory() as session:
            count = await session.scalar(
                select(func.count(UserNotification.id)).where(
                    UserNotification.user_id == bid,
                    UserNotification.event_type == "section_changed",
                )
            )
            assert count == 1
