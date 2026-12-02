"""
Phase 6 backend tests: Group projects, email/invite-code onboarding, subsystem leads,
step assignment, team-tailored Gemini context, cross-user isolation, and migrations.
"""
import os
import sqlite3
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.database import get_engine, init_db, reset_engine
from app.main import app
from app.models.enums import (
    FacilityEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)
from app.routers.projects import get_gemini_service
import app.services.gemini as gemini_mod


def _register_user(client: TestClient, name: str, email: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "password123", "role": "student"},
    )
    assert res.status_code == 201
    return res.json()


def _login_user(client: TestClient, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": "password123"},
    )
    assert res.status_code == 200


def _sample_team_plan() -> gemini_mod.GeminiProjectPlanOutput:
    return gemini_mod.GeminiProjectPlanOutput(
        summary="Autonomous sensor cart built by a 3-student team.",
        steps=[
            gemini_mod.GeminiStepOutput(
                step_order=1,
                subsystem=SubsystemEnum.MECHANICAL,
                title="Machine aluminum motor mount",
                instructions="Mill mount plate on Bridgeport.",
                facility=FacilityEnum.MACHINE_SHOP,
                safety_level=SafetyLevelEnum.STEWARD_SIGN_OFF_REQUIRED,
                requires_steward_signoff=True,
                safety_notes="Use cutting fluid.",
            ),
            gemini_mod.GeminiStepOutput(
                step_order=2,
                subsystem=SubsystemEnum.ELECTRICAL,
                title="Solder motor power harness",
                instructions="Wire XT60 fuse block and TMC2209 carrier.",
                facility=FacilityEnum.EE_STOCKROOM,
                safety_level=SafetyLevelEnum.NORMAL,
                requires_steward_signoff=False,
                safety_notes=None,
            ),
            gemini_mod.GeminiStepOutput(
                step_order=3,
                subsystem=SubsystemEnum.FIRMWARE,
                title="Flash PID velocity loop",
                instructions="Program ESP32-S3 stepper timer ISR.",
                facility=FacilityEnum.EE_STOCKROOM,
                safety_level=SafetyLevelEnum.NORMAL,
                requires_steward_signoff=False,
                safety_notes=None,
            ),
        ],
        bom_items=[],
        block_diagram_mermaid='flowchart LR\n  MECH["Chassis"] --> ELEC["Power"] --> FW["Firmware"]',
        external_guides=[],
    )


# ---------------------------------------------------------------------------
# Unit test: GeminiService team context injection
# ---------------------------------------------------------------------------


def test_gemini_project_chat_injects_team_ownership_context():
    mock_resp = MagicMock()
    mock_resp.text = "Coordinate M3 hole spacing with Alice on mechanical."
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_resp

    svc = gemini_mod.GeminiService(client=mock_client)
    reply = svc.project_chat(
        title="Sensor Cart",
        description="Rolling test rig",
        steps=[],
        history=[],
        user_message="How should I mount the driver board?",
        team_context=(
            "Project Team Breakdown:\n"
            "- Alice [owner, section: MECHANICAL]\n"
            "- Bob [member, section: ELECTRICAL] (CURRENT USER)"
        ),
    )

    assert "Alice" in reply
    config = mock_client.models.generate_content.call_args.kwargs["config"]
    assert "Team Ownership & Handoff Context" in config.system_instruction
    assert "Bob [member, section: ELECTRICAL] (CURRENT USER)" in config.system_instruction


# ---------------------------------------------------------------------------
# Integration tests: Team invite, join code, step ownership, privacy & chat context
# ---------------------------------------------------------------------------


def test_group_project_collaboration_lifecycle_and_isolation(client: TestClient):
    alice = _register_user(client, "Alice", "alice_team@hmc.edu")
    mock_svc = MagicMock(spec=gemini_mod.GeminiService)
    mock_svc.generate_project_plan.return_value = _sample_team_plan()
    mock_svc.project_chat.return_value = "Coordinate mounting holes with Alice."
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post(
        "/api/projects",
        json={"title": "Team Sensor Cart", "description": "3-person E190 build"},
    )
    assert p_res.status_code == 201
    project_id = p_res.json()["id"]
    invite_code = p_res.json()["invite_code"]
    assert invite_code and len(invite_code) >= 6
    assert len(p_res.json()["members"]) == 1
    assert p_res.json()["members"][0]["user_id"] == alice["id"]
    assert p_res.json()["members"][0]["role"] == "owner"

    gen_res = client.post(f"/api/projects/{project_id}/generate-steps")
    assert gen_res.status_code == 200
    steps = gen_res.json()["steps"]
    mech_step_id = steps[0]["id"]
    elec_step_id = steps[1]["id"]
    fw_step_id = steps[2]["id"]

    # Register Bob (non-member initially) and verify 403 isolation
    client.cookies.clear()
    bob = _register_user(client, "Bob", "bob_team@hmc.edu")
    assert client.get(f"/api/projects/{project_id}").status_code == 403
    assert client.get(f"/api/projects/{project_id}/threads").status_code == 403
    assert (
        client.patch(
            f"/api/steps/{elec_step_id}/assign",
            json={"assigned_to_user_id": bob["id"]},
        ).status_code
        == 403
    )
    assert client.get("/api/projects?mine=true").json() == []

    # Alice invites Bob by email as Electrical Lead -> auto-assigns electrical step
    client.cookies.clear()
    _login_user(client, "alice_team@hmc.edu")
    inv_res = client.post(
        f"/api/projects/{project_id}/members",
        json={"email": "bob_team@hmc.edu", "assigned_subsystem": "electrical"},
    )
    assert inv_res.status_code == 201
    inv_data = inv_res.json()
    assert len(inv_data["members"]) == 2
    elec_step = next(s for s in inv_data["steps"] if s["id"] == elec_step_id)
    assert elec_step["assigned_to_user_id"] == bob["id"]
    assert elec_step["assigned_to_name"] == "Bob"

    # Bob now sees shared project in Sync and can read + chat with team context
    client.cookies.clear()
    _login_user(client, "bob_team@hmc.edu")
    bob_mine = client.get("/api/projects?mine=true").json()
    assert [p["id"] for p in bob_mine] == [project_id]
    assert client.get(f"/api/projects/{project_id}").status_code == 200

    threads = client.get(f"/api/projects/{project_id}/threads").json()
    main_tid = threads[0]["id"]
    t_msg = client.post(
        f"/api/threads/{main_tid}/messages",
        json={"message": "What gauge wire for TMC2209?"},
    )
    assert t_msg.status_code == 200
    assert "Bob" in mock_svc.project_chat.call_args.kwargs["team_context"]
    assert "ELECTRICAL" in mock_svc.project_chat.call_args.kwargs["team_context"]

    p_chat = client.post(
        f"/api/projects/{project_id}/chat",
        json={"message": "Check XT60 polarity"},
    )
    assert p_chat.status_code == 200
    assert "team_context" in mock_svc.project_chat.call_args.kwargs

    # Charlie joins using the 8-char invite code -> Mechanical step auto-assigns
    client.cookies.clear()
    charlie = _register_user(client, "Charlie", "charlie_team@hmc.edu")
    join_res = client.post(
        "/api/projects/join",
        json={"invite_code": invite_code.lower(), "assigned_subsystem": "mechanical"},
    )
    assert join_res.status_code == 200
    join_data = join_res.json()
    assert len(join_data["members"]) == 3
    mech_step = next(s for s in join_data["steps"] if s["id"] == mech_step_id)
    assert mech_step["assigned_to_user_id"] == charlie["id"]
    assert mech_step["assigned_to_name"] == "Charlie"

    # Owner Alice updates Bob's section -> Firmware auto-assigns, and manually assigns step 3 if needed
    client.cookies.clear()
    _login_user(client, "alice_team@hmc.edu")
    upd_res = client.patch(
        f"/api/projects/{project_id}/members/{bob['id']}",
        json={"assigned_subsystem": "firmware", "auto_assign_steps": True},
    )
    assert upd_res.status_code == 200
    fw_step = next(s for s in upd_res.json()["steps"] if s["id"] == fw_step_id)
    assert fw_step["assigned_to_user_id"] == bob["id"]

    # Manual step reassignment to owner Alice
    assign_res = client.patch(
        f"/api/steps/{fw_step_id}/assign",
        json={"assigned_to_user_id": alice["id"]},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["assigned_to_user_id"] == alice["id"]
    assert assign_res.json()["assigned_to_name"] == "Alice"

    # Removing owner Alice returns 400
    assert (
        client.delete(f"/api/projects/{project_id}/members/{alice['id']}").status_code
        == 400
    )

    # Removing Charlie clears Charlie's step assignments and revokes access
    del_res = client.delete(f"/api/projects/{project_id}/members/{charlie['id']}")
    assert del_res.status_code == 200
    mech_after = next(s for s in del_res.json()["steps"] if s["id"] == mech_step_id)
    assert mech_after["assigned_to_user_id"] is None

    # Persists cleanly across DB engine reset
    reset_engine()
    client.cookies.clear()
    _login_user(client, "charlie_team@hmc.edu")
    assert client.get(f"/api/projects/{project_id}").status_code == 403

    _login_user(client, "bob_team@hmc.edu")
    bob_after = client.get(f"/api/projects/{project_id}").json()
    assert len(bob_after["members"]) == 2
    assert bob_after["invite_code"] == invite_code


def test_init_db_idempotent_phase6_columns_migration(tmp_path):
    """Verify init_db() adds invite_code and assigned_to_user_id idempotently."""
    db_file = tmp_path / "phase5_legacy.db"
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
                status VARCHAR(30) NOT NULL,
                plan_summary TEXT,
                discovery_notes TEXT,
                current_step_order INTEGER NOT NULL DEFAULT 1,
                block_diagram_mermaid TEXT,
                external_guides_json TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE project_steps (
                id INTEGER PRIMARY KEY,
                project_id INTEGER NOT NULL,
                step_order INTEGER NOT NULL,
                subsystem VARCHAR(30) NOT NULL,
                title VARCHAR(200) NOT NULL,
                instructions TEXT NOT NULL,
                facility VARCHAR(30),
                safety_level VARCHAR(40) NOT NULL,
                requires_steward_signoff BOOLEAN NOT NULL DEFAULT 0,
                is_completed BOOLEAN NOT NULL DEFAULT 0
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
        insp = inspect(get_engine())
        assert "invite_code" in {c["name"] for c in insp.get_columns("projects")}
        assert "assigned_to_user_id" in {
            c["name"] for c in insp.get_columns("project_steps")
        }
        assert "project_members" in insp.get_table_names()

        init_db()
        insp_second = inspect(get_engine())
        assert "invite_code" in {c["name"] for c in insp_second.get_columns("projects")}
        assert "assigned_to_user_id" in {
            c["name"] for c in insp_second.get_columns("project_steps")
        }
    finally:
        reset_engine()
        if original_db_url is not None:
            os.environ["DATABASE_URL"] = original_db_url
        else:
            os.environ.pop("DATABASE_URL", None)
        reset_engine()
