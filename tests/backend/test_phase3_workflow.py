"""
Phase 3 workflow tests: Discovery Interview, Plan Overview, Step-by-Step Build Mode,
step-scoped chat, persisted step progress, and idempotent DB migrations.
"""
import os
import sqlite3
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlmodel import Session

from app.database import get_engine, get_session, init_db, reset_engine
from app.main import app
from app.models.domain import Project, ProjectStep
from app.models.enums import (
    BOMSourceStatusEnum,
    FacilityEnum,
    ProjectStatusEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)
from app.routers.projects import get_gemini_service
import app.services.gemini as gemini_mod
from app.services.gemini import (
    GeminiConfigurationError,
    GeminiDiscoveryOutput,
    GeminiDiscoveryQuestion,
    GeminiNetworkError,
    GeminiProjectPlanOutput,
    GeminiService,
)


def _sample_discovery() -> GeminiDiscoveryOutput:
    return GeminiDiscoveryOutput(
        project_title="Solar Tracker Gimbal",
        vision_summary="Build a two-axis solar tracking rig for small PV panels using campus tools.",
        questions=[
            GeminiDiscoveryQuestion(
                question="What panel size and weight must the gimbal support?",
                category="Constraints",
                placeholder="e.g., 200mm x 150mm panel, ~400g",
            ),
            GeminiDiscoveryQuestion(
                question="What is your target budget for motors and sensors?",
                category="Budget",
                placeholder="e.g., under $50 total",
            ),
            GeminiDiscoveryQuestion(
                question="Which HMC shops are you certified to use?",
                category="Tools & Shop",
                placeholder="e.g., Makerspace 3D printers + boss laser",
            ),
        ],
    )


def _sample_plan() -> GeminiProjectPlanOutput:
    return GeminiProjectPlanOutput(
        summary="Two-axis laser-cut and 3D-printed gimbal driven by micro servos and photoresistors.",
        steps=[
            {
                "step_order": 1,
                "subsystem": SubsystemEnum.MECHANICAL,
                "title": "Laser cut baseplate",
                "instructions": "Cut 1/4 inch acrylic baseplate on Makerspace laser cutter.",
                "facility": FacilityEnum.MAKERSPACE,
                "safety_level": SafetyLevelEnum.NORMAL,
                "requires_steward_signoff": False,
                "safety_notes": "Keep exhaust blower high while cutting acrylic.",
            },
            {
                "step_order": 2,
                "subsystem": SubsystemEnum.ELECTRICAL,
                "title": "Wire light sensor divider",
                "instructions": "Solder four LDR voltage dividers to ESP32 ADC pins.",
                "facility": FacilityEnum.EE_STOCKROOM,
                "safety_level": SafetyLevelEnum.NORMAL,
                "requires_steward_signoff": False,
                "safety_notes": None,
            },
            {
                "step_order": 3,
                "subsystem": SubsystemEnum.ASSEMBLY,
                "title": "Assemble and test tracking loop",
                "instructions": "Mount servos, flash PID firmware, and verify dual-axis sweep.",
                "facility": FacilityEnum.MAKERSPACE,
                "safety_level": SafetyLevelEnum.NORMAL,
                "requires_steward_signoff": False,
                "safety_notes": None,
            },
        ],
        bom_items=[
            {
                "part_name": "MG996R Servo",
                "quantity_needed": 2,
                "source_status": BOMSourceStatusEnum.IN_STOCK_ON_CAMPUS,
                "facility": FacilityEnum.MAKERSPACE,
                "external_purchase_note": None,
            }
        ],
    )


def _register_and_login(client: TestClient, name: str, email: str) -> int:
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "password123", "role": "student"},
    )
    assert res.status_code == 201
    return res.json()["id"]


# ---------------------------------------------------------------------------
# Unit tests: GeminiService Phase 3 methods
# ---------------------------------------------------------------------------


def test_generate_discovery_questions_parses_structured_output():
    expected = _sample_discovery()
    mock_resp = MagicMock()
    mock_resp.text = expected.model_dump_json()

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_resp

    svc = gemini_mod.GeminiService(client=mock_client)
    out = svc.generate_discovery_questions("Build a solar panel sun tracker")

    assert isinstance(out, gemini_mod.GeminiDiscoveryOutput)
    assert out.project_title == "Solar Tracker Gimbal"
    assert len(out.questions) == 3
    assert out.questions[0].category == "Constraints"
    mock_client.models.generate_content.assert_called_once()


def test_generate_discovery_questions_errors(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(gemini_mod.GeminiConfigurationError):
        gemini_mod.GeminiService().generate_discovery_questions("Line following robot")

    timeout_client = MagicMock()
    timeout_client.models.generate_content.side_effect = TimeoutError("timed out")
    with pytest.raises(gemini_mod.GeminiNetworkError):
        gemini_mod.GeminiService(client=timeout_client).generate_discovery_questions("Robot")

    bad_json_resp = MagicMock()
    bad_json_resp.text = "not json {{{"
    bad_client = MagicMock()
    bad_client.models.generate_content.return_value = bad_json_resp
    with pytest.raises(gemini_mod.GeminiServiceError):
        gemini_mod.GeminiService(client=bad_client).generate_discovery_questions("Robot")


def test_project_chat_includes_active_step_focus():
    mock_resp = MagicMock()
    mock_resp.text = "Use 18 mm/s at 75% power for cast acrylic."
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_resp

    step = ProjectStep(
        project_id=1,
        step_order=2,
        subsystem=SubsystemEnum.MECHANICAL,
        title="Laser cut acrylic bracket",
        instructions="Cut bracket using Boss Laser.",
        facility=FacilityEnum.MAKERSPACE,
        safety_level=SafetyLevelEnum.NORMAL,
        requires_steward_signoff=False,
        safety_notes="Turn air assist on.",
    )

    svc = GeminiService(client=mock_client)
    reply = svc.project_chat(
        title="Solar Tracker",
        description="Sun tracker project",
        steps=[step],
        history=[],
        user_message="What speed should I use?",
        active_step=step,
    )

    assert reply == "Use 18 mm/s at 75% power for cast acrylic."
    config = mock_client.models.generate_content.call_args.kwargs["config"]
    assert "Active Build Step Focus" in config.system_instruction
    assert "Laser cut acrylic bracket" in config.system_instruction
    assert "Turn air assist on." in config.system_instruction


# ---------------------------------------------------------------------------
# Integration tests: Stage 1 /discover, Stage 2 /generate-steps, Stage 3 /progress & /chat
# ---------------------------------------------------------------------------


def test_discover_returns_unsaved_draft_and_handles_honest_errors(client):
    _register_and_login(client, "Student One", "one@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_discovery_questions.return_value = _sample_discovery()
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    res = client.post(
        "/api/projects/discover",
        json={"idea": "Dual-axis solar tracker for my dorm balcony"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["project"] is None
    assert body["draft"]["title"] == "Solar Tracker Gimbal"
    assert body["draft"]["description"] == "Dual-axis solar tracker for my dorm balcony"
    assert body["draft"]["plan_summary"] == body["vision_summary"]
    assert len(body["questions"]) == 3

    # Discovery alone must not save a project (no abandoned drafts).
    assert client.get("/api/projects?mine=true").json() == []

    # Honest 503 when Gemini unconfigured
    mock_svc.generate_discovery_questions.side_effect = GeminiConfigurationError("no key")
    err_503 = client.post("/api/projects/discover", json={"idea": "Robot arm"})
    assert err_503.status_code == 503
    assert err_503.json()["error"] == "GEMINI_NOT_CONFIGURED"

    # Honest 504 on timeout
    mock_svc.generate_discovery_questions.side_effect = GeminiNetworkError("timeout")
    err_504 = client.post("/api/projects/discover", json={"idea": "Robot arm"})
    assert err_504.status_code == 504
    assert err_504.json()["error"] == "GEMINI_NETWORK_TIMEOUT"


def test_discover_rejects_cross_user_project_update(client):
    _register_and_login(client, "Owner User", "owner@hmc.edu")
    p_res = client.post("/api/projects", json={"title": "Private Draft", "description": "Secret"})
    assert p_res.status_code == 201
    owner_project_id = p_res.json()["id"]

    client.cookies.clear()
    _register_and_login(client, "Intruder User", "intruder@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    res = client.post(
        "/api/projects/discover",
        json={"idea": "Hijacked idea", "project_id": owner_project_id},
    )
    assert res.status_code == 403
    mock_svc.generate_discovery_questions.assert_not_called()


def test_generate_plan_saves_discovery_notes_plan_summary_and_survives_reset(client):
    _register_and_login(client, "Builder", "builder@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_discovery_questions.return_value = _sample_discovery()
    mock_svc.generate_project_plan.return_value = _sample_plan()
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    discover_res = client.post(
        "/api/projects/discover",
        json={"idea": "Build a solar tracker"},
    )
    assert discover_res.status_code == 200
    draft = discover_res.json()["draft"]

    answers = "Budget $50, 3D print + laser cut"
    gen_res = client.post(
        "/api/projects/generate-plan",
        json={
            "title": draft["title"],
            "idea": draft["description"],
            "vision_summary": draft["plan_summary"],
            "discovery_answers": answers,
        },
    )
    assert gen_res.status_code == 201
    proj_data = gen_res.json()
    project_id = proj_data["id"]
    assert proj_data["status"] == ProjectStatusEnum.IN_PROGRESS.value
    assert any(m["role"] == "owner" for m in proj_data["members"])
    assert proj_data["discovery_notes"] == answers
    assert proj_data["plan_summary"] == _sample_plan().summary
    assert proj_data["current_step_order"] == 1
    assert len(proj_data["steps"]) == 3

    # Verify clarified answers were included in description passed to Gemini
    plan_call_args = mock_svc.generate_project_plan.call_args.args
    assert "Budget $50, 3D print + laser cut" in plan_call_args[1]

    # Verify DB durability across engine reset
    reset_engine()
    with Session(get_engine()) as fresh_session:
        loaded = fresh_session.get(Project, project_id)
        assert loaded is not None
        assert loaded.discovery_notes == answers
        assert loaded.plan_summary == _sample_plan().summary
        assert loaded.current_step_order == 1


def test_patch_progress_persists_validates_and_enforces_ownership(client):
    _register_and_login(client, "Alice", "alice_p3@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_project_plan.return_value = _sample_plan()
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post("/api/projects", json={"title": "Gimbal", "description": "Gimbal test"})
    project_id = p_res.json()["id"]
    client.post(f"/api/projects/{project_id}/generate-steps")

    # Valid update persists across engine reset
    patch_ok = client.patch(
        f"/api/projects/{project_id}/progress",
        json={"current_step_order": 2},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["current_step_order"] == 2

    reset_engine()
    with Session(get_engine()) as fresh_session:
        loaded = fresh_session.get(Project, project_id)
        assert loaded is not None
        assert loaded.current_step_order == 2

    # Invalid step orders (0 or out of range) return 422
    assert (
        client.patch(f"/api/projects/{project_id}/progress", json={"current_step_order": 0}).status_code
        == 422
    )
    assert (
        client.patch(f"/api/projects/{project_id}/progress", json={"current_step_order": 99}).status_code
        == 422
    )

    # Unknown project returns 404
    assert (
        client.patch("/api/projects/999999/progress", json={"current_step_order": 1}).status_code
        == 404
    )

    # Cross-user returns 403
    client.cookies.clear()
    _register_and_login(client, "Bob", "bob_p3@hmc.edu")
    assert (
        client.patch(f"/api/projects/{project_id}/progress", json={"current_step_order": 3}).status_code
        == 403
    )


def test_project_chat_forwards_active_step_when_step_id_given(client):
    _register_and_login(client, "Carla", "carla_p3@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_project_plan.return_value = _sample_plan()
    mock_svc.project_chat.return_value = "Solder 10k pull-down resistors for each LDR."
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post("/api/projects", json={"title": "Tracker", "description": "Solar tracker"})
    project_id = p_res.json()["id"]
    gen_res = client.post(f"/api/projects/{project_id}/generate-steps")
    step_two = gen_res.json()["steps"][1]

    chat_res = client.post(
        f"/api/projects/{project_id}/chat",
        json={
            "message": "What resistor value should I use here?",
            "history": [],
            "step_id": step_two["id"],
        },
    )
    assert chat_res.status_code == 200
    assert chat_res.json()["reply"] == "Solder 10k pull-down resistors for each LDR."

    call_kwargs = mock_svc.project_chat.call_args.kwargs
    assert call_kwargs["active_step"] is not None
    assert call_kwargs["active_step"].id == step_two["id"]
    assert call_kwargs["active_step"].title == "Wire light sensor divider"


def test_init_db_idempotent_phase3_projects_migration(tmp_path):
    """Verify init_db() adds plan_summary, discovery_notes, current_step_order idempotently."""
    db_file = tmp_path / "legacy_projects.db"
    conn = sqlite3.connect(db_file)
    try:
        conn.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                name VARCHAR(120) NOT NULL,
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash VARCHAR(255),
                role VARCHAR(20) NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY,
                student_id INTEGER NOT NULL,
                title VARCHAR(200) NOT NULL,
                description TEXT NOT NULL,
                status VARCHAR(30) NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    original_db_url = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"
        reset_engine()

        init_db()
        cols_first = {col["name"] for col in inspect(get_engine()).get_columns("projects")}
        assert {"plan_summary", "discovery_notes", "current_step_order"}.issubset(cols_first)

        # Calling init_db() again must remain idempotent
        init_db()
        cols_second = {col["name"] for col in inspect(get_engine()).get_columns("projects")}
        assert {"plan_summary", "discovery_notes", "current_step_order"}.issubset(cols_second)
    finally:
        reset_engine()
        if original_db_url is not None:
            os.environ["DATABASE_URL"] = original_db_url
        else:
            os.environ.pop("DATABASE_URL", None)
        reset_engine()


def test_discover_returns_level_assessment_and_allows_zero_questions(client):
    """A highly detailed idea may need no questions; assessment fields pass through."""
    _register_and_login(client, "Expert Student", "expert@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_discovery_questions.return_value = GeminiDiscoveryOutput(
        project_title="6061 Rotary Indexer",
        vision_summary="A 24-position indexer milled from 6061 with a NEMA 17 drive.",
        detail_level="detailed",
        experience_level="advanced",
        questions=[],
    )
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    res = client.post(
        "/api/projects/discover",
        json={"idea": "24-position rotary indexer, 6061-T6 body, NEMA 17 via 5:1 GT2, +/-0.05 mm"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["detail_level"] == "detailed"
    assert body["experience_level"] == "advanced"
    assert body["questions"] == []


def test_discovery_prompt_adapts_to_user_and_avoids_redundant_questions():
    prompt = gemini_mod._DISCOVERY_SYSTEM_PROMPT
    assert "3 to 5" not in prompt
    assert "NEVER ask about anything the idea already answers" in prompt
    for level in ("beginner", "intermediate", "advanced", "sparse", "moderate", "detailed"):
        assert level in prompt
    # Level assessment must be generated before the questions.
    fields = list(GeminiDiscoveryOutput.model_fields)
    assert fields.index("experience_level") < fields.index("questions")
    assert fields.index("detail_level") < fields.index("questions")
    # Plan prompt explains how to handle "I don't know" answers.
    assert "I don't know" in gemini_mod._SYSTEM_PROMPT


def test_generate_plan_failure_saves_nothing(client):
    """If Gemini fails during plan generation, no project is created."""
    _register_and_login(client, "Unlucky", "unlucky@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_project_plan.side_effect = GeminiNetworkError("timeout")
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    res = client.post(
        "/api/projects/generate-plan",
        json={"title": "Solar Tracker", "idea": "Build a solar tracker"},
    )
    assert res.status_code == 504
    assert res.json()["error"] == "GEMINI_NETWORK_TIMEOUT"
    assert client.get("/api/projects?mine=true").json() == []


def test_regenerating_a_saved_project_still_uses_generate_steps(client):
    """Saved projects keep the in-place regenerate endpoint."""
    _register_and_login(client, "Regen", "regen@hmc.edu")

    mock_svc = MagicMock(spec=GeminiService)
    mock_svc.generate_project_plan.return_value = _sample_plan()
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post("/api/projects", json={"title": "Gimbal", "description": "Gimbal test"})
    project_id = p_res.json()["id"]
    first = client.post(f"/api/projects/{project_id}/generate-steps")
    again = client.post(f"/api/projects/{project_id}/generate-steps")
    assert first.status_code == 200 and again.status_code == 200
    assert len(again.json()["steps"]) == len(_sample_plan().steps)


def test_plan_prompt_asks_for_digikey_friendly_part_names():
    """External BOM parts must be named so DigiKey keyword search can find them."""
    prompt = gemini_mod._SYSTEM_PROMPT
    assert "DigiKey" in prompt
    assert "manufacturer part number" in prompt
    assert "One specific, purchasable component per BOM line" in prompt
    assert "never write alternatives" in prompt
    assert "external_purchase_note" in prompt
