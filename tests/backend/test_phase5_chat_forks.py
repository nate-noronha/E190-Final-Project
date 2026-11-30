"""
Phase 5 backend tests: Forkable multi-path chat branches, ancestor lineage,
subsystem lens prompt injection, cross-user privacy, and error handling.
"""
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.database import reset_engine
from app.main import app
from app.models.enums import (
    FacilityEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)
from app.routers.projects import get_gemini_service
import app.services.gemini as gemini_mod
from app.services.gemini import GeminiConfigurationError


def _register_and_login(client: TestClient, name: str, email: str) -> int:
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "password123", "role": "student"},
    )
    assert res.status_code == 201
    return res.json()["id"]


def _sample_plan() -> gemini_mod.GeminiProjectPlanOutput:
    return gemini_mod.GeminiProjectPlanOutput(
        summary="Build a compact motorized gimbal.",
        steps=[
            gemini_mod.GeminiStepOutput(
                step_order=1,
                subsystem=SubsystemEnum.ELECTRICAL,
                title="Wire TMC2209 motor driver",
                instructions="Connect VM, GND, STEP, and DIR pins to MCU.",
                facility=FacilityEnum.EE_STOCKROOM,
                safety_level=SafetyLevelEnum.NORMAL,
                requires_steward_signoff=False,
                safety_notes=None,
            ),
            gemini_mod.GeminiStepOutput(
                step_order=2,
                subsystem=SubsystemEnum.MECHANICAL,
                title="Mill aluminum mounting plate",
                instructions="Drill 4x NEMA 17 M3 mounting holes.",
                facility=FacilityEnum.MACHINE_SHOP,
                safety_level=SafetyLevelEnum.STEWARD_SIGN_OFF_REQUIRED,
                requires_steward_signoff=True,
                safety_notes="Use cutting oil.",
            ),
        ],
        bom_items=[],
        block_diagram_mermaid='flowchart LR\n  PSU["12V"] --> MCU["ESP32"] --> MOT["NEMA17"]',
        external_guides=[],
    )


# ---------------------------------------------------------------------------
# Unit test: GeminiService subsystem focus lens
# ---------------------------------------------------------------------------


def test_gemini_project_chat_injects_subsystem_focus_lens():
    mock_resp = MagicMock()
    mock_resp.text = "Use a 100uF electrolytic capacitor across VM and GND."
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_resp

    svc = gemini_mod.GeminiService(client=mock_client)
    reply = svc.project_chat(
        title="Gimbal",
        description="Dual-axis gimbal",
        steps=[],
        history=[],
        user_message="How should I decouple motor power?",
        subsystem_focus="electrical",
    )

    assert "100uF" in reply
    config = mock_client.models.generate_content.call_args.kwargs["config"]
    assert "Subsystem Focus Lens" in config.system_instruction
    assert "ELECTRICAL" in config.system_instruction


# ---------------------------------------------------------------------------
# Integration tests: threads auto-init, multi-branch forking, lineage & DB durability
# ---------------------------------------------------------------------------


def test_list_threads_auto_creates_main_without_llm_and_enforces_ownership(client):
    _register_and_login(client, "Owner", "p5_owner@hmc.edu")
    p_res = client.post("/api/projects", json={"title": "Gimbal", "description": "Test"})
    assert p_res.status_code == 201
    project_id = p_res.json()["id"]

    mock_svc = MagicMock(spec=gemini_mod.GeminiService)
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    threads_res = client.get(f"/api/projects/{project_id}/threads")
    assert threads_res.status_code == 200
    threads = threads_res.json()
    assert len(threads) == 1
    assert threads[0]["label"] == "Main"
    assert threads[0]["parent_thread_id"] is None
    assert threads[0]["message_count"] == 0
    mock_svc.project_chat.assert_not_called()

    # Cross-user forbidden on threads, fork, and thread messages
    main_id = threads[0]["id"]
    client.cookies.clear()
    _register_and_login(client, "Other", "p5_other@hmc.edu")
    assert client.get(f"/api/projects/{project_id}/threads").status_code == 403
    assert client.get(f"/api/threads/{main_id}/messages").status_code == 403
    assert client.post(f"/api/threads/{main_id}/fork", json={"label": "Steal"}).status_code == 403
    assert (
        client.post(f"/api/threads/{main_id}/messages", json={"message": "Steal"}).status_code
        == 403
    )


def test_multi_path_fork_lineage_isolation_and_persistence(client):
    _register_and_login(client, "Builder", "p5_builder@hmc.edu")

    mock_svc = MagicMock(spec=gemini_mod.GeminiService)
    mock_svc.generate_project_plan.return_value = _sample_plan()
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post("/api/projects", json={"title": "Gimbal", "description": "Motorized rig"})
    project_id = p_res.json()["id"]
    gen_res = client.post(f"/api/projects/{project_id}/generate-steps")
    steps = gen_res.json()["steps"]
    mech_step_id = steps[1]["id"]

    main_thread = client.get(f"/api/projects/{project_id}/threads").json()[0]
    main_id = main_thread["id"]

    # Turn 1 on Main
    mock_svc.project_chat.return_value = "Main Reply 1: Use 12V supply."
    t1_res = client.post(f"/api/threads/{main_id}/messages", json={"message": "What PSU voltage?"})
    assert t1_res.status_code == 200
    m1_id = t1_res.json()["user_message"]["id"]
    m2_id = t1_res.json()["assistant_message"]["id"]

    # Turn 2 on Main (after the fork point!)
    mock_svc.project_chat.return_value = "Main Reply 2: Mount on rubber dampers."
    t2_res = client.post(f"/api/threads/{main_id}/messages", json={"message": "Any vibration tips?"})
    assert t2_res.status_code == 200
    m3_id = t2_res.json()["user_message"]["id"]
    m4_id = t2_res.json()["assistant_message"]["id"]

    # Fork Electrical branch AND Mechanical branch BOTH from m2_id (before Turn 2!)
    mock_svc.project_chat.reset_mock()
    elec_fork_res = client.post(
        f"/api/threads/{main_id}/fork",
        json={
            "fork_from_message_id": m2_id,
            "label": "Electrical Power",
            "subsystem_focus": "electrical",
        },
    )
    assert elec_fork_res.status_code == 201
    elec_detail = elec_fork_res.json()
    elec_id = elec_detail["thread"]["id"]
    assert elec_detail["thread"]["parent_thread_id"] == main_id
    assert elec_detail["thread"]["fork_from_message_id"] == m2_id
    assert elec_detail["thread"]["subsystem_focus"] == "electrical"
    assert [m["id"] for m in elec_detail["messages"]] == [m1_id, m2_id]
    assert all(m["is_inherited"] is True for m in elec_detail["messages"])

    mech_fork_res = client.post(
        f"/api/threads/{main_id}/fork",
        json={
            "fork_from_message_id": m2_id,
            "subsystem_focus": "mechanical",
        },
    )
    assert mech_fork_res.status_code == 201
    mech_detail = mech_fork_res.json()
    mech_id = mech_detail["thread"]["id"]
    assert mech_detail["thread"]["label"] == "Mechanical Fork"
    assert [m["id"] for m in mech_detail["messages"]] == [m1_id, m2_id]
    # Zero LLM calls during fork
    mock_svc.project_chat.assert_not_called()

    # Post on Electrical Fork -> sees ONLY [M1, M2] + subsystem_focus="electrical"
    mock_svc.project_chat.return_value = "Electrical Reply: Add TVS diode and 100uF cap."
    elec_msg_res = client.post(
        f"/api/threads/{elec_id}/messages",
        json={"message": "What flyback protection is needed?"},
    )
    assert elec_msg_res.status_code == 200
    call_kwargs = mock_svc.project_chat.call_args.kwargs
    assert [h["content"] for h in call_kwargs["history"]] == [
        "What PSU voltage?",
        "Main Reply 1: Use 12V supply.",
    ]
    assert call_kwargs["subsystem_focus"] == "electrical"
    m5_id = elec_msg_res.json()["user_message"]["id"]
    m6_id = elec_msg_res.json()["assistant_message"]["id"]

    # Post on Mechanical Fork with step_id -> isolated from Electrical Fork (no m5/m6) and passes active_step
    mock_svc.project_chat.return_value = "Mechanical Reply: Use #21 clearance drill for M4."
    mech_msg_res = client.post(
        f"/api/threads/{mech_id}/messages",
        json={"message": "Drill size for plate?", "step_id": mech_step_id},
    )
    assert mech_msg_res.status_code == 200
    mech_kwargs = mock_svc.project_chat.call_args.kwargs
    assert [h["content"] for h in mech_kwargs["history"]] == [
        "What PSU voltage?",
        "Main Reply 1: Use 12V supply.",
    ]
    assert mech_kwargs["subsystem_focus"] == "mechanical"
    assert mech_kwargs["active_step"].id == mech_step_id

    # Nested fork from Electrical Fork m6_id inherits [M1, M2, M5, M6]
    nested_res = client.post(
        f"/api/threads/{elec_id}/fork",
        json={"fork_from_message_id": m6_id, "label": "PCB Layout"},
    )
    assert nested_res.status_code == 201
    nested_msgs = nested_res.json()["messages"]
    assert [m["id"] for m in nested_msgs] == [m1_id, m2_id, m5_id, m6_id]
    assert all(m["is_inherited"] is True for m in nested_msgs)

    # Survives DB engine reset intact
    reset_engine()
    threads_after = client.get(f"/api/projects/{project_id}/threads").json()
    assert len(threads_after) == 4
    main_after = client.get(f"/api/threads/{main_id}/messages").json()
    assert [m["id"] for m in main_after["messages"]] == [m1_id, m2_id, m3_id, m4_id]


def test_thread_error_envelopes_and_404_fork_validation(client):
    _register_and_login(client, "ErrUser", "p5_err@hmc.edu")
    p_res = client.post("/api/projects", json={"title": "ErrProj", "description": "Desc"})
    project_id = p_res.json()["id"]
    main_id = client.get(f"/api/projects/{project_id}/threads").json()[0]["id"]

    # Non-existent message id returns 404
    bad_fork = client.post(
        f"/api/threads/{main_id}/fork",
        json={"fork_from_message_id": 999999, "label": "Invalid"},
    )
    assert bad_fork.status_code == 404

    # 503 when Gemini missing API key must not persist orphan messages
    mock_svc = MagicMock(spec=gemini_mod.GeminiService)
    mock_svc.project_chat.side_effect = GeminiConfigurationError("missing key")
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    err_res = client.post(
        f"/api/threads/{main_id}/messages",
        json={"message": "Will fail"},
    )
    assert err_res.status_code == 503
    assert err_res.json()["error"] == "GEMINI_NOT_CONFIGURED"
    assert client.get(f"/api/threads/{main_id}/messages").json()["messages"] == []
