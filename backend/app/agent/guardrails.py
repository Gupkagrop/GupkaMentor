"""Проверки черновика и утверждений в итоговом ответе агента."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any, Final

from app.agent.policies import (
    _SMARTER_FIELD_LABELS,
    _SMARTER_PROXY_OR_EXPLAIN_RE,
    _SMARTER_READY_DRAFT_RE,
    _analyze_smarter_field_request,
    _analyze_target_mode_request,
)
from app.agent.tools import ToolContext
from app.llm.base import LLMRequest
from app.llm.prompts import SMARTER_SUFFICIENT_METRIC_RE, count_consecutive_smarter_turns
from app.schemas.dialog import AIEnvelope

_DRAFT_CLAIM = re.compile(
    r"\bчерновик(?:\s+(?!(?:не|будет|если|когда|может)\b)[\w«»–-]+){0,4}"
    r"\s+(?:создан|сформирован|подготовлен|готов)\b"
    r"|\b(?:создал[аи]?|сформировал[аи]?|подготовил[аи]?|вот готовый)\s+черновик\b",
    re.IGNORECASE,
)
_TEXT_ONLY_PROPOSAL_CLAIM = re.compile(
    r"(?:предлагаю|пример)\s+(?:такой\s+|следующ\w*\s+|рабоч\w*\s+)?"
    r"(?:пункт|формулировк\w*|вариант)\s+(?:для\s+)?(?:блока|поля)\b",
    re.IGNORECASE,
)
_SMARTER_SUFFICIENT_REPLY_RE = re.compile(
    r"(?:дальнейш\w*\s+)?уточнени[йя]\s+не\s+требу"
    r"|достаточно\s+конкретн"
    r"|цель\s+(?:уже\s+)?сформулирована"
    r"|(?:все\s+)?критери[ия]\s+(?:определен|сформулирован|задан|указан)\w*"
    r"|можно\s+(?:зафиксировать|сформировать\s+черновик|добавить\s+в\s+черновик)",
    re.IGNORECASE,
)
_SMARTER_INVALID_PREMISE_REPLY_RE = re.compile(
    r"не\s+(?:измеря[ею]т|доказыва[ею]т|подтвержда[ею]т|отража[ею]т|показыва[ею]т|проверя[ею]т|заменя[ею]т|связан[аоы]?\s+с"
    r"|явля[ею]тся\s+(?:доказательств|метрик|критери|факт|показател))"
    r"|нельзя\s+(?:записать|принять|считать|использовать)[^.!?\n]{0,35}(?:факт|метрик|доказательств|критери)"
    r"|ложн\w*\s+предпосылк|нерелевантн\w*\s+(?:метрик|показател|прокси)|подмен\w*\s+(?:метрик|показател|факт)",
    re.IGNORECASE,
)
_NO_DRAFT_REASON = re.compile(
    r"недостаточно|не хватает|нехватк|без (?:данных|материалов|источников)"
    r"|нет\b[^.!?\n]{0,40}\b(?:данных|материалов|источников)"
    r"|(?:материал|источник)\w*[^.!?\n]{0,25}(?:отсутству|не найден|не загружен|не содерж)"
    r"|не\s+(?:могу|могу помочь|буду|удалось|готов|смогу)|отказываюсь"
    r"|\b(?:cannot|can't|insufficient|no (?:materials|sources|data))\b",
    re.IGNORECASE,
)
_DRAFT_REQUEST = re.compile(r"\b(?:черновик[аи]?|draft)\b", re.IGNORECASE)
_DRAFT_ACTION = re.compile(
    r"\b(?:подготов\w*|состав\w*|сдела\w*|созда\w*|предлож\w*|добав\w*"
    r"|сформиру\w*|пересобер\w*|пересобра\w*|дай(?:те)?|верни(?:те)?|нужен|хочу|можно|prepare|create|generate)\b",
    re.IGNORECASE,
)
_FIELD_ACTION = re.compile(r"\b(?:сформулиру\w*|уточни\w*|formulate|refine)\b", re.IGNORECASE)
_RESEARCH_CONCLUSIONS_REQUEST = re.compile(
    r"\b(?:проанализиру[а-яё]*|разбер[а-яё]*"
    r"|(?:сформиру[а-яё]*|подготов[а-яё]*|состав[а-яё]*|сдела[а-яё]*|провед[а-яё]*|собери(?:те)?|обнов[а-яё]*|пересобер[а-яё]*)"
    r"\s+(?:(?:основные|краткие|итоговые|полный|повторный|новый)\s+)?(?:вывод[а-яё]*|итог[а-яё]*|анализ[а-яё]*))\b",
    re.IGNORECASE,
)
_NO_DRAFT_REQUEST = re.compile(
    r"\bбез черновика\b|\bне\s+(?:нужен|состав\w*|подготов\w*|созда\w*|дела\w*)",
    re.IGNORECASE,
)
_ALREADY_SAVED_REASON = re.compile(
    r"\bуже\s+(?:сохран[её]н\w*|добавлен\w*|зафиксирован\w*|внес[её]н\w*|учт[её]н\w*|отраж[её]н\w*|присутству\w*|есть\b)"
    r"|(?:новых|дополнительных)\s+(?:фактов|выводов|данных|наблюдений)\s+(?:нет|не\s+(?:выявлено|обнаружено|найдено))"
    r"|(?:вывод\w*|анализ)\s+(?:оста[её]тся\s+актуальн|не\s+требует\s+(?:изменений|дополнений))",
    re.IGNORECASE,
)
_FALSE_UNREAD_CLAIM = re.compile(
    r"(?:не\s+удалось[^.!?\n]{0,45}(?:прочита|загрузи|получи|откры)"
    r"|(?:материал|источник)\w*[^.!?\n]{0,30}(?:не\s+удалось|не\s+найден|не\s+загружен|отсутству))",
    re.IGNORECASE,
)
_MATERIAL_CODE_MENTION_RE = re.compile(r"\b([MR]\d{2,4})\b", re.IGNORECASE)


def _requested_conducted_codes(request: LLMRequest) -> list[str]:
    """Возвращает коды проведённых непустых материалов, явно задействованных в запросе."""
    conducted_set = {
        item.code.strip().upper()
        for item in request.available_materials
        if item.status != "planned" and item.chars > 0 and item.code.strip()
    }
    if not conducted_set:
        return []
    requested = [
        code.strip().upper()
        for code in request.requested_material_ids
        if code.strip() and code.strip().upper() in conducted_set
    ]
    if requested:
        return list(dict.fromkeys(requested))
    if request.mode == "research_analysis":
        mentioned = [
            match.upper()
            for match in _MATERIAL_CODE_MENTION_RE.findall(request.user_message)
            if match.upper() in conducted_set
        ]
        return list(dict.fromkeys(mentioned))
    return []


def _has_context(value: object) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_has_context(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_context(item) for item in value)
    return False


def _saved_finding_source_codes(findings: object) -> set[str]:
    codes: set[str] = set()
    if not isinstance(findings, list):
        return codes
    for item in findings:
        if not isinstance(item, dict):
            continue
        raw_ids = item.get("cited_source_ids")
        if isinstance(raw_ids, list):
            for raw in raw_ids:
                if isinstance(raw, str) and raw.strip():
                    codes.add(raw.strip().upper())
    return codes


def _all_sources_already_covered(
    findings: object,
    conducted_needed: list[str],
    read_codes: set[str],
) -> bool:
    if not _has_context(findings):
        return False
    saved_codes = _saved_finding_source_codes(findings)
    normalized_read = {code.strip().upper() for code in read_codes if code.strip()}
    if conducted_needed:
        return all(code in normalized_read and code in saved_codes for code in conducted_needed)
    if normalized_read:
        return all(code in saved_codes for code in normalized_read)
    return True


_SMARTER_PLANNED_MARKER_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:запланирован\w*"
    r"|ещ[её]\s+не\s+проведен\w*"
    r"|не\s+проведен\w*"
    r"|предсто\w+\s+(?:провести|провер\w*|испыта\w*)"
    r"|будущ\w+\s+(?:испытан\w*|проверк\w*|тест\w*|замер\w*))\b",
    re.IGNORECASE,
)
_SMARTER_COMPLETED_FACT_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:проведено|проведены|выполнены|испытания\s+прошли|подтверждено\s+испытаниями)\b",
    re.IGNORECASE,
)
_SMARTER_COMPLETED_NEG_OR_FUTURE_PREFIX_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:^|[\s«\"'(])(?:не|ещ[её]\s+не|будут|будет|быть"
    r"|должн[оы]\s+быть|могут\s+быть|может\s+быть)\s+$",
    re.IGNORECASE,
)


def _iter_str_values(value: object) -> Iterable[str]:
    if isinstance(value, str):
        if value:
            yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_str_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_str_values(item)


def _has_completed_fact_assertion(text: str) -> bool:
    return any(
        not _SMARTER_COMPLETED_NEG_OR_FUTURE_PREFIX_RE.search(text[: match.start()])
        for match in _SMARTER_COMPLETED_FACT_RE.finditer(text)
    )


def _has_smarter_planned_as_fact(
    draft_summary: str, draft_patch: object, request: LLMRequest
) -> bool:
    input_texts = [
        request.user_message,
        *_iter_str_values(request.current_artifact_data),
        *_iter_str_values(request.history),
    ]
    if not any(_SMARTER_PLANNED_MARKER_RE.search(text) for text in input_texts):
        return False
    draft_texts = [draft_summary, *_iter_str_values(draft_patch)]
    return any(_has_completed_fact_assertion(text) for text in draft_texts)


def _has_new_research_finding(patch: object, current_artifact_data: dict[str, Any]) -> bool:
    """Проверяет, содержит ли patch research_analysis новый или изменённый finding."""
    if not isinstance(patch, dict):
        return False
    new_findings = patch.get("findings")
    if not isinstance(new_findings, list) or not new_findings:
        return False
    old_findings = current_artifact_data.get("findings")
    old_by_id: dict[str, str] = {}
    if isinstance(old_findings, list):
        for item in old_findings:
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip():
                old_by_id[item["id"].strip()] = json.dumps(item, sort_keys=True, ensure_ascii=False)
    for item in new_findings:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("id")
        item_id = raw_id.strip() if isinstance(raw_id, str) else ""
        if not item_id or item_id not in old_by_id:
            return True
        if old_by_id[item_id] != json.dumps(item, sort_keys=True, ensure_ascii=False):
            return True
    return False


def _draft_violation(
    envelope: AIEnvelope,
    request: LLMRequest,
    ctx: ToolContext,
    *,
    skip_required: bool,
    materials_tool_called: bool = False,
) -> str | None:
    conflict_mode, multi_targets = _analyze_target_mode_request(request.user_message, request.mode)
    if conflict_mode is not None or multi_targets:
        return None
    if request.mode == "smarter" and request.active_field in _SMARTER_FIELD_LABELS:
        conflict_field, multi_fields = _analyze_smarter_field_request(
            request.user_message, request.active_field
        )
        if conflict_field is not None or multi_fields:
            return None
    draft = envelope.draft
    active_field = request.active_field
    if draft is not None:
        if active_field and draft.scope == "field" and draft.target_field != active_field:
            return "DRAFT_TARGET_FIELD_MISMATCH"
        if request.mode == "smarter" and _has_smarter_planned_as_fact(
            draft.summary, draft.patch, request
        ):
            return "SMARTER_PLANNED_AS_FACT"
        if (
            request.mode == "research_analysis"
            and not ctx.read_source_slices
            and _has_new_research_finding(draft.patch, request.current_artifact_data)
        ):
            return "MATERIALS_READ_REQUIRED"
        return None
    if request.mode == "general" or skip_required or request.style == "consultant":
        return None

    conducted_needed = _requested_conducted_codes(request)
    if (
        request.style == "autonomous"
        and conducted_needed
        and not materials_tool_called
        and not ctx.read_source_slices
    ):
        return "MATERIALS_READ_REQUIRED"

    smarter_step_four = (
        request.mode == "smarter"
        and (
            request.smarter_consecutive_turns
            if request.smarter_consecutive_turns is not None
            else count_consecutive_smarter_turns(request.history)
        )
        >= 3
    )
    if request.style == "autonomous":
        if not _NO_DRAFT_REQUEST.search(request.user_message) and not _NO_DRAFT_REASON.search(
            envelope.reply
        ):
            return "DRAFT_REQUIRED"
        return None
    has_loaded_needed = bool(ctx.read_source_slices) and (
        not conducted_needed or all(code in ctx.read_source_slices for code in conducted_needed)
    )
    if (
        request.mode == "research_analysis" or bool(request.requested_material_ids)
    ) and _FALSE_UNREAD_CLAIM.search(envelope.reply):
        if conducted_needed and not materials_tool_called and not ctx.read_source_slices:
            return "MATERIALS_READ_REQUIRED"
        if has_loaded_needed:
            return "DRAFT_REQUIRED"

    has_text_proposal = _DRAFT_CLAIM.search(envelope.reply) or _TEXT_ONLY_PROPOSAL_CLAIM.search(
        envelope.reply
    )
    if (
        request.mode != "smarter"
        and active_field
        and not _NO_DRAFT_REQUEST.search(request.user_message)
        and not _NO_DRAFT_REASON.search(envelope.reply)
        and has_text_proposal
    ):
        return "DRAFT_REQUIRED"
    if (
        request.mode != "smarter"
        and active_field
        and has_loaded_needed
        and not _NO_DRAFT_REQUEST.search(request.user_message)
        and not _NO_DRAFT_REASON.search(envelope.reply)
        and _FIELD_ACTION.search(request.user_message)
        and not (
            request.mode == "research_analysis" and _ALREADY_SAVED_REASON.search(envelope.reply)
        )
    ):
        return "DRAFT_REQUIRED"

    has_question_for_user = bool(envelope.questions) or "?" in envelope.reply
    ready_draft_requested = _SMARTER_READY_DRAFT_RE.search(request.user_message)
    proxy_or_explain_requested = _SMARTER_PROXY_OR_EXPLAIN_RE.search(request.user_message)
    is_sufficient_metric = bool(
        SMARTER_SUFFICIENT_METRIC_RE.search(request.user_message) and not proxy_or_explain_requested
    )
    if (
        request.mode == "smarter"
        and not smarter_step_four
        and not ready_draft_requested
        and _SMARTER_INVALID_PREMISE_REPLY_RE.search(envelope.reply)
    ):
        return None

    if (
        smarter_step_four
        and has_question_for_user
        and (
            proxy_or_explain_requested
            or "?" in request.user_message
            or _SMARTER_INVALID_PREMISE_REPLY_RE.search(envelope.reply)
        )
        and not ready_draft_requested
        and not _DRAFT_REQUEST.search(request.user_message)
        and not is_sufficient_metric
    ):
        return None
    if (
        smarter_step_four
        and not _NO_DRAFT_REQUEST.search(request.user_message)
        and not _NO_DRAFT_REASON.search(envelope.reply)
    ):
        return "DRAFT_REQUIRED"
    if (
        request.mode == "smarter"
        and "?" not in request.user_message
        and not _NO_DRAFT_REQUEST.search(request.user_message)
        and not _NO_DRAFT_REASON.search(envelope.reply)
        and is_sufficient_metric
    ):
        return "DRAFT_REQUIRED"
    if (
        request.mode == "smarter"
        and not envelope.questions
        and "?" not in envelope.reply
        and not _NO_DRAFT_REQUEST.search(request.user_message)
        and not _NO_DRAFT_REASON.search(envelope.reply)
        and _SMARTER_SUFFICIENT_REPLY_RE.search(envelope.reply)
    ):
        return "DRAFT_REQUIRED"

    if (
        request.mode == "smarter"
        and ready_draft_requested
        and not _NO_DRAFT_REQUEST.search(request.user_message)
        and not _NO_DRAFT_REASON.search(envelope.reply)
    ):
        return "DRAFT_REQUIRED"
    if envelope.questions:
        return None
    if (
        request.mode == "smarter"
        and "?" in envelope.reply
        and not ready_draft_requested
        and not _DRAFT_REQUEST.search(request.user_message)
    ):
        return None
    if (
        request.mode == "research_analysis"
        and _all_sources_already_covered(
            request.current_artifact_data.get("findings"),
            conducted_needed,
            set(ctx.read_source_slices.keys()),
        )
        and _ALREADY_SAVED_REASON.search(envelope.reply)
    ):
        return None
    if _NO_DRAFT_REASON.search(envelope.reply):
        return None
    if _DRAFT_CLAIM.search(envelope.reply):
        return "DRAFT_REQUIRED"
    user_message = request.user_message
    if _NO_DRAFT_REQUEST.search(user_message):
        return None
    explicit = (
        _DRAFT_REQUEST.fullmatch(user_message.strip(" .!?"))
        or (_DRAFT_REQUEST.search(user_message) and _DRAFT_ACTION.search(user_message))
        or (active_field and _FIELD_ACTION.search(user_message))
        or (
            request.mode == "research_analysis"
            and _RESEARCH_CONCLUSIONS_REQUEST.search(user_message)
        )
    )
    if (
        (request.mode == "research_analysis" or bool(request.requested_material_ids))
        and conducted_needed
        and not materials_tool_called
        and not ctx.read_source_slices
        and explicit
    ):
        return "MATERIALS_READ_REQUIRED"
    if (
        request.requested_material_ids or request.mode == "research_analysis"
    ) and not ctx.read_source_slices:
        return None
    if explicit and (
        ctx.read_source_slices
        or _has_context(request.current_artifact_data)
        or _has_context(request.project_description)
        or request.history
        or _has_context(request.onboarding)
        or (request.mode == "smarter" and _SMARTER_READY_DRAFT_RE.search(user_message))
    ):
        return "DRAFT_REQUIRED"
    if request.mode == "smarter" and active_field and request.history and "?" not in user_message:
        return "DRAFT_REQUIRED"
    return None
