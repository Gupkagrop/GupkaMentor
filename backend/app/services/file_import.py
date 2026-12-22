"""Безопасное извлечение текста и импорт материалов из файлов (.md, .txt, .pdf, .docx)."""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePath
from xml.etree import ElementTree as ET

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.core.pii import redact_pii
from app.schemas.material import (
    ImportSourceFormat,
    MaterialCreate,
    MaterialImportOut,
    MaterialKind,
    MaterialStatus,
)
from app.services.material import create_material

__all__ = [
    "MAX_EXTRACTED_CHARS",
    "MAX_PDF_PAGES",
    "MAX_DOCX_XML_BYTES",
    "ExtractedDocument",
    "extract_text_from_upload",
    "import_material_file",
]

MAX_EXTRACTED_CHARS = 100_000
MAX_PDF_PAGES = 200
MAX_DOCX_XML_BYTES = 10 * 1024 * 1024
_SUPPORTED_EXTENSIONS: dict[str, ImportSourceFormat] = {
    ".md": "md",
    ".txt": "txt",
    ".pdf": "pdf",
    ".docx": "docx",
}
_DOCX_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PII_WARNING_RU = (
    "В файле обнаружены возможные персональные данные (email/телефон). "
    "Перед передачей ИИ-тренеру они автоматически маскируются."
)
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_IMPORT_PARSE_SEMAPHORE = asyncio.Semaphore(2)
_IMPORT_PARSE_TIMEOUT_S = 10.0


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Нормализованный текст и метаданные, извлечённые из загруженного файла."""

    source_filename: str
    source_format: ImportSourceFormat
    text: str
    extracted_chars: int
    truncated: bool
    pii_detected: bool


def _sanitize_filename(raw_filename: str) -> tuple[str, ImportSourceFormat]:
    """Очищает имя файла и проверяет допустимое расширение (.md/.txt/.pdf/.docx)."""
    cleaned = raw_filename.replace("\\", "/").strip()
    basename = PurePath(cleaned).name.strip()
    basename = _CONTROL_CHARS_RE.sub("", basename)
    if not basename or basename.startswith("."):
        raise AppError(
            code="UNSUPPORTED_FILE_FORMAT",
            message="Недопустимое имя или формат файла",
            status_code=422,
        )
    ext = PurePath(basename).suffix.lower()
    fmt = _SUPPORTED_EXTENSIONS.get(ext)
    if fmt is None:
        raise AppError(
            code="UNSUPPORTED_FILE_FORMAT",
            message="Поддерживаются только файлы .md, .txt, .pdf и .docx",
            status_code=422,
        )
    return basename[:255], fmt


def _normalize_extracted_text(raw_text: str) -> str:
    """Приводит переводы строк к LF, убирает управляющие символы и лишние пустые строки."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS_RE.sub("", text)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def _extract_plain_text(raw_bytes: bytes) -> str:
    """Декодирует .txt/.md (utf-8-sig или cp1251), запрещая бинарные NUL-байты."""
    if b"\x00" in raw_bytes:
        raise AppError(
            code="INVALID_FILE_ENCODING",
            message="Текстовый файл содержит бинарные данные",
            status_code=422,
        )
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise AppError(
        code="INVALID_FILE_ENCODING",
        message="Не удалось декодировать текстовый файл (ожидается UTF-8 или Windows-1251)",
        status_code=422,
    )


def _detect_xml_encoding_and_reject_dtd(xml_bytes: bytes) -> str:
    """Проверяет отсутствие DTD/ENTITY с учётом UTF-8/UTF-16 BOM и возвращает декодированный XML."""
    if xml_bytes.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        raise AppError(
            code="CORRUPTED_FILE",
            message="Кодировка XML-документа DOCX не поддерживается",
            status_code=422,
        )
    if xml_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            xml_text = xml_bytes.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise AppError(
                code="CORRUPTED_FILE",
                message="Не удалось декодировать XML-документ DOCX",
                status_code=422,
            ) from exc
    else:
        try:
            xml_text = xml_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError(
                code="CORRUPTED_FILE",
                message="Не удалось декодировать XML-документ DOCX",
                status_code=422,
            ) from exc
    if re.search(r"<!(?:DOCTYPE|ENTITY)\b", xml_text, re.IGNORECASE):
        raise AppError(
            code="CORRUPTED_FILE",
            message="XML-документ DOCX содержит запрещённые объявления DTD/ENTITY",
            status_code=422,
        )
    return xml_text


def _extract_pdf_text(raw_bytes: bytes) -> str:
    """Извлекает текст из незашифрованного PDF через pypdf с лимитами страниц и объёма."""
    if not raw_bytes.startswith(b"%PDF-"):
        raise AppError(
            code="UNSUPPORTED_FILE_FORMAT",
            message="Содержимое файла не соответствует формату PDF",
            status_code=422,
        )
    try:
        reader = PdfReader(
            io.BytesIO(raw_bytes),
            root_object_recovery_limit=1000,
            xref_stream_maximum_entries=100_000,
            xref_rebuild_maximum_entries=100_000,
        )
        if reader.is_encrypted:
            raise AppError(
                code="UNSUPPORTED_FILE_FORMAT",
                message="Зашифрованные PDF-файлы не поддерживаются",
                status_code=422,
            )
        pages_text: list[str] = []
        total_chars = 0
        # Останавливаем извлечение сразу по достижении MAX_EXTRACTED_CHARS (+1 для truncated).
        hard_cap = MAX_EXTRACTED_CHARS + 1
        for page in reader.pages[:MAX_PDF_PAGES]:
            extracted = page.extract_text() or ""
            if extracted.strip():
                remaining = hard_cap - total_chars
                chunk = extracted[:remaining]
                pages_text.append(chunk)
                total_chars += len(chunk) + 2
                if total_chars >= hard_cap:
                    break
        return "\n\n".join(pages_text)
    except AppError:
        raise
    except (PyPdfError, ValueError, KeyError, IndexError, OSError, RecursionError) as exc:
        raise AppError(
            code="CORRUPTED_FILE",
            message="Не удалось прочитать содержимое PDF-файла",
            status_code=422,
        ) from exc


def _collect_docx_paragraph_text(paragraph: ET.Element) -> str:
    """Собирает текст одного абзаца Word (w:p), сохраняя табы и переносы строк."""
    parts: list[str] = []
    for elem in paragraph.iter():
        if elem.tag == f"{_DOCX_NS}t" and elem.text:
            parts.append(elem.text)
        elif elem.tag == f"{_DOCX_NS}tab":
            parts.append("\t")
        elif elem.tag in {f"{_DOCX_NS}br", f"{_DOCX_NS}cr"}:
            parts.append("\n")
    return "".join(parts).strip()


def _extract_docx_text(raw_bytes: bytes) -> str:
    """Безопасно читает word/document.xml из .docx с защитой от zip-bomb и XXE."""
    if not raw_bytes.startswith(b"PK\x03\x04"):
        raise AppError(
            code="UNSUPPORTED_FILE_FORMAT",
            message="Содержимое файла не соответствует формату DOCX",
            status_code=422,
        )
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
            names = archive.namelist()
            if "word/document.xml" not in names:
                raise AppError(
                    code="CORRUPTED_FILE",
                    message="Файл DOCX не содержит word/document.xml",
                    status_code=422,
                )
            for info in archive.infolist():
                if info.flag_bits & 0x1:
                    raise AppError(
                        code="UNSUPPORTED_FILE_FORMAT",
                        message="Зашифрованные DOCX-файлы не поддерживаются",
                        status_code=422,
                    )
            doc_info = archive.getinfo("word/document.xml")
            if doc_info.file_size > MAX_DOCX_XML_BYTES:
                raise AppError(
                    code="PAYLOAD_TOO_LARGE",
                    message="Распакованный размер DOCX превышает допустимый лимит",
                    status_code=413,
                )
            with archive.open(doc_info, "r") as stream:
                xml_bytes = stream.read(MAX_DOCX_XML_BYTES + 1)
            if len(xml_bytes) > MAX_DOCX_XML_BYTES:
                raise AppError(
                    code="PAYLOAD_TOO_LARGE",
                    message="Распакованный размер DOCX превышает допустимый лимит",
                    status_code=413,
                )
    except AppError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        NotImplementedError,
        KeyError,
        OSError,
    ) as exc:
        raise AppError(
            code="CORRUPTED_FILE",
            message="Не удалось открыть архив DOCX",
            status_code=422,
        ) from exc

    xml_text = _detect_xml_encoding_and_reject_dtd(xml_bytes)

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise AppError(
            code="CORRUPTED_FILE",
            message="Не удалось разобрать XML-структуру DOCX",
            status_code=422,
        ) from exc

    body = root.find(f"{_DOCX_NS}body")
    if body is None:
        return ""

    blocks: list[str] = []
    for child in body:
        if child.tag == f"{_DOCX_NS}p":
            para_text = _collect_docx_paragraph_text(child)
            if para_text:
                blocks.append(para_text)
        elif child.tag == f"{_DOCX_NS}tbl":
            for row in child.findall(f"{_DOCX_NS}tr"):
                cells: list[str] = []
                for cell in row.findall(f"{_DOCX_NS}tc"):
                    cell_parts = [
                        txt
                        for p in cell.findall(f"{_DOCX_NS}p")
                        if (txt := _collect_docx_paragraph_text(p))
                    ]
                    cells.append(" ".join(cell_parts))
                if any(cells):
                    blocks.append(" | ".join(cells))
    return "\n\n".join(blocks)


def extract_text_from_upload(
    *,
    filename: str,
    raw_bytes: bytes,
    max_bytes: int,
) -> ExtractedDocument:
    """Извлекает, нормализует и проверяет текст файла (.md/.txt/.pdf/.docx)."""
    safe_name, fmt = _sanitize_filename(filename)
    if len(raw_bytes) > max_bytes:
        raise AppError(
            code="PAYLOAD_TOO_LARGE",
            message="Размер загружаемого файла превышает допустимый лимит",
            status_code=413,
        )
    if not raw_bytes:
        raise AppError(
            code="EMPTY_FILE_CONTENT",
            message="Загруженный файл пуст",
            status_code=422,
        )

    if fmt in {"md", "txt"}:
        raw_text = _extract_plain_text(raw_bytes)
    elif fmt == "pdf":
        raw_text = _extract_pdf_text(raw_bytes)
    else:
        raw_text = _extract_docx_text(raw_bytes)

    normalized = _normalize_extracted_text(raw_text)
    if not normalized:
        raise AppError(
            code="EMPTY_FILE_CONTENT",
            message="В файле не удалось найти текстовое содержимое",
            status_code=422,
        )

    truncated = len(normalized) > MAX_EXTRACTED_CHARS
    final_text = normalized[:MAX_EXTRACTED_CHARS]
    pii_detected = redact_pii(final_text) != final_text

    return ExtractedDocument(
        source_filename=safe_name,
        source_format=fmt,
        text=final_text,
        extracted_chars=len(final_text),
        truncated=truncated,
        pii_detected=pii_detected,
    )


async def import_material_file(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    project_id: str,
    owner_id: str,
    filename: str,
    raw_bytes: bytes,
    title: str | None = None,
    kind: MaterialKind = "note",
    status: MaterialStatus = "conducted",
    plan_action_ref: str | None = None,
    redact_pii_on_import: bool = False,
) -> MaterialImportOut:
    """Импортирует файл как новый материал проекта (с FTS5-синхронизацией и проверкой PII)."""
    async with _IMPORT_PARSE_SEMAPHORE:
        try:
            async with asyncio.timeout(_IMPORT_PARSE_TIMEOUT_S):
                extracted = await asyncio.to_thread(
                    extract_text_from_upload,
                    filename=filename,
                    raw_bytes=raw_bytes,
                    max_bytes=settings.max_import_file_bytes,
                )
        except TimeoutError as exc:
            raise AppError(
                code="FILE_PARSE_TIMEOUT",
                message="Превышено время разбора загруженного файла",
                status_code=422,
            ) from exc
    resolved_title = (title or "").strip() or PurePath(extracted.source_filename).stem.strip()
    if not resolved_title:
        resolved_title = extracted.source_filename
    resolved_title = resolved_title[:255]

    saved_content = redact_pii(extracted.text) if redact_pii_on_import else extracted.text
    truncated = extracted.truncated
    if len(saved_content) > MAX_EXTRACTED_CHARS:
        saved_content = saved_content[:MAX_EXTRACTED_CHARS]
        truncated = True
    cleaned_ref = (plan_action_ref or "").strip()[:255] or None
    pii_warning = _PII_WARNING_RU if extracted.pii_detected and not redact_pii_on_import else None

    material = await create_material(
        session_factory=session_factory,
        project_id=project_id,
        owner_id=owner_id,
        payload=MaterialCreate(
            title=resolved_title,
            kind=kind,
            status=status,
            content=saved_content,
            plan_action_ref=cleaned_ref,
        ),
        settings=settings,
    )
    return MaterialImportOut(
        material=material,
        source_filename=extracted.source_filename,
        source_format=extracted.source_format,
        extracted_chars=len(saved_content),
        truncated=truncated,
        pii_detected=extracted.pii_detected,
        pii_redacted=bool(redact_pii_on_import and extracted.pii_detected),
        pii_warning=pii_warning,
    )
