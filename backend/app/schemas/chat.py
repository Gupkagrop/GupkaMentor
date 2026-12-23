"""Pydantic v2 DTO для свободного личного ИИ-чата (/chat)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.ai_limits import MAX_MESSAGE_CHARS
from app.schemas.material import ImportSourceFormat

ChatMessageRole = Literal["user", "assistant"]

DEFAULT_CHAT_TITLE = "Новый чат"
MAX_CHAT_ATTACHMENTS = 3
MAX_CHAT_ATTACHMENT_CHARS = 40_000
MAX_CHAT_SYSTEM_PROMPT_CHARS = 4_000
MAX_CHAT_MESSAGE_CHARS = MAX_MESSAGE_CHARS


class ChatAttachmentMeta(BaseModel):
    """Безопасные метаданные прикреплённого к сообщению файла (без исходных байт)."""

    filename: str = Field(min_length=1, max_length=255)
    source_format: ImportSourceFormat
    extracted_chars: int = Field(ge=0)
    truncated: bool = False
    pii_redacted: bool = False


class ChatAttachmentInput(BaseModel):
    """Извлечённый и очищенный от PII текст файла, передаваемый в ход чата."""

    filename: str = Field(min_length=1, max_length=255)
    source_format: ImportSourceFormat
    content: str = Field(min_length=1, max_length=MAX_CHAT_ATTACHMENT_CHARS)
    truncated: bool = False
    pii_redacted: bool = False


class ChatExtractOut(BaseModel):
    """Ответ загрузки и извлечения текста файла для прикрепления к сообщению чата."""

    filename: str
    source_format: ImportSourceFormat
    content: str
    extracted_chars: int = Field(ge=0)
    truncated: bool = False
    pii_detected: bool = False
    pii_redacted: bool = False


class ChatThreadCreate(BaseModel):
    """Запрос создания нового личного треда чата."""

    title: str | None = Field(default=None, max_length=255)
    linked_project_id: str | None = Field(default=None, max_length=36)
    system_prompt: str = Field(default="", max_length=MAX_CHAT_SYSTEM_PROMPT_CHARS)


class ChatThreadUpdate(BaseModel):
    """Запрос обновления заголовка, системной инструкции или привязки проекта."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    linked_project_id: str | None = Field(default=None, max_length=36)
    system_prompt: str | None = Field(default=None, max_length=MAX_CHAT_SYSTEM_PROMPT_CHARS)


class ChatMessageOut(BaseModel):
    """Сообщение свободного ИИ-чата."""

    id: str
    thread_id: str
    role: ChatMessageRole
    content: str
    attachments_meta: list[ChatAttachmentMeta] = Field(default_factory=list)
    model_id: str | None = None
    client_message_id: str | None = None
    my_rating: Literal["up", "down"] | None = None
    created_at: datetime


class ChatThreadOut(BaseModel):
    """Краткая карточка треда свободного ИИ-чата."""

    id: str
    title: str
    linked_project_id: str | None = None
    linked_project_title: str | None = None
    project_access_lost: bool = False
    system_prompt: str = ""
    message_count: int = 0
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime


class ChatThreadDetailOut(BaseModel):
    """Тред свободного ИИ-чата вместе с сообщениями."""

    thread: ChatThreadOut
    messages: list[ChatMessageOut] = Field(default_factory=list)


class ChatSendRequest(BaseModel):
    """Запрос отправки сообщения в существующий тред чата."""

    content: str = Field(min_length=1, max_length=MAX_CHAT_MESSAGE_CHARS)
    client_message_id: str | None = Field(default=None, min_length=1, max_length=64)
    attachments: list[ChatAttachmentInput] = Field(
        default_factory=list, max_length=MAX_CHAT_ATTACHMENTS
    )


class ChatFirstMessageRequest(ChatSendRequest):
    """Атомарное создание треда и отправка первого сообщения."""

    title: str | None = Field(default=None, max_length=255)
    linked_project_id: str | None = Field(default=None, max_length=36)
    system_prompt: str = Field(default="", max_length=MAX_CHAT_SYSTEM_PROMPT_CHARS)


class ChatSendResponse(BaseModel):
    """Результат выполненного хода свободного ИИ-чата."""

    thread: ChatThreadOut
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut
    project_access_lost: bool = False
