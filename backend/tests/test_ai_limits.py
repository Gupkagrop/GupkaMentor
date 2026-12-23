"""Границы сообщений и контекста ИИ."""

import pytest
from pydantic import ValidationError

from app.schemas.chat import ChatFirstMessageRequest, ChatSendRequest
from app.schemas.dialog import AIEnvelope, FirstMessageRequest, SendMessageRequest
from app.schemas.workspace import WorkspaceState
from app.services.chat import _build_wire_messages
from app.storage.models import ChatMessage


def test_message_and_autosave_boundaries() -> None:
    """Максимальное сообщение проходит автосохранение без потери текста."""
    text = "Я" * 16_000
    for model in (
        ChatFirstMessageRequest,
        ChatSendRequest,
        FirstMessageRequest,
        SendMessageRequest,
    ):
        data = {"client_message_id": "turn", "content": text}
        if issubclass(model, SendMessageRequest):
            data["mode"] = "general"
        if model is FirstMessageRequest:
            data["dialog_id"] = "0b71323f-0eed-4d24-9ad5-49c4632a27cf"
        assert model.model_validate(data).content == text
        with pytest.raises(ValidationError):
            model.model_validate({**data, "content": text + "!"})
    assert WorkspaceState(trainer_draft=text).trainer_draft == text
    assert AIEnvelope(mode="general", reply=text).reply == text
    with pytest.raises(ValidationError):
        WorkspaceState(trainer_draft=text + "!")
    with pytest.raises(ValidationError):
        AIEnvelope(mode="general", reply=text + "!")


def test_chat_context_keeps_recent_pairs_and_current_message() -> None:
    """Убираем старые пары только из запроса, сохраняя актуальный вопрос целиком."""
    history = [
        ChatMessage(role=role, content=str(i) * 16_000)
        for i in range(5)
        for role in ("user", "assistant")
    ]
    text = "Я" * 16_000
    messages = _build_wire_messages(
        thread_system_prompt="",
        project_context_block=None,
        history=history,
        user_text=text,
        attachments_block="",
    )
    assert [m["content"] for m in messages[1:-1]] == [m.content for m in history[-4:]]
    assert messages[-1] == {"role": "user", "content": text}
    assert len(history) == 10
