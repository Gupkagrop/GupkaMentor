from datetime import UTC, datetime, timedelta

from app.agent.memory import (
    bounded_project_review_context,
    project_artifact_context,
    project_stage_context,
)
from app.storage.models import Artifact


def test_context_is_bounded_and_contains_versioned_source() -> None:
    artifacts = [
        Artifact(module_type="canvas", current_version=3, data_json={"problem": "x" * 800}),
        Artifact(module_type="smarter", current_version=2, data_json={"specific": "y" * 800}),
        Artifact(
            module_type="research_plan", current_version=0, data_json={"hypotheses": "ignored"}
        ),
    ]
    context = bounded_project_review_context(artifacts, max_total_chars=600)
    assert sum(len(item["content"]) for item in context) <= 600
    assert context[0]["source_mode"] == "smarter"
    assert context[0]["content"].startswith("v2 ")
    assert context[1]["source_mode"] == "canvas"
    assert context[1]["content"].startswith("v3 ")
    assert all(item["source_mode"] != "research_plan" for item in context)


def test_stage_summary_reflects_saved_versions_and_review_trigger() -> None:
    now = datetime.now(UTC)
    artifacts = [
        Artifact(module_type="ikr", current_version=2, status="done", updated_at=now, data_json={}),
        Artifact(
            module_type="research_plan",
            current_version=1,
            status="in_progress",
            updated_at=now - timedelta(days=1),
            data_json={},
        ),
    ]
    summary = project_stage_context(artifacts)
    assert "ikr: done, v2" in summary["content"]
    assert "research_plan: in_progress, v1, проверить после изменения ikr" in summary["content"]
    assert "Первый незавершённый этап: research_plan" in summary["content"]


def test_cached_context_keeps_versions_and_returned_values_isolated() -> None:
    artifact = Artifact(
        id="artifact-context-test",
        module_type="canvas",
        status="done",
        current_version=1,
        updated_at=datetime.now(UTC),
        data_json={"problem": "Первая версия"},
    )
    initial = project_artifact_context([artifact])
    assert "Первая версия" in initial[1]["content"]
    initial[1]["content"] = "Изменение вызывающей стороны"
    assert "Первая версия" in project_artifact_context([artifact])[1]["content"]
    artifact.current_version = 2
    artifact.data_json = {"problem": "Вторая версия"}
    assert "Вторая версия" in project_artifact_context([artifact])[1]["content"]
