"""Приёмка экспорта, нулевой загрузки и отзыва доступа команды."""

import io
import json
import zipfile

from fastapi import FastAPI
from httpx import AsyncClient

from tests.test_pilot_features import _account
from tests.test_wave2_sprints import _seed_backlog_items


async def test_two_members_sprint_and_revocation(app: FastAPI, client: AsyncClient) -> None:
    owner, a = await _account(client, 1)
    member, b = await _account(client, 2)
    project = (
        await client.post("/api/v1/projects", headers=owner, json={"title": "Тест смен"})
    ).json()
    pid = project["id"]
    url = f"/api/v1/projects/{pid}"
    token = (await client.post(url + "/invite", headers=owner)).json()["token"]
    joined = await client.post(
        "/api/v1/project-invites/join", headers=member, json={"token": token}
    )
    assert joined.status_code == 200
    assert (await client.delete(url + "/invite", headers=owner)).status_code == 204
    assert (await client.get(url, headers=member)).status_code == 200
    items = await _seed_backlog_items(app, pid, [("Список", 2, 1), ("Подтверждение", 4, 2)])
    payload = {
        "title": "Подтверждение смены",
        "backlog_item_ids": items,
        "team_availability": {
            "members": [{"user_id": a, "hours": 8}, {"user_id": b, "hours": 0}],
            "reserve_hours": 2,
            "notes": "Служебная заметка QA",
        },
    }
    sprint = await client.post(url + "/sprints", headers=owner, json=payload)
    assert sprint.status_code == 201, sprint.text
    assert sprint.json()["capacity_summary"]["planned_total"] == 6
    assert sprint.json()["capacity_summary"]["available_hours"] == 6
    for _ in range(2):
        await _check_formats(client, owner, url, [a, b])
    assert (await client.delete(url + "/members/" + b, headers=owner)).status_code == 204
    for suffix in ("", "/export?format=json", "/sprints", "/artifacts/ikr"):
        assert (await client.get(url + suffix, headers=member)).status_code == 404
    stale = await client.put(
        url + "/artifacts/ikr",
        headers=member,
        json={"expected_version": 0, "data": {"level_1_self_service": "Правка после исключения"}},
    )
    assert stale.status_code == 404


async def _check_formats(
    client: AsyncClient, headers: dict[str, str], url: str, ids: list[str]
) -> None:
    base = url + "/export?format="
    raw = (await client.get(base + "json", headers=headers)).json()
    md = (await client.get(base + "markdown", headers=headers)).content
    binary = (await client.get(base + "zip", headers=headers)).content
    with zipfile.ZipFile(io.BytesIO(binary)) as archive:
        assert archive.testzip() is None
        assert archive.read("README.md") == md
        packed = json.loads(archive.read("project.json"))
        for data in (raw, packed):
            data.pop("exported_at")
        assert raw == packed
        assert [x["hours"] for x in raw["sprints"][0]["team_availability"]["members"]] == [8, 0]
        for name in archive.namelist():
            content = archive.read(name).decode()
            for marker in [
                *ids,
                "pilot-1@",
                "pilot-2@",
                "Team 1",
                "Team 2",
                "Служебная заметка QA",
            ]:
                assert marker not in content
