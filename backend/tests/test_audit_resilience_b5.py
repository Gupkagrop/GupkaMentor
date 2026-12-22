"""Комплексные тесты фазы B5: безопасность, RBAC, PII/логи, импорт/экспорт и устойчивость ИИ."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import uuid
import zipfile
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest
from fastapi import FastAPI, Request
from httpx import AsyncClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import func, select

from app.config import Settings
from app.core.logging import SecretRedactingFilter
from app.llm.base import (
    BeforePhysicalSendHook,
    ChatCompletionRequest,
    ChatCompletionResponse,
    OnCompletionsHttpHook,
    TokenUsage,
)
from app.storage.models import AgentRun, ChatLlmRun, ChatMessage, ChatThread

ClientOpener = Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]]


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
    return {"Authorization": f"Bearer {data['access_token']}"}, str(data["user"]["id"])


def _make_docx_bytes(text: str, *, with_dtd: bool = False) -> bytes:
    """Формирует минимальный валидный (или содержащий DTD) DOCX."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        dtd = '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>' if with_dtd else ""
        xml = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>{dtd}'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
        )
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def _make_pdf_bytes(text: str) -> bytes:
    """Генерирует минимальный PDF с текстовым слоем."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=144)
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font_dict)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    stream = DecodedStreamObject()
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream.set_data(f"BT /F1 12 Tf 10 100 Td ({safe_text}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class _ScriptedChatProvider:
    """Управляемый mock-провайдер для проверок отмен, повторов и задержек."""

    provider_name = "mock"
    cancel_cooldown_s = 0.0

    def __init__(self, handler: Callable[[ChatCompletionRequest], Any]) -> None:
        self._handler = handler
        self.calls = 0

    async def prepare_auth(self, *, deadline: float) -> None:
        _ = deadline

    async def complete(
        self,
        request: ChatCompletionRequest,
        *,
        deadline: float,
        before_physical_send: BeforePhysicalSendHook | None = None,
        on_completions_http: OnCompletionsHttpHook | None = None,
    ) -> ChatCompletionResponse:
        _ = (deadline, before_physical_send, on_completions_http)
        self.calls += 1
        return await self._handler(request)

    async def aclose(self) -> None:
        pass


def _trainer_envelope_response(reply: str) -> ChatCompletionResponse:
    body = json.dumps(
        {
            "mode": "general",
            "reply": reply,
            "questions": [],
            "quick_replies": [],
            "cited_source_ids": [],
            "evidence_quotes": [],
            "draft": None,
        },
        ensure_ascii=False,
    )
    return ChatCompletionResponse(
        text=body,
        model_id="mock-b5-trainer",
        finish_reason="stop",
        usage=TokenUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
    )


def _chat_markdown_response(text: str) -> ChatCompletionResponse:
    return ChatCompletionResponse(
        text=text,
        model_id="mock-b5-chat",
        finish_reason="stop",
        usage=TokenUsage(prompt_tokens=12, completion_tokens=18, total_tokens=30),
    )


@pytest.mark.asyncio
async def test_b5_security_rbac_membership_revocation_and_admin_audit(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Проверяет изоляцию чужих объектов, ошибки auth, отзыв членства и RBAC администратора."""
    settings = test_settings_factory(db_name="b5_security_rbac.sqlite", rate_limit_enabled=False)
    async with app_client_factory(settings=settings) as (app, client):
        owner_h, _owner_id = await _register(client, "b5_owner@example.com", "Владелец")
        member_h, member_id = await _register(client, "b5_member@example.com", "Участник")
        outsider_h, _outsider_id = await _register(client, "b5_outsider@example.com", "Посторонний")
        admin_h, admin_id = await _register(client, "b5_admin@example.com", "Админ")
        app.state.settings.admin_user_ids = admin_id

        # 1. Ошибки авторизации: нет токена и повреждённый JWT.
        assert (await client.get("/api/v1/projects")).status_code == 401
        assert (
            await client.get("/api/v1/projects", headers={"Authorization": "Bearer broken.jwt.tok"})
        ).status_code == 401

        # Владелец создаёт проект, задачу, память, чат и публичную витрину.
        proj = await client.post(
            "/api/v1/projects",
            headers=owner_h,
            json={"title": "Закрытый проект B5", "description": "Секретное описание"},
        )
        assert proj.status_code == 201, proj.text
        pid = proj.json()["id"]

        task = await client.post(
            f"/api/v1/projects/{pid}/backlog",
            headers=owner_h,
            json={"title": "Внутренняя задача", "item_type": "task", "priority": "high"},
        )
        assert task.status_code == 201, task.text

        mem = await client.post(
            f"/api/v1/projects/{pid}/memory",
            headers=owner_h,
            json={"kind": "decision", "content": "Принято решение по архитектуре B5"},
        )
        assert mem.status_code == 201, mem.text
        mem_id = mem.json()["id"]

        thread = await client.post(
            "/api/v1/chat/threads",
            headers=owner_h,
            json={"title": "Личный чат владельца", "linked_project_id": pid},
        )
        assert thread.status_code == 201, thread.text
        owner_tid = thread.json()["id"]

        # 2. Посторонний получает 404/403 на всех приватных ресурсах владельца.
        for path in (
            f"/api/v1/projects/{pid}",
            f"/api/v1/projects/{pid}/backlog",
            f"/api/v1/projects/{pid}/sprints",
            f"/api/v1/projects/{pid}/timeline",
            f"/api/v1/projects/{pid}/memory",
            f"/api/v1/projects/{pid}/share",
            f"/api/v1/projects/{pid}/export?format=json",
            f"/api/v1/chat/threads/{owner_tid}",
        ):
            r = await client.get(path, headers=outsider_h)
            assert r.status_code == 404, (path, r.status_code, r.text)

        assert (
            await client.delete(f"/api/v1/projects/{pid}/memory/{mem_id}", headers=outsider_h)
        ).status_code == 404

        # Поиск изолирован между аккаунтами.
        s_owner = await client.get("/api/v1/search?q=Закрытый", headers=owner_h)
        assert s_owner.status_code == 200
        assert any(hit["project_id"] == pid for hit in s_owner.json())
        s_outsider = await client.get("/api/v1/search?q=Закрытый", headers=outsider_h)
        assert s_outsider.status_code == 200
        assert s_outsider.json() == []

        # 3. Участник вступает, закрепляет проект в preferences и привязывает чат.
        inv = await client.post(f"/api/v1/projects/{pid}/invite", headers=owner_h)
        assert inv.status_code == 201
        joined = await client.post(
            "/api/v1/project-invites/join",
            headers=member_h,
            json={"token": inv.json()["token"]},
        )
        assert joined.status_code == 200
        assert (
            await client.get(f"/api/v1/projects/{pid}/timeline", headers=member_h)
        ).status_code == 200

        # Участник не может настраивать публичную витрину (owner-only).
        assert (
            await client.get(f"/api/v1/projects/{pid}/share", headers=member_h)
        ).status_code == 403

        pref_put = await client.put(
            "/api/v1/users/me/preferences",
            headers=member_h,
            json={
                "navigation": {
                    "favorites": [f"project:{pid}"],
                    "desktop": {"quick": [], "collapsed": []},
                    "mobile": {"quick": [], "collapsed": []},
                },
                "expected_navigation_revision": 0,
            },
        )
        assert pref_put.status_code == 200, pref_put.text

        member_thread = await client.post(
            "/api/v1/chat/threads",
            headers=member_h,
            json={"title": "Чат участника", "linked_project_id": pid},
        )
        assert member_thread.status_code == 201
        member_tid = member_thread.json()["id"]

        # 4. Владелец исключает участника -> немедленная потеря доступа везде.
        removed = await client.delete(
            f"/api/v1/projects/{pid}/members/{member_id}", headers=owner_h
        )
        assert removed.status_code == 204, removed.text

        assert (await client.get(f"/api/v1/projects/{pid}", headers=member_h)).status_code == 404
        assert (
            await client.get(f"/api/v1/projects/{pid}/timeline", headers=member_h)
        ).status_code == 404
        assert (await client.get("/api/v1/search?q=Закрытый", headers=member_h)).json() == []
        m_tasks = await client.get("/api/v1/users/me/tasks", headers=member_h)
        assert m_tasks.status_code == 200
        assert all(item["project_id"] != pid for item in m_tasks.json()["items"])

        m_chat = await client.get(f"/api/v1/chat/threads/{member_tid}", headers=member_h)
        assert m_chat.status_code == 200
        assert m_chat.json()["thread"]["project_access_lost"] is True

        m_pref = await client.get("/api/v1/users/me/preferences", headers=member_h)
        assert m_pref.status_code == 200
        assert f"project:{pid}" not in m_pref.json()["navigation"]["favorites"]

        # 5. RBAC админки + отзыв сессий + запись в аудит.
        assert (await client.get("/api/v1/admin/triage", headers=outsider_h)).status_code == 403
        assert (await client.get("/api/v1/admin/users", headers=member_h)).status_code == 403
        assert (await client.get("/api/v1/admin/triage", headers=admin_h)).status_code == 200

        rev = await client.post(f"/api/v1/admin/users/{member_id}/revoke-sessions", headers=admin_h)
        assert rev.status_code == 204, rev.text
        assert (await client.get("/api/v1/auth/me", headers=member_h)).status_code == 401

        audit = await client.get("/api/v1/admin/audit", headers=admin_h)
        assert audit.status_code == 200, audit.text
        assert any(ev["action"] == "revoke_sessions" for ev in audit.json())

        # Уведомления владельца доступны, постороннему чужой ID недоступен.
        assert (
            await client.get("/api/v1/notifications/unread-count", headers=owner_h)
        ).status_code == 200
        assert (await client.get("/api/v1/notifications/feed", headers=owner_h)).status_code == 200


@pytest.mark.asyncio
async def test_b5_import_export_pii_byok_and_log_hygiene(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Проверяет импорт/лимиты/XXE, экспорт 4 форматов с маскированием PII, BYOK и чистоту логов."""
    settings = test_settings_factory(
        db_name="b5_import_export.sqlite",
        rate_limit_enabled=False,
        byok_enabled=False,
    )
    async with app_client_factory(settings=settings) as (_app, client):
        owner_h, _ = await _register(client, "b5_io_owner@example.com", "Автор")
        other_h, _ = await _register(client, "b5_io_other@example.com", "Чужой")

        proj = await client.post(
            "/api/v1/projects",
            headers=owner_h,
            json={
                "title": "Экспорт B5",
                "description": "Контакты для теста: leak_user@example.com, +7 999 111-22-33",
            },
        )
        assert proj.status_code == 201
        pid = proj.json()["id"]

        # Импорт .md, .txt, .pdf, .docx.
        uploads = [
            ("note.md", b"# Note\nHello from md leak_md@example.com", "text/markdown"),
            ("plain.txt", "Обычный текст интервью".encode(), "text/plain"),
            ("doc.pdf", _make_pdf_bytes("PDF interview sample"), "application/pdf"),
            ("doc.docx", _make_docx_bytes("DOCX interview sample"), "application/octet-stream"),
        ]
        for fname, content, ctype in uploads:
            imp = await client.post(
                f"/api/v1/projects/{pid}/materials/import",
                headers=owner_h,
                files={"file": (fname, content, ctype)},
            )
            assert imp.status_code == 201, (fname, imp.status_code, imp.text)

        # Лимит размера (413), неподдерживаемый формат (422), DTD/XXE в DOCX (422).
        oversized = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=owner_h,
            files={"file": ("big.txt", b"a" * (settings.max_import_file_bytes + 1), "text/plain")},
        )
        assert oversized.status_code == 413

        bad_ext = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=owner_h,
            files={"file": ("evil.exe", b"MZ1234", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422

        xxe = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=owner_h,
            files={
                "file": (
                    "xxe.docx",
                    _make_docx_bytes("hi", with_dtd=True),
                    "application/octet-stream",
                )
            },
        )
        assert xxe.status_code == 422

        # Память проекта попадает в экспорт и маскируется от PII.
        mem = await client.post(
            f"/api/v1/projects/{pid}/memory",
            headers=owner_h,
            json={"kind": "decision", "content": "Писать на leak_mem@example.com"},
        )
        assert mem.status_code == 201

        # Архивируем проект — экспорт остаётся доступен владельцу, чужому 404.
        arch = await client.post(f"/api/v1/projects/{pid}/archive", headers=owner_h)
        assert arch.status_code == 200

        for fmt in ("markdown", "json", "zip", "agent_spec"):
            exp = await client.get(f"/api/v1/projects/{pid}/export?format={fmt}", headers=owner_h)
            assert exp.status_code == 200, (fmt, exp.status_code, exp.text)
            if fmt == "zip":
                with zipfile.ZipFile(io.BytesIO(exp.content), "r") as zf:
                    joined_zip = "\n".join(
                        zf.read(n).decode("utf-8", errors="ignore") for n in zf.namelist()
                    )
                    assert "leak_user@example.com" not in joined_zip
                    assert "leak_mem@example.com" not in joined_zip
                    assert "+7 999 111-22-33" not in joined_zip
            else:
                text = exp.text
                assert "leak_user@example.com" not in text
                assert "leak_mem@example.com" not in text
                assert "+7 999 111-22-33" not in text
            other_exp = await client.get(
                f"/api/v1/projects/{pid}/export?format={fmt}", headers=other_h
            )
            assert other_exp.status_code == 404

        # BYOK выключен по умолчанию и не утекает в логи.
        caplog.clear()
        secret_key = "sk-or-v1-b5secretlogcanary999999999"
        secret_msg = "СУПЕР_СЕКРЕТНЫЙ_ЧЕРНОВИК_B5_LOG_CANARY"
        with caplog.at_level(logging.INFO):
            byok_resp = await client.post(
                "/api/v1/chat/threads/first-message",
                headers={**owner_h, "X-LLM-Api-Key": secret_key},
                json={"content": secret_msg},
            )
            assert byok_resp.status_code == 403
            assert byok_resp.json()["error"]["code"] == "BYOK_DISABLED"

            chat_ok = await client.post(
                "/api/v1/chat/threads/first-message",
                headers=owner_h,
                json={"content": secret_msg},
            )
            assert chat_ok.status_code == 200

        combined_logs = "\n".join(
            SecretRedactingFilter.redact(rec.getMessage()) for rec in caplog.records
        )
        raw_logs = "\n".join(rec.getMessage() for rec in caplog.records)
        assert secret_key not in combined_logs
        assert secret_key not in raw_logs
        assert secret_msg not in raw_logs
        assert "leak_user@example.com" not in combined_logs


@pytest.mark.asyncio
async def test_b5_chat_disconnect_cancel_nonstream_and_sse(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Отмена non-stream POST и SSE в /chat до и после старта потока."""
    started = asyncio.Event()
    cancelled = asyncio.Event()
    disconnect_flag = [False]

    async def _fake_is_disconnected(_self: Request) -> bool:
        return disconnect_flag[0]

    monkeypatch.setattr(Request, "is_disconnected", _fake_is_disconnected)

    async def _slow_then_ok(req: ChatCompletionRequest) -> ChatCompletionResponse:
        _ = req
        started.set()
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return _chat_markdown_response("Поздний ответ не должен сохраниться")

    provider = _ScriptedChatProvider(_slow_then_ok)
    settings = test_settings_factory(db_name="b5_chat_cancel.sqlite", rate_limit_enabled=False)
    async with app_client_factory(settings=settings, llm_provider=provider) as (app, client):
        hdrs, _ = await _register(client, "b5_chat_disc@example.com", "Отмена")

        # 1. Non-stream first-message: отмена при disconnect -> 499 и откат пустого треда.
        disconnect_flag[0] = False
        started.clear()
        cancelled.clear()
        t1 = asyncio.create_task(
            client.post(
                "/api/v1/chat/threads/first-message",
                headers=hdrs,
                json={"content": "Первый отменяемый", "client_message_id": "chat-fm-cancel-1"},
            )
        )
        await asyncio.wait_for(started.wait(), timeout=2.0)
        disconnect_flag[0] = True
        r1 = await asyncio.wait_for(t1, timeout=2.0)
        assert r1.status_code == 499, r1.text
        assert r1.json()["error"]["code"] == "LLM_CANCELLED"
        assert cancelled.is_set()

        # Пустой тред не остался, ChatLlmRun помечен cancelled.
        assert (await client.get("/api/v1/chat/threads", headers=hdrs)).json() == []
        async with app.state.session_factory() as session:
            runs = list((await session.scalars(select(ChatLlmRun))).all())
            assert runs and runs[-1].status == "cancelled"
            assert runs[-1].error_code == "LLM_CANCELLED"

        # 2. SSE first-message/stream: разрыв ДО старта -> LLM не вызывается.
        disconnect_flag[0] = True
        calls_before = provider.calls
        r_pre = await client.post(
            "/api/v1/chat/threads/first-message/stream",
            headers=hdrs,
            json={"content": "Не должен стартовать", "client_message_id": "chat-sse-pre-1"},
        )
        assert r_pre.status_code == 200
        assert provider.calls == calls_before
        assert _parse_sse_events(r_pre.text) == []
        assert (await client.get("/api/v1/chat/threads", headers=hdrs)).json() == []

        # 3. Non-stream messages + SSE messages/stream: отмена ПОСЛЕ старта и сброс лока.
        disconnect_flag[0] = False
        created = await client.post(
            "/api/v1/chat/threads", headers=hdrs, json={"title": "Рабочий тред"}
        )
        assert created.status_code == 201
        tid = created.json()["id"]

        started.clear()
        cancelled.clear()
        t2 = asyncio.create_task(
            client.post(
                f"/api/v1/chat/threads/{tid}/messages",
                headers=hdrs,
                json={"content": "Долгий запрос", "client_message_id": "chat-msg-cancel-1"},
            )
        )
        await asyncio.wait_for(started.wait(), timeout=2.0)
        disconnect_flag[0] = True
        r2 = await asyncio.wait_for(t2, timeout=2.0)
        assert r2.status_code == 499
        assert r2.json()["error"]["code"] == "LLM_CANCELLED"
        assert cancelled.is_set()
        assert tid not in app.state.locks.chat_thread_inflight

        # Позднее/полузаписанное сообщение не сохранилось.
        detail_after = await client.get(f"/api/v1/chat/threads/{tid}", headers=hdrs)
        assert detail_after.status_code == 200
        assert detail_after.json()["messages"] == []

        # 4. SSE messages/stream: разрыв ПОСЛЕ старта -> отмена и статус cancelled.
        disconnect_flag[0] = False
        started.clear()
        cancelled.clear()
        t3 = asyncio.create_task(
            client.post(
                f"/api/v1/chat/threads/{tid}/messages/stream",
                headers=hdrs,
                json={"content": "Долгий стрим", "client_message_id": "chat-sse-cancel-1"},
            )
        )
        await asyncio.wait_for(started.wait(), timeout=2.0)
        disconnect_flag[0] = True
        r3 = await asyncio.wait_for(t3, timeout=2.0)
        assert r3.status_code == 200
        assert cancelled.is_set()
        assert all(name != "done" for name, _ in _parse_sse_events(r3.text))
        assert tid not in app.state.locks.chat_thread_inflight

        # Повтор того же client_message_id после отмены выполняется чисто при восстановлении связи.
        async def _quick_ok(_req: ChatCompletionRequest) -> ChatCompletionResponse:
            return _chat_markdown_response("Ответ после восстановления")

        provider._handler = _quick_ok
        disconnect_flag[0] = False
        retry_after_cancel = await client.post(
            f"/api/v1/chat/threads/{tid}/messages",
            headers=hdrs,
            json={"content": "Долгий стрим", "client_message_id": "chat-sse-cancel-1"},
        )
        assert retry_after_cancel.status_code == 200, retry_after_cancel.text
        assert (
            retry_after_cancel.json()["assistant_message"]["content"]
            == "Ответ после восстановления"
        )


@pytest.mark.asyncio
async def test_b5_chat_idempotent_retry_and_deterministic_pairing(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Идемпотентный повтор first-message/messages, конфликт и точная привязка."""
    counter = 0

    async def _numbered_ok(_req: ChatCompletionRequest) -> ChatCompletionResponse:
        nonlocal counter
        counter += 1
        return _chat_markdown_response(f"Ответ #{counter}")

    provider = _ScriptedChatProvider(_numbered_ok)
    settings = test_settings_factory(db_name="b5_chat_idem.sqlite", rate_limit_enabled=False)
    async with app_client_factory(settings=settings, llm_provider=provider) as (app, client):
        hdrs, _ = await _register(client, "b5_chat_idem@example.com", "Идемпотентность")

        # 1. Повтор first-message возвращает тот же тред и ту же пару без вызова LLM.
        fm1 = await client.post(
            "/api/v1/chat/threads/first-message",
            headers=hdrs,
            json={"content": "Первый вопрос", "client_message_id": "fm-idem-1"},
        )
        assert fm1.status_code == 200, fm1.text
        tid = fm1.json()["thread"]["id"]
        fm_assistant_id = fm1.json()["assistant_message"]["id"]
        assert provider.calls == 1

        fm2 = await client.post(
            "/api/v1/chat/threads/first-message",
            headers=hdrs,
            json={"content": "Первый вопрос", "client_message_id": "fm-idem-1"},
        )
        assert fm2.status_code == 200, fm2.text
        assert fm2.json()["thread"]["id"] == tid
        assert fm2.json()["assistant_message"]["id"] == fm_assistant_id
        assert provider.calls == 1
        assert len((await client.get("/api/v1/chat/threads", headers=hdrs)).json()) == 1

        # Конфликт контента на том же client_message_id -> 409 CLIENT_MESSAGE_ID_CONFLICT.
        fm_conflict = await client.post(
            "/api/v1/chat/threads/first-message",
            headers=hdrs,
            json={"content": "Совсем другой вопрос", "client_message_id": "fm-idem-1"},
        )
        assert fm_conflict.status_code == 409
        assert fm_conflict.json()["error"]["code"] == "CLIENT_MESSAGE_ID_CONFLICT"

        # 2. Несколько ходов подряд + повтор раннего client_message_id возвращает его ответ.
        m2 = await client.post(
            f"/api/v1/chat/threads/{tid}/messages",
            headers=hdrs,
            json={"content": "Второй вопрос", "client_message_id": "msg-idem-2"},
        )
        m3 = await client.post(
            f"/api/v1/chat/threads/{tid}/messages",
            headers=hdrs,
            json={"content": "Третий вопрос", "client_message_id": "msg-idem-3"},
        )
        assert m2.status_code == 200 and m3.status_code == 200
        assert provider.calls == 3

        replay_m2 = await client.post(
            f"/api/v1/chat/threads/{tid}/messages",
            headers=hdrs,
            json={"content": "Второй вопрос", "client_message_id": "msg-idem-2"},
        )
        assert replay_m2.status_code == 200
        assert replay_m2.json()["assistant_message"]["id"] == m2.json()["assistant_message"]["id"]
        assert replay_m2.json()["assistant_message"]["content"] == "Ответ #2"
        assert replay_m2.json()["assistant_message"]["attachments_meta"] == []
        assert provider.calls == 3

        # 3. Несовпадение content на messages -> 409 CLIENT_MESSAGE_ID_CONFLICT.
        m2_conflict = await client.post(
            f"/api/v1/chat/threads/{tid}/messages",
            headers=hdrs,
            json={"content": "Подменённый второй вопрос", "client_message_id": "msg-idem-2"},
        )
        assert m2_conflict.status_code == 409
        assert m2_conflict.json()["error"]["code"] == "CLIENT_MESSAGE_ID_CONFLICT"

        # 4. Внутренняя мета не утекает наружу в GET /chat/threads/{id}, а число сообщений ровно 6.
        async with app.state.session_factory() as session:
            msg_cnt = await session.scalar(
                select(func.count(ChatMessage.id)).where(ChatMessage.thread_id == tid)
            )
            thread_cnt = await session.scalar(select(func.count(ChatThread.id)))
            assert msg_cnt == 6
            assert thread_cnt == 1

        detail = await client.get(f"/api/v1/chat/threads/{tid}", headers=hdrs)
        assert detail.status_code == 200
        for msg in detail.json()["messages"]:
            if msg["role"] == "assistant":
                assert msg["attachments_meta"] == []


@pytest.mark.asyncio
async def test_b5_trainer_sse_disconnect_before_and_after_start_and_retry(
    app_client_factory: ClientOpener,
    test_settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Проверяет SSE тренера: разрыв до/после старта потока и кэшированный retry."""
    started = asyncio.Event()
    cancelled = asyncio.Event()
    disconnect_flag = [False]
    mode_ref = ["ok"]

    async def _fake_is_disconnected(_self: Request) -> bool:
        return disconnect_flag[0]

    monkeypatch.setattr(Request, "is_disconnected", _fake_is_disconnected)

    async def _handler(_req: ChatCompletionRequest) -> ChatCompletionResponse:
        started.set()
        if mode_ref[0] == "slow":
            try:
                await asyncio.sleep(5.0)
            except asyncio.CancelledError:
                cancelled.set()
                raise
        return _trainer_envelope_response("Готовый ответ тренера")

    provider = _ScriptedChatProvider(_handler)
    settings = test_settings_factory(db_name="b5_trainer_sse.sqlite", rate_limit_enabled=False)
    async with app_client_factory(settings=settings, llm_provider=provider) as (app, client):
        hdrs, _ = await _register(client, "b5_trainer@example.com", "Тренер")
        proj = await client.post("/api/v1/projects", headers=hdrs, json={"title": "SSE Тренер"})
        pid = proj.json()["id"]
        dlg = await client.post(f"/api/v1/projects/{pid}/dialogs", headers=hdrs, json={})
        did = dlg.json()["id"]

        # 1. Разрыв ДО старта SSE -> LLM не вызывается.
        disconnect_flag[0] = True
        r_pre = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers=hdrs,
            json={"client_message_id": "tr-sse-pre", "mode": "general", "content": "Не старт"},
        )
        assert r_pre.status_code == 200
        assert provider.calls == 0
        assert _parse_sse_events(r_pre.text) == []

        # 2. Разрыв ПОСЛЕ старта SSE -> отмена LLM и AgentRun.error_code == LLM_CANCELLED.
        mode_ref[0] = "slow"
        disconnect_flag[0] = False
        started.clear()
        cancelled.clear()
        t_cancel = asyncio.create_task(
            client.post(
                f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
                headers=hdrs,
                json={"client_message_id": "tr-sse-cancel", "mode": "general", "content": "Отмена"},
            )
        )
        await asyncio.wait_for(started.wait(), timeout=2.0)
        disconnect_flag[0] = True
        r_cancel = await asyncio.wait_for(t_cancel, timeout=2.0)
        assert r_cancel.status_code == 200
        assert cancelled.is_set()
        assert all(name != "done" for name, _ in _parse_sse_events(r_cancel.text))

        async with app.state.session_factory() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.client_message_id == "tr-sse-cancel")
            )
            assert run is not None
            assert run.status == "failed"
            assert run.error_code == "LLM_CANCELLED"

        # 3. Нормальный SSE first-message/stream + повтор с тем же client_message_id -> calls == +1.
        mode_ref[0] = "ok"
        disconnect_flag[0] = False
        calls_before = provider.calls
        new_did = str(uuid.uuid4())
        r_ok = await client.post(
            f"/api/v1/projects/{pid}/dialogs/first-message/stream",
            headers=hdrs,
            json={
                "dialog_id": new_did,
                "client_message_id": "tr-fm-ok",
                "mode": "general",
                "content": "Первый успешный",
            },
        )
        assert r_ok.status_code == 200
        ok_events = _parse_sse_events(r_ok.text)
        assert ok_events[-1][0] == "done"
        assert provider.calls == calls_before + 1

        r_retry = await client.post(
            f"/api/v1/projects/{pid}/dialogs/first-message/stream",
            headers=hdrs,
            json={
                "dialog_id": new_did,
                "client_message_id": "tr-fm-ok",
                "mode": "general",
                "content": "Первый успешный",
            },
        )
        assert r_retry.status_code == 200
        retry_events = _parse_sse_events(r_retry.text)
        assert retry_events[-1][0] == "done"
        assert (
            retry_events[-1][1]["assistant_message"]["id"]
            == ok_events[-1][1]["assistant_message"]["id"]
        )
        assert provider.calls == calls_before + 1
