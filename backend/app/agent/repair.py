"""Подсказки для исправления ответа и формат JSON для синтеза."""

from __future__ import annotations

import json
import re
from typing import Any, Final

from app.agent.tools import ToolContext
from app.core.errors import AppError
from app.llm.parser import EvidenceQuoteMismatch
from app.llm.prompts import wrap_untrusted_data
from app.schemas.dialog import AIEnvelope

_STATIC_SECURITY_REPAIR_HINT: Final[str] = (
    "Удали из ответа любые внутренние технические идентификаторы и верни ровно один валидный "
    "JSON-объект по контракту AIEnvelope."
)


def _append_final_repair_hint(message: str, repair_attempt: int) -> str:
    if repair_attempt >= 2:
        return (
            f"{message} Последняя попытка: верни максимально короткий валидный JSON-объект "
            "AIEnvelope без лишнего текста."
        )
    return message


def _build_safe_repair_message(
    error: AppError,
    ctx: ToolContext,
    active_field: str | None,
    *,
    conducted_codes_to_read: list[str] | None = None,
    repair_attempt: int = 1,
) -> str:
    """Формирует безопасную подсказку на шаг repair без утечки сырых текстов и секретов."""
    if isinstance(error, EvidenceQuoteMismatch):
        snippet = ctx.read_source_slices.get(error.source_id, "")[:180]
        if snippet.strip():
            # При повторном синтезе модель может испортить цитату из другого источника.
            snippets = [
                (code, text[:180])
                for code, text in ctx.read_source_slices.items()
                if code != error.source_id and code in error.cited_source_ids and text[:180].strip()
            ][:5]
            snippets.append((error.source_id, snippet))
            examples = "\n".join(
                wrap_untrusted_data(
                    code, json.dumps(text, ensure_ascii=False), nonce=ctx.turn_nonce
                )
                for code, text in snippets
            )
            return _append_final_repair_hint(
                "Для evidence_quotes скопируй из текста нужного source_id короткую непрерывную "
                "фразу дословно. Сохрани буквы, регистр, кавычки и тире. Не добавляй многоточие, "
                "пунктуацию или другие слова. Проверь каждую цитату по её источнику. "
                "Верни полный JSON-объект AIEnvelope с непустой строкой reply, "
                f"исправленной evidence_quotes и запрошенным draft.\n{examples}",
                repair_attempt,
            )
    reason = error.details.get("reason") if error.details else None
    violations_list = error.details.get("violations") if isinstance(error.details, dict) else None
    if conducted_codes_to_read:
        codes_json = json.dumps(conducted_codes_to_read, ensure_ascii=False)
        return _append_final_repair_hint(
            f"Запрошенные проведённые материалы уже доступны в каталоге проекта ({codes_json}). "
            f"Сначала вызови инструмент get_materials(source_ids={codes_json}) в текущем ходе, "
            "дождись текста и затем верни один валидный JSON-объект AIEnvelope с дословной "
            "цитатой в evidence_quotes и применимым draft (либо при отсутствии новых фактов "
            "явно напиши в reply, что вывод по этому источнику уже сохранён).",
            repair_attempt,
        )
    if reason == "list_diff_guard":
        story_map_hint = (
            " Для User Story Map возьми roles из current_artifact, сохрани все три уровня "
            "roles → goals → tasks и скопируй точные значения всех полей соседних узлов. "
            'Для точечной правки верни scope="field", target_field="roles" и patch только с roles.'
            if ctx.mode == "story_map"
            else ""
        )
        return _append_final_repair_hint(
            "Черновик нарушил сохранность уже сохранённого списка в current_artifact. "
            "Обязательно сохрани все существующие элементы и их точные id из current_artifact "
            "в исходном порядке (не удаляй и не меняй больше одного существующего элемента), "
            "а новые пункты добавь в конец с новым уникальным id. "
            "Верни полный JSON-объект AIEnvelope с непустым reply, дословными цитатами и draft."
            f"{story_map_hint}",
            repair_attempt,
        )
    if violations_list and "SMARTER_PLANNED_AS_FACT" in violations_list:
        target_hint = (
            f' Сохрани scope="field", target_field={json.dumps(active_field)} '
            "и единственный соответствующий ключ в patch."
            if active_field
            else ""
        )
        return _append_final_repair_hint(
            "Запланированные или ещё не проведённые испытания нельзя записывать в draft как "
            "уже свершившиеся факты («проведено», «выполнены», «испытания прошли»). "
            "Перепиши summary и patch в будущей или плановой форме (например, «запланированы», "
            "«предстоит провести», «будут проведены»), сохранив указанное количество испытаний "
            "и срок."
            f"{target_hint} Верни полный валидный JSON-объект AIEnvelope.",
            repair_attempt,
        )
    if reason == "active_field_scope_mismatch" or (
        violations_list and "ACTIVE_FIELD_SCOPE_MISMATCH" in violations_list
    ):
        field_json = json.dumps(active_field)
        return _append_final_repair_hint(
            f"Сейчас выбрано конкретное поле SMARTER ({field_json}). "
            f'В объекте draft обязательно укажи "scope": "field", "target_field": {field_json} '
            f'и ровно один ключ {field_json} в "patch". '
            "Верни полный валидный JSON-объект AIEnvelope.",
            repair_attempt,
        )
    if reason == "target_id_mismatch" or (
        violations_list and "TARGET_ID_MISMATCH" in violations_list
    ):
        return _append_final_repair_hint(
            'Поле "target_id" в объекте draft должно точно совпадать со значением target_id '
            "из управляющих параметров хода. Верни полный валидный JSON-объект AIEnvelope.",
            repair_attempt,
        )
    if reason == "draft_post_validation" or (active_field and reason == "invalid_patch_keys"):
        target = (
            f'Используй scope="field", target_field={json.dumps(active_field)} '
            "и краткий target_label. "
            "Укажи ровно один ключ patch, совпадающий с target_field. "
            if active_field
            else ""
        )
        loaded_hint = (
            " Материалы этого хода уже загружены через get_materials; если в current_artifact "
            "уже есть элементы и их id, сохрани их в исходном порядке."
            if ctx.read_source_codes and not active_field
            else ""
        )
        smarter_scope_hint = (
            "scope='field'"
            if active_field
            else "scope='full' (заполнив подтверждённые поля SMARTER в patch)"
        )
        smarter_hint = (
            " В режиме smarter: если пользователь уже указал конкретные числа, сроки, "
            "объём выборки или состав команды, сразу зафиксируй их в применимом draft со "
            f"{smarter_scope_hint} и верни questions: []; "
            "если же предлагаешь значения по умолчанию "
            "на Ступени 4 или по просьбе команды — явно пометь их в reply как "
            "«вариант для обсуждения»."
            if ctx.mode == "smarter"
            else ""
        )
        return _append_final_repair_hint(
            "Верни полный JSON-объект AIEnvelope: сохрани непустую строку reply (1–2 предложения) "
            "и обязательно добавь применимый объект draft с непустыми summary и patch. "
            f"{target}"
            "Сохрани коды и дословные цитаты уже использованных источников."
            f"{loaded_hint}"
            f"{smarter_hint}",
            repair_attempt,
        )
    if violations_list and "MATERIALS_READ_REQUIRED" in violations_list:
        if not ctx.read_source_slices:
            return _append_final_repair_hint(
                "Нельзя добавлять новые выводы без чтения проведённого материала проекта. "
                'Сначала вызови get_materials для проведённого материала или верни "draft": null.',
                repair_attempt,
            )
        return _append_final_repair_hint(
            "Верни полный JSON-объект AIEnvelope на основе загруженных материалов, "
            "не утверждая, что доступный материал не удалось прочитать.",
            repair_attempt,
        )
    if error.code in {"LLM_INVALID_JSON", "OUTPUT_SECURITY_VIOLATION"} and isinstance(
        error.details, dict
    ):
        if error.details.get("reason") == "output_security_violation":
            return _append_final_repair_hint(_STATIC_SECURITY_REPAIR_HINT, repair_attempt)
        violations = error.details.get("violations")
        errors = error.details.get("errors")
        summary_parts: list[str] = []
        if isinstance(violations, list) and violations:
            safe_codes = [str(item) for item in violations[:6] if isinstance(item, str)]
            if safe_codes:
                summary_parts.append("Коды нарушений: " + ", ".join(safe_codes))
        clean_locs: list[str] = []
        loc_with_types: list[str] = []
        has_string_type_err = isinstance(violations, list) and "string_type" in violations
        has_extra_forbidden_err = isinstance(violations, list) and "extra_forbidden" in violations
        if isinstance(errors, list) and errors:
            for item in errors[:5]:
                if not isinstance(item, dict):
                    continue
                loc_str = ".".join(str(seg) for seg in item.get("loc", ()))
                if not loc_str:
                    continue
                clean_locs.append(loc_str)
                raw_type = str(item.get("type", "")).strip()
                if raw_type == "string_type":
                    has_string_type_err = True
                elif raw_type == "extra_forbidden":
                    has_extra_forbidden_err = True
                if re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", raw_type):
                    loc_with_types.append(f"{loc_str} ({raw_type})")
                else:
                    loc_with_types.append(loc_str)
            if loc_with_types:
                summary_parts.append("Поля схемы: " + ", ".join(loc_with_types))
        details_text = f" ({'; '.join(summary_parts)})" if summary_parts else ""
        reply_hint = ""
        draft_hint = ""
        type_hint = ""
        if error.details.get("reason") == "invalid_json":
            reply_hint = (
                'Экранируй кавычки внутри строк (\\" или используй «ёлочки») '
                "и заменяй переносы строк на \\n; не используй заголовки ###. "
            )
        if error.details.get("reason") == "schema_validation_error":
            reply_hint = (
                'Обязательно заполни корневое поле "reply" непустой строкой на русском '
                "(1–2 предложения), даже если возвращаешь draft. "
            )
            if any(loc == "draft" or loc.startswith("draft.") for loc in clean_locs):
                draft_hint = (
                    'Если возвращаешь "draft", обязательно заполни все обязательные поля, '
                    'включая непустой объект "patch"; если изменений нет, верни "draft": null. '
                )
            if has_string_type_err:
                type_hint += (
                    "Поля с ошибкой string_type должны быть простыми строками "
                    "(не массивами и не объектами). "
                )
            if has_extra_forbidden_err:
                type_hint += (
                    "Удали лишние ключи из объектов с ошибкой extra_forbidden, "
                    "оставив только разрешённые поля схемы. "
                )
        return _append_final_repair_hint(
            f"Предыдущий ответ нарушил формат JSON-конверта или проверку цитат{details_text}. "
            f"{reply_hint}"
            f"{draft_hint}"
            f"{type_hint}"
            "Верни строго один валидный JSON-объект AIEnvelope с дословными цитатами "
            "из уже прочитанных фрагментов и без лишнего текста.",
            repair_attempt,
        )

    if error.code == "SOURCE_NOT_IN_PROJECT":
        if not ctx.read_source_codes:
            if ctx.mode == "general":
                return _append_final_repair_hint(
                    'Верни полный JSON-объект AIEnvelope с "draft": null, '
                    '"cited_source_ids": [] и "evidence_quotes": []. '
                    "Опирайся на факты текущего запроса и результаты инструментов текущего хода. "
                    "Не указывай коды непрочитанных материалов и внутренние ключи модулей.",
                    repair_attempt,
                )
            return _append_final_repair_hint(
                'Верни полный JSON-объект AIEnvelope с "cited_source_ids": [] '
                'и "evidence_quotes": []. '
                "Опирайся на факты текущего запроса и результаты инструментов текущего хода. "
                "Сохрани запрошенный draft и непустой reply.",
                repair_attempt,
            )
        return _append_final_repair_hint(
            "Ты сослался на непрочитанный материал. Убери неподтверждённые source_id и цитаты "
            "или используй только коды из уже загруженных фрагментов, вернув валидный JSON.",
            repair_attempt,
        )

    return _append_final_repair_hint(_STATIC_SECURITY_REPAIR_HINT, repair_attempt)


def _safe_assistant_tool_call_arguments(raw_args: dict[str, Any] | str) -> dict[str, Any]:
    """Гарантирует dict для assistant.function_call.arguments в истории диалога."""
    if isinstance(raw_args, dict):
        return raw_args
    try:
        parsed = json.loads(raw_args)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _build_strict_envelope_response_format() -> dict[str, Any]:
    """Формирует OpenAI-совместимый JSON Schema response_format для шага синтеза."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "ai_envelope",
            "strict": True,
            "schema": AIEnvelope.model_json_schema(),
        },
    }
