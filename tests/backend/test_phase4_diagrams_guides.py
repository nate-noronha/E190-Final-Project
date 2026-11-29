"""
Phase 4 tests: Visual System Block Diagram (Mermaid) & External Reference Guides.
"""
import os
import sqlite3
from unittest.mock import MagicMock

from sqlalchemy import inspect
from sqlmodel import Session

from app.database import get_engine, init_db, reset_engine
from app.main import app
from app.models.domain import Project
from app.models.enums import (
    BOMSourceStatusEnum,
    FacilityEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)
from app.routers.projects import get_gemini_service
import app.services.gemini as gemini_mod


def _register_and_login(client, name: str, email: str) -> int:
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "password123", "role": "student"},
    )
    assert res.status_code == 201
    return res.json()["id"]


# ---------------------------------------------------------------------------
# Unit tests: Mermaid & External Guide sanitization + Gemini output parsing
# ---------------------------------------------------------------------------


def test_sanitize_mermaid_diagram_strips_fences_and_blanks():
    fenced = "```mermaid\nflowchart LR\n  A[\"Power\"] --> B[\"MCU\"]\n```"
    assert gemini_mod.sanitize_mermaid_diagram(fenced) == (
        "flowchart LR\n  A[\"Power\"] --> B[\"MCU\"]"
    )
    assert gemini_mod.sanitize_mermaid_diagram("  flowchart TD\n  X --> Y  ") == (
        "flowchart TD\n  X --> Y"
    )
    assert gemini_mod.sanitize_mermaid_diagram("   ") is None
    assert gemini_mod.sanitize_mermaid_diagram(None) is None


def test_sanitize_external_guides_filters_unsafe_urls_and_deduplicates():
    raw = [
        {
            "title": "Solar Tracker Build",
            "source": "Instructables",
            "url": "https://www.instructables.com/circuits/projects/",
            "why_helpful": "Wiring and servo mount ideas.",
        },
        {
            "title": "XSS Attempt",
            "source": "Evil",
            "url": "javascript:alert(1)",
            "why_helpful": "Should be rejected.",
        },
        {
            "title": "Relative Link",
            "source": "Internal",
            "url": "/local/path",
            "why_helpful": "Should be rejected.",
        },
        {
            "title": "Solar Tracker Build Duplicate",
            "source": "Instructables",
            "url": "https://www.instructables.com/circuits/projects",
            "why_helpful": "Duplicate without trailing slash.",
        },
        {
            "title": "Adafruit Stepper Guide",
            "source": "Adafruit Learn",
            "url": "https://learn.adafruit.com/",
            "why_helpful": "Driver current limit tuning reference.",
        },
    ]
    cleaned = gemini_mod.sanitize_external_guides(raw)
    assert len(cleaned) == 2
    assert cleaned[0]["url"] == "https://www.instructables.com/circuits/projects/"
    assert cleaned[1]["source"] == "Adafruit Learn"


def test_build_fallback_block_diagram_produces_safe_flowchart():
    steps = [
        {"title": 'Cut "6061" [bar] stock', "subsystem": SubsystemEnum.MECHANICAL},
        {"title": "Flash ESP32 firmware", "subsystem": SubsystemEnum.FIRMWARE},
    ]
    mermaid_code = gemini_mod.build_fallback_block_diagram("Test Project", steps)
    assert mermaid_code.startswith("flowchart LR")
    assert 'S1["MECHANICAL:' in mermaid_code
    assert 'S1 --> S2' in mermaid_code
    assert "[bar]" not in mermaid_code

    empty_mermaid = gemini_mod.build_fallback_block_diagram("Empty Build", [])
    assert empty_mermaid == 'flowchart LR\n  P1["Empty Build"]'


def test_gemini_service_parses_block_diagram_and_guides():
    expected = gemini_mod.GeminiProjectPlanOutput(
        summary="Build a compact CNC plotter.",
        steps=[
            gemini_mod.GeminiStepOutput(
                step_order=1,
                subsystem=SubsystemEnum.MECHANICAL,
                title="Assemble X-Y gantry",
                instructions="Bolt rails to aluminum extrusion frame.",
                facility=FacilityEnum.MAKERSPACE,
                safety_level=SafetyLevelEnum.NORMAL,
                requires_steward_signoff=False,
                safety_notes=None,
            )
        ],
        bom_items=[
            gemini_mod.GeminiBOMOutput(
                part_name="TMC2209 Driver",
                quantity_needed=2,
                source_status=BOMSourceStatusEnum.IN_STOCK_ON_CAMPUS,
                facility=FacilityEnum.EE_STOCKROOM,
                external_purchase_note=None,
            )
        ],
        block_diagram_mermaid='flowchart LR\n  PSU["12V PSU"] --> DRV["TMC2209"] --> GANTRY["XY Gantry"]',
        external_guides=[
            gemini_mod.GeminiExternalGuideOutput(
                title="GRBL CNC Wiring Reference",
                source="Instructables",
                url="https://www.instructables.com/circuits/projects/",
                why_helpful="Shows limit switch and stepper wiring layout.",
            )
        ],
    )

    mock_resp = MagicMock()
    mock_resp.text = expected.model_dump_json()
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_resp

    svc = gemini_mod.GeminiService(client=mock_client)
    out = svc.generate_project_plan("Mini CNC Plotter", "2D pen plotter")

    assert out.block_diagram_mermaid == expected.block_diagram_mermaid
    assert len(out.external_guides) == 1
    assert out.external_guides[0].title == "GRBL CNC Wiring Reference"


# ---------------------------------------------------------------------------
# Integration tests: generate-steps persistence, fallback, GET, and migration
# ---------------------------------------------------------------------------


def test_generate_steps_persists_sanitized_diagram_and_guides_across_reset(client):
    _register_and_login(client, "Phase4 Student", "phase4@hmc.edu")

    plan = gemini_mod.GeminiProjectPlanOutput(
        summary="Autonomous rover chassis and sensor suite.",
        steps=[
            {
                "step_order": 1,
                "subsystem": SubsystemEnum.MECHANICAL,
                "title": "Laser cut top deck",
                "instructions": "Cut acrylic mounting plate on Boss Laser.",
                "facility": FacilityEnum.MAKERSPACE,
                "safety_level": SafetyLevelEnum.NORMAL,
                "requires_steward_signoff": False,
                "safety_notes": None,
            }
        ],
        bom_items=[],
        block_diagram_mermaid='```mermaid\nflowchart TD\n  BAT["Battery"] --> ESP["ESP32-S3"]\n```',
        external_guides=[
            {
                "title": "Hackaday Rover Logs",
                "source": "Hackaday",
                "url": "https://hackaday.io/projects",
                "why_helpful": "Chassis geometry and battery placement ideas.",
            },
            {
                "title": "Blocked Script Link",
                "source": "Bad",
                "url": "javascript:evil()",
                "why_helpful": "Must be stripped.",
            },
        ],
    )
    mock_svc = MagicMock(spec=gemini_mod.GeminiService)
    mock_svc.generate_project_plan.return_value = plan
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post(
        "/api/projects",
        json={"title": "Rover Deck", "description": "Compact campus rover"},
    )
    project_id = p_res.json()["id"]

    gen_res = client.post(f"/api/projects/{project_id}/generate-steps")
    assert gen_res.status_code == 200
    gen_data = gen_res.json()
    assert gen_data["block_diagram_mermaid"] == 'flowchart TD\n  BAT["Battery"] --> ESP["ESP32-S3"]'
    assert len(gen_data["external_guides"]) == 1
    assert gen_data["external_guides"][0]["source"] == "Hackaday"

    # Survives DB engine reset and appears in GET /api/projects/{id} and ?mine=true
    reset_engine()
    get_res = client.get(f"/api/projects/{project_id}")
    assert get_res.status_code == 200
    assert get_res.json()["block_diagram_mermaid"] == gen_data["block_diagram_mermaid"]
    assert get_res.json()["external_guides"] == gen_data["external_guides"]

    mine_res = client.get("/api/projects?mine=true")
    assert mine_res.status_code == 200
    assert mine_res.json()[0]["block_diagram_mermaid"] == gen_data["block_diagram_mermaid"]


def test_generate_steps_builds_fallback_diagram_when_omitted(client):
    _register_and_login(client, "Fallback User", "fallback_p4@hmc.edu")

    plan = gemini_mod.GeminiProjectPlanOutput(
        summary="Simple bracket.",
        steps=[
            {
                "step_order": 1,
                "subsystem": SubsystemEnum.MECHANICAL,
                "title": "Mill aluminum plate",
                "instructions": "Face and drill mounting holes.",
                "facility": FacilityEnum.MACHINE_SHOP,
                "safety_level": SafetyLevelEnum.NORMAL,
                "requires_steward_signoff": False,
                "safety_notes": None,
            },
            {
                "step_order": 2,
                "subsystem": SubsystemEnum.ASSEMBLY,
                "title": "Install M4 fasteners",
                "instructions": "Torque screws snugly.",
                "facility": FacilityEnum.MACHINE_SHOP,
                "safety_level": SafetyLevelEnum.NORMAL,
                "requires_steward_signoff": False,
                "safety_notes": None,
            },
        ],
        bom_items=[],
        block_diagram_mermaid=None,
        external_guides=[],
    )
    mock_svc = MagicMock(spec=gemini_mod.GeminiService)
    mock_svc.generate_project_plan.return_value = plan
    app.dependency_overrides[get_gemini_service] = lambda: mock_svc

    p_res = client.post("/api/projects", json={"title": "Bracket", "description": "Mounting bracket"})
    project_id = p_res.json()["id"]

    gen_res = client.post(f"/api/projects/{project_id}/generate-steps")
    assert gen_res.status_code == 200
    diagram = gen_res.json()["block_diagram_mermaid"]
    assert diagram is not None
    assert diagram.startswith("flowchart LR")
    assert "Mill aluminum plate" in diagram
    assert "S1 --> S2" in diagram


def test_init_db_idempotent_phase4_columns_migration(tmp_path):
    """Verify init_db() adds block_diagram_mermaid & external_guides_json idempotently."""
    db_file = tmp_path / "phase3_projects.db"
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
                current_step_order INTEGER NOT NULL DEFAULT 1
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
        assert {"block_diagram_mermaid", "external_guides_json"}.issubset(cols_first)

        init_db()
        cols_second = {col["name"] for col in inspect(get_engine()).get_columns("projects")}
        assert {"block_diagram_mermaid", "external_guides_json"}.issubset(cols_second)
    finally:
        reset_engine()
        if original_db_url is not None:
            os.environ["DATABASE_URL"] = original_db_url
        else:
            os.environ.pop("DATABASE_URL", None)
        reset_engine()
