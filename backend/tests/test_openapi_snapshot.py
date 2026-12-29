"""Snapshot-тест соответствия живого /openapi.json файлу contracts/openapi.json."""

import json

from fastapi import FastAPI

from app.export_openapi import default_openapi_path

_EXPECTED_ENDPOINTS: set[tuple[str, str]] = {
    ("GET", "/api/v1/projects/{project_id}/workspace-resources"),
    ("GET", "/api/v1/projects/{project_id}/artifacts"),
    ("GET", "/api/v1/projects/{project_id}/artifact-history"),
    ("GET", "/api/v1/projects/{project_id}/sprints/details"),
    ("GET", "/api/v1/health"),
    ("DELETE", "/api/v1/projects/{project_id}/personal-shares/{share_id}"),
    ("GET", "/api/v1/chat/threads/{thread_id}/branches"),
    ("GET", "/api/v1/projects/{project_id}/personal-shares"),
    ("GET", "/api/v1/shared-with-me"),
    ("GET", "/api/v1/shared-with-me/{share_id}"),
    ("POST", "/api/v1/chat/threads/{thread_id}/branches/{message_id}"),
    ("POST", "/api/v1/projects/{project_id}/personal-shares"),
    ("GET", "/api/v1/projects/{project_id}/approvals/history"),
    ("GET", "/api/v1/projects/{project_id}/approvals/owners"),
    ("GET", "/api/v1/projects/{project_id}/memory/impact"),
    ("POST", "/api/v1/projects/{project_id}/approvals/{module}/comments"),
    ("PUT", "/api/v1/projects/{project_id}/approvals/{module}/owner"),
    ("GET", "/api/v1/projects/{project_id}/approvals"),
    ("GET", "/api/v1/projects/{project_id}/memory/context"),
    ("GET", "/api/v1/projects/{project_id}/memory/decisions"),
    ("GET", "/api/v1/projects/{project_id}/memory/materials"),
    ("POST", "/api/v1/projects/{project_id}/approvals/{module}/decision"),
    ("PUT", "/api/v1/projects/{project_id}/approvals/{module}"),
    ("PUT", "/api/v1/projects/{project_id}/memory/materials/{material_id}"),
    ("GET", "/api/v1/auth/registration-policy"),
    ("POST", "/api/v1/auth/invitations"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/auth/me"),
    ("PATCH", "/api/v1/auth/me"),
    ("DELETE", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/me/password"),
    ("POST", "/api/v1/auth/password-reset/request"),
    ("POST", "/api/v1/auth/password-reset/confirm"),
    ("POST", "/api/v1/auth/me/email-verification/request"),
    ("POST", "/api/v1/auth/me/email-verification/confirm"),
    ("POST", "/api/v1/auth/me/email-change/request"),
    ("POST", "/api/v1/auth/me/email-change/confirm"),
    ("GET", "/api/v1/admin/users"),
    ("GET", "/api/v1/admin/users/{user_id}"),
    ("GET", "/api/v1/admin/metrics"),
    ("GET", "/api/v1/admin/insights"),
    ("GET", "/api/v1/admin/policy"),
    ("PUT", "/api/v1/admin/policy"),
    ("GET", "/api/v1/notifications/email-settings"),
    ("PUT", "/api/v1/notifications/email-settings"),
    ("PATCH", "/api/v1/projects/{project_id}/memory/{memory_id}"),
    ("GET", "/api/v1/projects/{project_id}/backlog-trash"),
    ("POST", "/api/v1/projects/{project_id}/backlog-trash/{item_id}/restore"),
    ("PUT", "/api/v1/projects/{project_id}/discussion/read"),
    ("PATCH", "/api/v1/projects/{project_id}/discussion/{note_id}"),
    ("PUT", "/api/v1/projects/{project_id}/discussion/subscription"),
    ("GET", "/api/v1/projects/{project_id}/discussion"),
    ("POST", "/api/v1/projects/{project_id}/discussion"),
    ("GET", "/api/v1/admin/triage"),
    ("GET", "/api/v1/admin/analytics/product"),
    ("GET", "/api/v1/admin/analytics/ai"),
    ("GET", "/api/v1/admin/audit"),
    ("GET", "/api/v1/admin/exports/{dataset}"),
    ("GET", "/api/v1/admin/feedback/reports"),
    ("PATCH", "/api/v1/admin/feedback/reports/{report_id}"),
    ("GET", "/api/v1/admin/feedback/ai"),
    ("GET", "/api/v1/admin/ops"),
    ("PATCH", "/api/v1/admin/ops"),
    ("GET", "/api/v1/admin/llm"),
    ("PUT", "/api/v1/admin/llm/policy"),
    ("PUT", "/api/v1/admin/llm/limits"),
    ("POST", "/api/v1/admin/llm/check"),
    ("PUT", "/api/v1/admin/llm/providers/{provider_id}"),
    ("PUT", "/api/v1/admin/llm/providers/{provider_id}/models"),
    ("DELETE", "/api/v1/admin/llm/providers/{provider_id}"),
    ("GET", "/api/v1/admin/announcements"),
    ("POST", "/api/v1/admin/announcements"),
    ("PATCH", "/api/v1/admin/announcements/{announcement_id}"),
    ("DELETE", "/api/v1/admin/announcements/{announcement_id}"),
    ("GET", "/api/v1/notifications"),
    ("GET", "/api/v1/notifications/banner"),
    ("GET", "/api/v1/notifications/unread-count"),
    ("GET", "/api/v1/notifications/feed"),
    ("PUT", "/api/v1/notifications/events/{event_id}/read"),
    ("PUT", "/api/v1/notifications/read-all"),
    ("PUT", "/api/v1/notifications/{announcement_id}/read"),
    ("GET", "/api/v1/projects/{project_id}/share"),
    ("PUT", "/api/v1/projects/{project_id}/share"),
    ("DELETE", "/api/v1/projects/{project_id}/share"),
    ("GET", "/api/v1/public/share/{token}"),
    ("PUT", "/api/v1/feedback/ai"),
    ("DELETE", "/api/v1/feedback/ai/{source}/{message_id}"),
    ("POST", "/api/v1/feedback/reports"),
    ("GET", "/api/v1/search"),
    ("PUT", "/api/v1/admin/users/{user_id}/ban"),
    ("DELETE", "/api/v1/admin/users/{user_id}/ban"),
    ("POST", "/api/v1/admin/users/{user_id}/revoke-sessions"),
    ("PUT", "/api/v1/admin/users/{user_id}/quota"),
    ("DELETE", "/api/v1/admin/users/{user_id}"),
    ("GET", "/api/v1/projects"),
    ("POST", "/api/v1/projects"),
    ("GET", "/api/v1/projects/templates"),
    ("GET", "/api/v1/projects/hub"),
    ("GET", "/api/v1/projects/recent-actions"),
    ("POST", "/api/v1/projects/demo"),
    ("POST", "/api/v1/projects/{project_id}/invite"),
    ("DELETE", "/api/v1/projects/{project_id}/invite"),
    ("GET", "/api/v1/projects/{project_id}/invite"),
    ("POST", "/api/v1/project-invites/join"),
    ("GET", "/api/v1/projects/{project_id}"),
    ("PATCH", "/api/v1/projects/{project_id}"),
    ("DELETE", "/api/v1/projects/{project_id}"),
    ("POST", "/api/v1/projects/{project_id}/open"),
    ("POST", "/api/v1/projects/{project_id}/archive"),
    ("POST", "/api/v1/projects/{project_id}/unarchive"),
    ("POST", "/api/v1/projects/{project_id}/duplicate"),
    ("PUT", "/api/v1/projects/{project_id}/onboarding"),
    ("GET", "/api/v1/projects/{project_id}/overview"),
    ("GET", "/api/v1/projects/{project_id}/recap"),
    ("GET", "/api/v1/projects/{project_id}/pulse"),
    ("GET", "/api/v1/projects/{project_id}/timeline"),
    ("GET", "/api/v1/users/me/tasks"),
    ("GET", "/api/v1/projects/{project_id}/backlog"),
    ("POST", "/api/v1/projects/{project_id}/backlog"),
    ("POST", "/api/v1/projects/{project_id}/backlog/reorder"),
    ("PATCH", "/api/v1/projects/{project_id}/backlog/{item_id}"),
    ("DELETE", "/api/v1/projects/{project_id}/backlog/{item_id}"),
    ("POST", "/api/v1/projects/{project_id}/backlog/{item_id}/agent-brief"),
    ("GET", "/api/v1/projects/{project_id}/sprints"),
    ("POST", "/api/v1/projects/{project_id}/sprints"),
    ("GET", "/api/v1/projects/{project_id}/sprints/{sprint_id}"),
    ("PATCH", "/api/v1/projects/{project_id}/sprints/{sprint_id}"),
    ("PUT", "/api/v1/projects/{project_id}/sprints/{sprint_id}/items"),
    ("POST", "/api/v1/projects/{project_id}/sprints/{sprint_id}/start"),
    ("POST", "/api/v1/projects/{project_id}/sprints/{sprint_id}/complete"),
    ("GET", "/api/v1/projects/{project_id}/team-reviews"),
    ("POST", "/api/v1/projects/{project_id}/team-reviews"),
    ("PATCH", "/api/v1/projects/{project_id}/team-reviews/{review_id}"),
    ("GET", "/api/v1/projects/{project_id}/members"),
    ("POST", "/api/v1/projects/{project_id}/members"),
    ("DELETE", "/api/v1/projects/{project_id}/members/{user_id}"),
    ("GET", "/api/v1/projects/{project_id}/workspace"),
    ("PUT", "/api/v1/projects/{project_id}/workspace"),
    ("GET", "/api/v1/users/me/preferences"),
    ("PUT", "/api/v1/users/me/preferences"),
    ("GET", "/api/v1/projects/{project_id}/materials"),
    ("POST", "/api/v1/projects/{project_id}/materials"),
    ("PATCH", "/api/v1/projects/{project_id}/materials/{material_id}"),
    ("GET", "/api/v1/projects/{project_id}/artifacts/{module}"),
    ("PUT", "/api/v1/projects/{project_id}/artifacts/{module}"),
    ("GET", "/api/v1/projects/{project_id}/artifacts/{module}/versions"),
    ("GET", "/api/v1/projects/{project_id}/artifacts/{module}/versions/{version}"),
    ("POST", "/api/v1/projects/{project_id}/artifacts/{module}/versions/{version}/restore"),
    ("GET", "/api/v1/projects/{project_id}/dialogs"),
    ("POST", "/api/v1/projects/{project_id}/dialogs"),
    ("POST", "/api/v1/projects/{project_id}/dialogs/first-message"),
    ("GET", "/api/v1/projects/{project_id}/dialogs/{dialog_id}"),
    ("GET", "/api/v1/projects/{project_id}/modules/{module}/dialog"),
    ("POST", "/api/v1/projects/{project_id}/dialogs/{dialog_id}/messages"),
    ("POST", "/api/v1/projects/{project_id}/drafts/{draft_id}/apply"),
    ("POST", "/api/v1/projects/{project_id}/drafts/{draft_id}/dismiss"),
    ("GET", "/api/v1/llm/config"),
    ("POST", "/api/v1/llm/byok/models"),
    ("GET", "/api/v1/projects/{project_id}/memory"),
    ("POST", "/api/v1/projects/{project_id}/memory"),
    ("DELETE", "/api/v1/projects/{project_id}/memory/{memory_id}"),
    ("POST", "/api/v1/projects/{project_id}/dialogs/first-message/stream"),
    ("POST", "/api/v1/projects/{project_id}/dialogs/{dialog_id}/messages/stream"),
    ("POST", "/api/v1/projects/{project_id}/materials/import"),
    ("GET", "/api/v1/projects/{project_id}/export"),
    ("GET", "/api/v1/chat/threads"),
    ("POST", "/api/v1/chat/threads"),
    ("POST", "/api/v1/chat/threads/first-message"),
    ("POST", "/api/v1/chat/threads/first-message/stream"),
    ("GET", "/api/v1/chat/threads/{thread_id}"),
    ("PATCH", "/api/v1/chat/threads/{thread_id}"),
    ("DELETE", "/api/v1/chat/threads/{thread_id}"),
    ("POST", "/api/v1/chat/extract"),
    ("POST", "/api/v1/chat/threads/{thread_id}/messages"),
    ("POST", "/api/v1/chat/threads/{thread_id}/messages/stream"),
}


def test_openapi_matches_committed_snapshot(app: FastAPI) -> None:
    """Проверяет снимок OpenAPI, формат ошибок и полный набор операций."""
    snapshot_path = default_openapi_path()
    assert snapshot_path.exists(), f"Не найден снимок OpenAPI: {snapshot_path}"

    committed_schema = json.loads(snapshot_path.read_text(encoding="utf-8"))
    live_schema = app.openapi()

    assert live_schema == committed_schema
    assert "ErrorResponse" in live_schema["components"]["schemas"]

    # P2: 429 ответы содержат заголовок Retry-After в схеме OpenAPI.
    health_429 = live_schema["paths"]["/api/v1/health"]["get"]["responses"]["429"]
    assert "Retry-After" in health_429["headers"]

    project_update_schema = live_schema["components"]["schemas"]["ProjectUpdate"]
    assert project_update_schema.get("required") in (None, [])
    for field_name in ("title", "description"):
        prop = project_update_schema["properties"][field_name]
        assert prop["type"] == "string"
        assert "anyOf" not in prop
        assert "default" not in prop

    material_update_schema = live_schema["components"]["schemas"]["MaterialUpdate"]
    assert material_update_schema.get("required") in (None, [])
    for field_name in ("title", "kind", "status", "content"):
        prop = material_update_schema["properties"][field_name]
        assert prop["type"] == "string"
        assert "anyOf" not in prop
        assert "default" not in prop
    for nullable_field in ("conducted_at", "plan_action_ref"):
        assert "default" not in material_update_schema["properties"][nullable_field]

    schemas = live_schema["components"]["schemas"]

    backlog_update_schema = schemas["BacklogItemUpdate"]
    assert backlog_update_schema.get("required") == ["expected_version"]
    for field_name in (
        "title",
        "item_type",
        "priority",
        "status",
        "epic",
        "executor",
        "executor_reason",
        "acceptance_criteria",
    ):
        prop = backlog_update_schema["properties"][field_name]
        assert "anyOf" not in prop
        assert "default" not in prop
        assert prop.get("type") != "null"
    for nullable_field in ("assignee_user_id", "estimate_hours", "story_points", "result_url"):
        assert "default" not in backlog_update_schema["properties"][nullable_field]

    assert "BacklogCycleTimeOut" in schemas
    assert (
        schemas["BacklogListResponse"]["properties"]["cycle_time"]["$ref"]
        == "#/components/schemas/BacklogCycleTimeOut"
    )
    assert (
        schemas["ProjectOverviewOut"]["properties"]["cycle_time"]["$ref"]
        == "#/components/schemas/BacklogCycleTimeOut"
    )

    sprint_update_schema = schemas["SprintUpdate"]
    assert sprint_update_schema.get("required") == ["expected_version"]
    for field_name in (
        "title",
        "goal",
        "team_availability",
        "capacity_unit",
        "implementation_plan",
        "definition_of_done",
    ):
        prop = sprint_update_schema["properties"][field_name]
        assert "anyOf" not in prop
        assert "default" not in prop
        assert prop.get("type") != "null"
    assert sprint_update_schema["properties"]["team_availability"] == {
        "$ref": "#/components/schemas/TeamAvailability"
    }
    for nullable_field in ("start_date", "end_date", "capacity_limit"):
        assert "default" not in sprint_update_schema["properties"][nullable_field]

    review_update_schema = schemas["TeamReviewUpdate"]
    assert review_update_schema.get("required") == ["expected_version"]
    for field_name in ("kind", "review_date", "summary", "items"):
        prop = review_update_schema["properties"][field_name]
        assert "anyOf" not in prop
        assert "default" not in prop
        assert prop.get("type") != "null"
    assert review_update_schema["properties"]["items"] == {
        "$ref": "#/components/schemas/TeamReviewItemsData"
    }
    assert "default" not in review_update_schema["properties"]["sprint_id"]

    draft_apply_schema = schemas["DraftApplyRequest"]
    assert draft_apply_schema.get("required") in (None, [])
    assert "rationale" in draft_apply_schema["properties"]
    assert "default" not in draft_apply_schema["properties"]["rationale"]

    draft_out_schema = schemas["DraftOut"]
    target_kind_prop = draft_out_schema["properties"]["target_kind"]
    assert target_kind_prop["default"] == "artifact"
    assert target_kind_prop["enum"] == ["artifact", "backlog", "sprint", "team_review"]
    assert "target_id" in draft_out_schema["properties"]
    assert draft_out_schema["properties"]["artifact_type"]["enum"] == [
        "ikr",
        "research_plan",
        "research_analysis",
        "smarter",
        "canvas",
        "story_map",
        "backlog",
        "sprint",
        "team_review",
    ]
    assert "applied_version" in draft_out_schema["properties"]

    unread_schema = schemas["UnreadCountOut"]
    assert unread_schema["properties"]["maintenance_mode"]["type"] == "boolean"
    assert unread_schema["properties"]["maintenance_mode"]["default"] is False
    assert "maintenance_message" in unread_schema["properties"]

    restore_params = live_schema["paths"][
        "/api/v1/projects/{project_id}/artifacts/{module}/versions/{version}/restore"
    ]["post"]["parameters"]
    restore_version_param = next(p for p in restore_params if p["name"] == "version")
    assert restore_version_param["schema"]["minimum"] == 0

    get_version_params = live_schema["paths"][
        "/api/v1/projects/{project_id}/artifacts/{module}/versions/{version}"
    ]["get"]["parameters"]
    get_version_param = next(p for p in get_version_params if p["name"] == "version")
    assert get_version_param["schema"]["minimum"] == 1

    apply_op = live_schema["paths"]["/api/v1/projects/{project_id}/drafts/{draft_id}/apply"]["post"]
    apply_body = apply_op.get("requestBody")
    assert apply_body is not None
    assert apply_body.get("required", False) is False

    actual_endpoints = {
        (method.upper(), path)
        for path, methods in live_schema["paths"].items()
        for method in methods
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }
    assert len(actual_endpoints) == 177
    assert actual_endpoints == _EXPECTED_ENDPOINTS
