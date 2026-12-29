"""Тесты Фазы 3: свободный личный ИИ-чат (/api/v1/chat), изоляция, контекст проекта и SSE."""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete

from app.core.frontend_serving import PRIVATE_SPA_RE
from app.storage.models import ProjectMember


def _parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Разбирает text/event-stream в список пар (event, json_data)."""
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        if not lines:
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in lines:
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


async def _register(
    client: AsyncClient, email: str, name: str = "Тестер"
) -> tuple[dict[str, str], str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "StrongPassword123!"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


@pytest.mark.asyncio
async def test_chat_crud_autoname_isolation_and_idempotency(client: AsyncClient) -> None:
    """Проверяет CRUD, автозаголовок, пагинацию, изоляцию пользователей и идемпотентность."""
    headers_a, _ = await _register(client, "chat_user_a@example.com", "Алиса")
    headers_b, _ = await _register(client, "chat_user_b@example.com", "Боб")

    first = await client.post(
        "/api/v1/chat/threads/first-message",
        headers=headers_a,
        json={
            "content": "Помоги составить план запуска продукта на две недели",
            "client_message_id": "idem-1",
        },
    )
    assert first.status_code == 200, first.text
    payload = first.json()
    thread_id = payload["thread"]["id"]
    assert "Помоги составить план запуска" in payload["thread"]["title"]
    assert payload["thread"]["message_count"] == 2
    assert payload["assistant_message"]["role"] == "assistant"
    assert "### Ответ по свободному запросу" in payload["assistant_message"]["content"]

    # Страницы сохраняют полный счётчик и стабильный порядок сообщений.
    recent = await client.get(f"/api/v1/chat/threads/{thread_id}?limit=1", headers=headers_a)
    assert recent.status_code == 200
    assert recent.json()["thread"]["message_count"] == 2
    assert recent.json()["messages"][0]["id"] == payload["assistant_message"]["id"]
    previous = await client.get(
        f"/api/v1/chat/threads/{thread_id}",
        params={"limit": 1, "before": payload["assistant_message"]["id"]},
        headers=headers_a,
    )
    assert previous.status_code == 200
    assert previous.json()["messages"][0]["id"] == payload["user_message"]["id"]
    invalid = await client.get(
        f"/api/v1/chat/threads/{thread_id}", params={"before": "missing"}, headers=headers_a
    )
    assert invalid.status_code == 404

    found = await client.get(
        f"/api/v1/chat/threads/{thread_id}", params={"q": "ПОМОГИ"}, headers=headers_a
    )
    assert found.status_code == 200
    assert payload["user_message"]["id"] in [message["id"] for message in found.json()["messages"]]
    assert all("помоги" in message["content"].casefold() for message in found.json()["messages"])
    forbidden = await client.get(
        f"/api/v1/chat/threads/{thread_id}", params={"q": "ПОМОГИ"}, headers=headers_b
    )
    assert forbidden.status_code == 404

    branch_url = f"/api/v1/chat/threads/{thread_id}/branches/{payload['user_message']['id']}"
    assert (await client.post(branch_url, headers=headers_b)).status_code == 404
    created = await client.post(branch_url, headers=headers_a)
    assert created.status_code == 201
    branch_id = created.json()["id"]
    assert branch_id != thread_id
    assert (
        await client.get(f"/api/v1/chat/threads/{branch_id}", headers=headers_b)
    ).status_code == 404
    related = await client.get(f"/api/v1/chat/threads/{branch_id}/branches", headers=headers_a)
    assert related.status_code == 200
    assert {item["id"] for item in related.json()} == {thread_id, branch_id}
    assert (
        await client.get(f"/api/v1/chat/threads/{branch_id}/branches", headers=headers_b)
    ).status_code == 404

    # Повтор с тем же client_message_id возвращает ту же пару сообщений без дублей.
    replay = await client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        headers=headers_a,
        json={
            "content": "Помоги составить план запуска продукта на две недели",
            "client_message_id": "idem-1",
        },
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["assistant_message"]["id"] == payload["assistant_message"]["id"]
    newer = await client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        headers=headers_a,
        json={"content": "Оцени идею сервиса для поиска попутчиков", "client_message_id": "idem-2"},
    )
    assert newer.status_code == 200
    limited = await client.get(
        f"/api/v1/chat/threads/{thread_id}",
        params={"q": "СОСТАВИТЬ ПЛАН ЗАПУСКА", "limit": 1},
        headers=headers_a,
    )
    assert limited.status_code == 200
    assert [message["id"] for message in limited.json()["messages"]] == [
        payload["assistant_message"]["id"]
    ]
    pins = await client.get(
        f"/api/v1/chat/threads/{thread_id}",
        params=[("ids", payload["user_message"]["id"]), ("ids", "missing")],
        headers=headers_a,
    )
    assert pins.status_code == 200
    assert [message["id"] for message in pins.json()["messages"]] == [payload["user_message"]["id"]]

    # Изоляция: Боб не видит тред Алисы и не может его читать, менять или удалять.
    b_list = await client.get("/api/v1/chat/threads", headers=headers_b)
    assert b_list.status_code == 200
    assert b_list.json() == []
    assert (
        await client.get(f"/api/v1/chat/threads/{thread_id}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/chat/threads/{thread_id}",
            headers=headers_b,
            json={"title": "Чужой"},
        )
    ).status_code == 404

    # Алиса обновляет заголовок и system_prompt, проверяет пагинацию и идемпотентное удаление.
    patched = await client.patch(
        f"/api/v1/chat/threads/{thread_id}",
        headers=headers_a,
        json={"title": "План запуска", "system_prompt": "Отвечай таблицей"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "План запуска"
    assert patched.json()["system_prompt"] == "Отвечай таблицей"

    paged = await client.get("/api/v1/chat/threads?limit=1&offset=0", headers=headers_a)
    assert paged.status_code == 200
    assert len(paged.json()) == 1

    del_resp = await client.delete(f"/api/v1/chat/threads/{thread_id}", headers=headers_a)
    assert del_resp.status_code == 204
    del_again = await client.delete(f"/api/v1/chat/threads/{thread_id}", headers=headers_a)
    assert del_again.status_code == 204


@pytest.mark.asyncio
async def test_chat_linked_project_context_and_revoked_access(
    client: AsyncClient,
    app: Any,
) -> None:
    """Проверяет read-only контекст проекта и безопасное поведение при отзыве доступа."""
    headers_owner, _ = await _register(client, "chat_owner@example.com", "Владелец")
    headers_member, member_id = await _register(client, "chat_member@example.com", "Участник")

    proj = await client.post(
        "/api/v1/projects",
        headers=headers_owner,
        json={"title": "Демо проект чата", "description": "Проверка read-only контекста"},
    )
    assert proj.status_code == 201, proj.text
    project_id = proj.json()["id"]

    # Добавляем второго пользователя в проект через приглашение.
    inv = await client.post(f"/api/v1/projects/{project_id}/invite", headers=headers_owner)
    assert inv.status_code == 201, inv.text
    token = inv.json()["token"]
    accept = await client.post(
        "/api/v1/project-invites/join", headers=headers_member, json={"token": token}
    )
    assert accept.status_code == 200, accept.text

    created = await client.post(
        "/api/v1/chat/threads",
        headers=headers_member,
        json={"linked_project_id": project_id, "title": "Обсуждение проекта"},
    )
    assert created.status_code == 201, created.text
    thread_id = created.json()["id"]
    assert created.json()["linked_project_title"] == "Демо проект чата"
    assert created.json()["project_access_lost"] is False

    msg_with_ctx = await client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        headers=headers_member,
        json={"content": "Что важно по проекту?"},
    )
    assert msg_with_ctx.status_code == 200, msg_with_ctx.text
    assert msg_with_ctx.json()["project_access_lost"] is False
    assert "read-only" in msg_with_ctx.json()["assistant_message"]["content"]

    # Отзываем членство в проекте напрямую в БД.
    async with app.state.session_factory() as session:
        await session.execute(
            delete(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == member_id,
            )
        )
        await session.commit()

    after_revoke = await client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        headers=headers_member,
        json={"content": "Продолжим обсуждение"},
    )
    assert after_revoke.status_code == 200, after_revoke.text
    assert after_revoke.json()["project_access_lost"] is True
    assert after_revoke.json()["thread"]["project_access_lost"] is True
    assert "read-only" not in after_revoke.json()["assistant_message"]["content"]


@pytest.mark.asyncio
async def test_chat_extract_pii_redaction_and_sse_stream(client: AsyncClient) -> None:
    """Проверяет /extract с маскированием PII и SSE-стриминг с вложениями."""
    headers, _ = await _register(client, "chat_sse@example.com", "Стример")

    sample_md = "Заметка клиента: почта secret@example.com, телефон +7 999 123-45-67."
    extract = await client.post(
        "/api/v1/chat/extract",
        headers=headers,
        files={"file": ("notes.md", sample_md.encode("utf-8"), "text/markdown")},
    )
    assert extract.status_code == 200, extract.text
    ext_data = extract.json()
    assert ext_data["source_format"] == "md"
    assert ext_data["pii_detected"] is True
    assert ext_data["pii_redacted"] is True
    assert "secret@example.com" not in ext_data["content"]
    assert "[REDACTED_EMAIL]" in ext_data["content"]

    stream_resp = await client.post(
        "/api/v1/chat/threads/first-message/stream",
        headers=headers,
        json={
            "content": "Сделай краткую сводку по заметке",
            "attachments": [
                {
                    "filename": ext_data["filename"],
                    "source_format": ext_data["source_format"],
                    "content": ext_data["content"],
                    "truncated": ext_data["truncated"],
                    "pii_redacted": ext_data["pii_redacted"],
                }
            ],
        },
    )
    assert stream_resp.status_code == 200, stream_resp.text
    assert "text/event-stream" in stream_resp.headers.get("content-type", "")
    events = _parse_sse_events(stream_resp.text)
    event_names = [name for name, _ in events]
    assert "status" in event_names
    assert event_names[-1] == "done"
    done_payload = events[-1][1]
    assert "прикреплённые файлы" in done_payload["assistant_message"]["content"]
    assert done_payload["user_message"]["attachments_meta"][0]["filename"] == "notes.md"
    assert done_payload["user_message"]["attachments_meta"][0]["pii_redacted"] is True


def test_private_spa_regex_matches_chat_routes() -> None:
    """Проверяет, что FastAPI SPA fallback обслуживает /chat и /chat/:threadId."""
    assert PRIVATE_SPA_RE.fullmatch("/chat")
    assert PRIVATE_SPA_RE.fullmatch("/chat/")
    assert PRIVATE_SPA_RE.fullmatch("/chat/thread-123")
    assert PRIVATE_SPA_RE.fullmatch("/chat/thread-123/")


@pytest.mark.asyncio
async def test_first_message_failure_rolls_back_empty_thread(client: AsyncClient) -> None:
    """Ошибка первого хода (#refuse) возвращает 422 LLM_REFUSED и не оставляет пустой тред."""
    headers, _ = await _register(client, "chat_rollback@example.com", "Откат")

    refused = await client.post(
        "/api/v1/chat/threads/first-message",
        headers=headers,
        json={"content": "Проверка отказа #refuse"},
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["error"]["code"] == "LLM_REFUSED"

    listed = await client.get("/api/v1/chat/threads", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json() == []
