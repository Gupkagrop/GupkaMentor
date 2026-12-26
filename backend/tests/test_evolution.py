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
