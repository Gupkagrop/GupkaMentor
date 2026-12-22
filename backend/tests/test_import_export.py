"""Тесты Этапа 3: импорт материалов (.md/.txt/.pdf/.docx) и серверный экспорт (md/json/zip)."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.agent.tools import ToolContext, create_step12_tool_registry
from app.config import Settings


def _make_docx_bytes(
    paragraphs: list[str],
    *,
    table_rows: list[list[str]] | None = None,
    raw_xml_override: bytes | None = None,
    include_document_xml: bool = True,
) -> bytes:
    """Формирует минимальный валидный .docx-архив для тестов парсинга."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        if include_document_xml:
            if raw_xml_override is not None:
                xml_bytes = raw_xml_override
            else:
                p_xml = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
                tbl_xml = ""
                if table_rows:
                    rows_xml = "".join(
                        "<w:tr>"
                        + "".join(
                            f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>" for cell in row
                        )
                        + "</w:tr>"
                        for row in table_rows
                    )
                    tbl_xml = f"<w:tbl>{rows_xml}</w:tbl>"
                xml_str = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    "<w:document xmlns:w="
                    '"http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    f"<w:body>{p_xml}{tbl_xml}</w:body></w:document>"
                )
                xml_bytes = xml_str.encode("utf-8")
            zf.writestr("word/document.xml", xml_bytes)
    return buf.getvalue()


def _make_pdf_bytes(text: str) -> bytes:
    """Генерирует валидный PDF с текстовым слоем через pypdf."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=144)
    if text:
        font_dict = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font_dict)
        resources = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        safe_pdf_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 10 100 Td ({safe_pdf_text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


async def _register_and_project(
    client: AsyncClient, *, email: str, title: str = "Demo Export Project"
) -> tuple[dict[str, str], str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Тестер", "email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    proj = await client.post(
        "/api/v1/projects",
        headers=headers,
        json={"title": title, "description": "Описание проекта для экспорта"},
    )
    assert proj.status_code == 201, proj.text
    return headers, str(proj.json()["id"]), str(me.json()["id"])


@pytest.mark.asyncio
async def test_import_md_txt_cp1251_docx_pdf_and_fts5_indexing(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Импорт .md, .txt (utf-8/cp1251), .docx и .pdf создаёт материалы и индексирует их в FTS5."""
    settings = test_settings_factory(db_name="import_happy.sqlite")
    async with app_client_factory(settings=settings) as (app, client):
        headers, pid, uid = await _register_and_project(client, email="imp1@example.com")

        # 1. Markdown с заголовком из имени файла и автообнаружением PII без маскирования.
        md_resp = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=headers,
            files={
                "file": (
                    "notes-interview.md",
                    b"# Interview\n\nRespondent email: hidden@example.org\nKeyword: quantumcat",
                    "text/markdown",
                )
            },
            data={"kind": "interview"},
        )
        assert md_resp.status_code == 201, md_resp.text
        md_data = md_resp.json()
        assert md_data["source_format"] == "md"
        assert md_data["material"]["title"] == "notes-interview"
        assert md_data["material"]["code"].startswith("R")
        assert md_data["pii_detected"] is True
        assert md_data["pii_redacted"] is False
        assert md_data["pii_warning"] is not None

        # 2. Windows-1251 .txt с принудительным редактированием PII при импорте.
        cp1251_bytes = "Заметка о подписках +7 999 111-22-33".encode("cp1251")
        txt_resp = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=headers,
            files={"file": ("cp1251.txt", cp1251_bytes, "text/plain")},
            data={"redact_pii": "true", "title": "CP1251 Заметка"},
        )
        assert txt_resp.status_code == 201, txt_resp.text
        txt_data = txt_resp.json()
        assert txt_data["pii_detected"] is True
        assert txt_data["pii_redacted"] is True
        assert txt_data["pii_warning"] is None
        assert "111-22-33" not in txt_data["material"]["content"]

        # 3. DOCX с абзацами и таблицей.
        docx_bytes = _make_docx_bytes(
            ["Первый абзац интервью про автопродление"],
            table_rows=[["Гипотеза", "Статус"], ["Уведомления", "Подтверждена"]],
        )
        docx_resp = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=headers,
            files={
                "file": (
                    "summary.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert docx_resp.status_code == 201, docx_resp.text
        assert "Уведомления | Подтверждена" in docx_resp.json()["material"]["content"]

        # 4. PDF с реальным текстовым потоком.
        pdf_bytes = _make_pdf_bytes("Subscription PDF discovery findings")
        pdf_resp = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=headers,
            files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
        )
        assert pdf_resp.status_code == 201, pdf_resp.text
        assert "Subscription PDF discovery findings" in pdf_resp.json()["material"]["content"]

        # 4b. Длинный plan_action_ref не приводит к 500 ValidationError.
        long_ref_resp = await client.post(
            f"/api/v1/projects/{pid}/materials/import",
            headers=headers,
            files={"file": ("ref.txt", b"Check long ref handling", "text/plain")},
            data={"plan_action_ref": "x" * 300},
        )
        assert long_ref_resp.status_code == 201, long_ref_resp.text
        assert len(long_ref_resp.json()["material"]["plan_action_ref"]) == 255

        # 5. Импортированный текст сразу ищется через SQLite FTS5 search_materials.
        ctx = ToolContext(
            session_factory=app.state.session_factory,
            project_id=pid,
            owner_id=uid,
            turn_nonce="nonce_imp_fts",
        )
        registry = create_step12_tool_registry()
        hit = await registry.dispatch("search_materials", {"query": "автопродление"}, ctx)
        assert hit.status == "ok"
        assert ctx.read_source_codes == set()


@pytest.mark.asyncio
async def test_import_rejects_invalid_spoofed_xxe_and_oversized_files(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Импорт отклоняет небезопасные, поддельные, битые и превышающие лимит файлы."""
    settings = test_settings_factory(db_name="import_sec.sqlite")
    async with app_client_factory(settings=settings) as (_app, client):
        h1, p1, _u1 = await _register_and_project(client, email="impsec1@example.com")
        h2, _p2, _u2 = await _register_and_project(client, email="impsec2@example.com")

        # Неподдерживаемое расширение.
        bad_ext = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422

        # Поддельный PDF (неверные magic bytes).
        fake_pdf = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("fake.pdf", b"not a real pdf", "application/pdf")},
        )
        assert fake_pdf.status_code == 422

        # Поддельный DOCX (не ZIP).
        fake_docx = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("fake.docx", b"not a zip", "application/octet-stream")},
        )
        assert fake_docx.status_code == 422

        # DOCX с DOCTYPE в UTF-16 (XXE-защита).
        utf16_xxe_docx = _make_docx_bytes(
            [],
            raw_xml_override='<!DOCTYPE foo [<!ENTITY xxe "boom">]><root>&xxe;</root>'.encode(
                "utf-16"
            ),
        )
        utf16_xxe_resp = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("xxe16.docx", utf16_xxe_docx, "application/octet-stream")},
        )
        assert utf16_xxe_resp.status_code == 422

        # DOCX с DOCTYPE (XXE-защита).
        xxe_docx = _make_docx_bytes(
            [],
            raw_xml_override=b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><root>&xxe;</root>',
        )
        xxe_resp = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("xxe.docx", xxe_docx, "application/octet-stream")},
        )
        assert xxe_resp.status_code == 422

        # DOCX без word/document.xml.
        broken_docx = _make_docx_bytes([], include_document_xml=False)
        broken_resp = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("broken.docx", broken_docx, "application/octet-stream")},
        )
        assert broken_resp.status_code == 422

        # NUL byte в текстовом файле.
        nul_txt = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("bin.txt", b"hello\x00world", "text/plain")},
        )
        assert nul_txt.status_code == 422

        # Пустой PDF без текста.
        empty_pdf = _make_pdf_bytes("")
        empty_pdf_resp = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("empty.pdf", empty_pdf, "application/pdf")},
        )
        assert empty_pdf_resp.status_code == 422

        # Превышение лимита размера файла -> 413 PAYLOAD_TOO_LARGE.
        big_bytes = b"a" * (settings.max_import_file_bytes + 128)
        big_resp = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h1,
            files={"file": ("huge.txt", big_bytes, "text/plain")},
        )
        assert big_resp.status_code == 413
        assert big_resp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        # Кросс-проектная изоляция -> 404.
        cross = await client.post(
            f"/api/v1/projects/{p1}/materials/import",
            headers=h2,
            files={"file": ("ok.txt", b"hello world", "text/plain")},
        )
        assert cross.status_code == 404


@pytest.mark.asyncio
async def test_project_export_markdown_json_zip_and_isolation(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Экспорт отдаёт валидные Markdown, JSON и ZIP без секретов и изолирует проекты."""
    settings = test_settings_factory(db_name="export_all.sqlite")
    async with app_client_factory(settings=settings) as (_app, client):
        h1, p1, _u1 = await _register_and_project(
            client, email="exp-owner@example.com", title="Scanner MVP"
        )
        h2, _p2, _u2 = await _register_and_project(client, email="exp-other@example.com")

        # Наполняем артефакт, материал, бэклог (с javascript: URL) и project_memory.
        art = await client.put(
            f"/api/v1/projects/{p1}/artifacts/ikr",
            headers=h1,
            json={
                "expected_version": 0,
                "data": {"level_1_self_service": "Выписка сама находит лишние подписки"},
            },
        )
        assert art.status_code == 200, art.text

        mat = await client.post(
            f"/api/v1/projects/{p1}/materials",
            headers=h1,
            json={
                "title": "Заметка 1 <script>alert(1)</script>",
                "kind": "note",
                "content": (
                    "Инсайт про 199 рублей, контакт respondent@example.org и +7 999 000-11-22"
                ),
            },
        )
        assert mat.status_code == 201, mat.text

        mem = await client.post(
            f"/api/v1/projects/{p1}/memory",
            headers=h1,
            json={"kind": "decision", "content": "Релизим без мобильного приложения"},
        )
        assert mem.status_code == 201, mem.text

        bl = await client.post(
            f"/api/v1/projects/{p1}/backlog",
            headers=h1,
            json={
                "title": "Парсер выписки",
                "result_url": "https://example.com/demo",
            },
        )
        assert bl.status_code == 201, bl.text

        # Markdown.
        md_resp = await client.get(f"/api/v1/projects/{p1}/export?format=markdown", headers=h1)
        assert md_resp.status_code == 200
        assert "text/markdown" in md_resp.headers["content-type"]
        assert "gupkamentor-scanner-mvp.md" in md_resp.headers["content-disposition"]
        assert "Выписка сама находит лишние подписки" in md_resp.text
        assert "Релизим без мобильного приложения" in md_resp.text
        assert "exp-owner@example.com" not in md_resp.text
        assert "respondent@example.org" not in md_resp.text
        assert "000-11-22" not in md_resp.text
        assert "<script>" not in md_resp.text
        assert "&lt;script&gt;" in md_resp.text
        assert "https://example.com/demo" in md_resp.text

        # JSON.
        json_resp = await client.get(f"/api/v1/projects/{p1}/export?format=json", headers=h1)
        assert json_resp.status_code == 200
        data: dict[str, Any] = json_resp.json()
        assert data["schema_version"] == "1.0"
        assert len(data["artifacts"]) == 1
        assert len(data["materials"]) == 1
        assert len(data["project_memory"]) == 1
        assert "exp-owner@example.com" not in json_resp.text
        assert "respondent@example.org" not in json_resp.text
        assert "000-11-22" not in json_resp.text

        # ZIP.
        zip_resp = await client.get(f"/api/v1/projects/{p1}/export?format=zip", headers=h1)
        assert zip_resp.status_code == 200
        assert zip_resp.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = set(zf.namelist())
            assert {"README.md", "project.json", "artifacts/ikr.md", "materials/m01.md"} <= names
            assert "exp-owner@example.com" not in zf.read("project.json").decode("utf-8")

        # Чужой пользователь получает 404.
        forbidden = await client.get(f"/api/v1/projects/{p1}/export?format=zip", headers=h2)
        assert forbidden.status_code == 404


def test_redact_pii_masks_email_before_sentence_punctuation() -> None:
    """Email перед точкой и другой пунктуацией конца предложения должен маскироваться."""
    from app.core.pii import redact_pii

    sample = (
        "Контакты: телефон +7 (999) 123-45-67, почта respondent@example.com. "
        "Запасной: user@sub.example.co.uk; (backup@domain.io)!"
    )
    masked = redact_pii(sample)
    assert "respondent@example.com" not in masked
    assert "user@sub.example.co.uk" not in masked
    assert "backup@domain.io" not in masked
    assert "+7 (999) 123-45-67" not in masked
    assert "[REDACTED_EMAIL]." in masked
    assert "[REDACTED_EMAIL];" in masked
    assert "([REDACTED_EMAIL])!" in masked
    assert "[REDACTED_PHONE]" in masked
