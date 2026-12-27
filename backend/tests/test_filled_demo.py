"""Проверки учебного проекта и разграничения пользователей."""

from httpx import AsyncClient


async def test_filled_demo_is_private_and_idempotent(client: AsyncClient) -> None:
    users = []
    for number in (1, 2):
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"demo-full-{number}@example.com",
                "password": "Pilot1234!",
                "name": "Тест",
            },
        )
        assert response.status_code == 201
        users.append({"Authorization": "Bearer " + response.json()["access_token"]})
    first = await client.post("/api/v1/projects/demo?filled=true", headers=users[0])
    assert first.status_code == 200, first.text
    project_id = first.json()["id"]
    repeated = await client.post("/api/v1/projects/demo?filled=true", headers=users[0])
    assert repeated.json()["id"] == project_id
    assert (await client.get(f"/api/v1/projects/{project_id}", headers=users[1])).status_code == 404
    for module in ("ikr", "research_plan", "research_analysis", "smarter", "canvas", "story_map"):
        response = await client.get(
            f"/api/v1/projects/{project_id}/artifacts/{module}", headers=users[0]
        )
        assert response.status_code == 200, response.text
        assert response.json()["version"] == 1
    backlog = await client.get(f"/api/v1/projects/{project_id}/backlog", headers=users[0])
    assert backlog.status_code == 200
    assert backlog.json()["items"]
    sprints = await client.get(f"/api/v1/projects/{project_id}/sprints", headers=users[0])
    assert sprints.status_code == 200
    assert sprints.json()
