"""Проверка добровольных писем и приватности получателей."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock

from app.services.email_digest import process_digests
from app.storage.models import User, utc_now
from tests.test_members_workspace import _auth, _register


async def test_digest_opt_in_and_verified_email(
    app_client_factory, test_settings_factory, monkeypatch
):
    settings = test_settings_factory(db_name="email_digest.sqlite", rate_limit_enabled=False)
    import httpx

    send = AsyncMock(side_effect=[httpx.ConnectError("Временно недоступно"), None, None])
    monkeypatch.setattr("app.services.email_digest.send_digest", send)
    async with app_client_factory(settings=settings) as (app, client):
        owner, owner_id = await _register(client, "Автор", "owner-digest@example.com")
        reader, reader_id = await _register(client, "Участник", "reader-digest@example.com")
        project = (
            await client.post("/api/v1/projects", headers=_auth(owner), json={"title": "Команда"})
        ).json()["id"]
        base = f"/api/v1/projects/{project}"
        await client.post(
            base + "/members", headers=_auth(owner), json={"email": "reader-digest@example.com"}
        )
        path = "/api/v1/notifications/email-settings"
        assert (await client.get(path, headers=_auth(reader))).json() == {
            "daily_events": False,
            "weekly_digest": False,
        }
        assert (
            await client.put(
                path, headers=_auth(reader), json={"daily_events": True, "weekly_digest": True}
            )
        ).status_code == 200
        note = await client.post(
            base + "/discussion",
            headers=_auth(owner),
            json={"target": "ikr", "text": "секрет", "mention": reader_id},
        )
        assert note.status_code == 201
        async with app.state.session_factory() as session:
            now = datetime.now(UTC)
            if now.weekday() != 0:
                now = now.replace(hour=23, minute=59)  # проверяем дневную рассылку в любой день
            sent, failed = await process_digests(session, settings, now)
            assert (sent, failed) == (0, 0)  # почта не подтверждена
            user = await session.get(User, reader_id)
            assert user is not None
            user.email_verified_at = utc_now()
            await session.commit()
            sent, failed = await process_digests(session, settings, now)
            assert sent >= 1 and failed == 0
            assert send.await_count == sent + 1
            assert send.await_args_list[0] == send.await_args_list[1]
            assert all("секрет" not in str(call) for call in send.call_args_list)
            assert (await process_digests(session, settings, now)) == (0, 0)
        assert (
            await client.put(
                path, headers=_auth(reader), json={"daily_events": False, "weekly_digest": False}
            )
        ).status_code == 200
