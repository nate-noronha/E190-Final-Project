"""Demo mode: with AUTH_ENABLED off, everyone acts as one shared demo Student."""
from unittest.mock import MagicMock

import pytest

from app.main import app
from app.routers.projects import get_gemini_service
from app.services.auth import DEMO_USER_EMAIL
from app.services.gemini import GeminiDiscoveryOutput, GeminiProjectPlanOutput, GeminiService


@pytest.fixture
def auth_off(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "false")


def test_me_reports_demo_user_and_auth_disabled(client, auth_off):
    res = client.get("/api/auth/me")
    assert res.status_code == 200
    body = res.json()
    assert body["auth_enabled"] is False
    assert body["authenticated"] is True
    assert body["user"]["email"] == DEMO_USER_EMAIL
    assert body["user"]["role"] == "student"

    # Same single demo user on repeat calls (no duplicates).
    again = client.get("/api/auth/me").json()
    assert again["user"]["id"] == body["user"]["id"]


def test_project_flow_works_without_signing_in(client, auth_off):
    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_discovery_questions.return_value = GeminiDiscoveryOutput(
        project_title="Plant Watering Bot",
        vision_summary="A small bot that waters a desk plant.",
        questions=[],
    )
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    mock_svc.generate_project_plan.return_value = GeminiProjectPlanOutput(
        summary="Pump + moisture sensor on a timer.", steps=[], bom_items=[]
    )

    res = client.post("/api/projects/discover", json={"idea": "Robot that waters my plant"})
    assert res.status_code == 200
    draft = res.json()["draft"]

    created = client.post(
        "/api/projects/generate-plan",
        json={"title": draft["title"], "idea": draft["description"]},
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    assert client.get(f"/api/projects/{project_id}").status_code == 200
    mine = client.get("/api/projects?mine=true")
    assert mine.status_code == 200
    assert project_id in [p["id"] for p in mine.json()]


def test_me_reports_auth_enabled_when_turned_on(client, monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "true")
    body = client.get("/api/auth/me").json()
    assert body["auth_enabled"] is True
    assert body["authenticated"] is False
