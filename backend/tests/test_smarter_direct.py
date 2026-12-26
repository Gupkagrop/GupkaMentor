"""Повтор полного черновика не тратит ход на необязательное чтение."""

from app.agent.runner import _direct_smarter
from app.llm.base import LLMRequest


def test_direct_smarter_scope() -> None:
    req = LLMRequest(
        "p", "d", "smarter", "Сформируй заново семь полей SMARTER. С 18 до 6 часов за 4 недели"
    )
    assert _direct_smarter(req)
    req.requested_material_ids = ["m"]
    assert not _direct_smarter(req)
    req.requested_material_ids = []
    req.active_field = "specific"
    assert not _direct_smarter(req)
    req.active_field = None
    req.user_message += " по материалам исследования"
    assert not _direct_smarter(req)
    req.user_message = "Как собрать 7 полей?"
    assert not _direct_smarter(req)
    req.mode = "general"
    req.user_message = "Заполни 7 полей SMARTER за 4 недели"
    assert not _direct_smarter(req)
