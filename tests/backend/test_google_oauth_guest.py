"""
Tests for Google/Gmail OAuth 2.0 Sign-In, Guest Mode previews/save, pre-signup Gmail
teammate invites, and strict private project sync isolation.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import inspect, text
from sqlmodel import Session, select

from app.database import get_engine, init_db, reset_engine
from app.main import app
from app.models.domain import Project, User
from app.models.enums import BOMSourceStatusEnum, FacilityEnum, SafetyLevelEnum, SubsystemEnum
from app.routers.auth import get_google_oauth_service
from app.routers.projects import get_gemini_service
from app.services.gemini import (
    GeminiBOMOutput,
    GeminiDiscoveryOutput,
    GeminiDiscoveryQuestion,
    GeminiProjectPlanOutput,
    GeminiService,
    GeminiStepOutput,
)
from app.services.google_oauth import GOOGLE_TOKEN_URL, GOOGLE_USERINFO_URL, GoogleOAuthService


def _make_google_service(sub: str, email: str, name: str) -> GoogleOAuthService:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == GOOGLE_TOKEN_URL:
            return httpx.Response(200, json={"access_token": "tok_test_123", "token_type": "Bearer"})
        if str(request.url) == GOOGLE_USERINFO_URL:
            return httpx.Response(
                200,
                json={
                    "sub": sub,
                    "email": email,
                    "name": name,
                    "email_verified": True,
                },
            )
        return httpx.Response(404)

    return GoogleOAuthService(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )


def _google_sign_in(client, sub: str, email: str, name: str):
    svc = _make_google_service(sub=sub, email=email, name=name)
    app.dependency_overrides[get_google_oauth_service] = lambda: svc
    try:
        login_res = client.get("/api/auth/google/login", follow_redirects=False)
        assert login_res.status_code == 302
        qs = parse_qs(urlparse(login_res.headers["location"]).query)
        state = qs["state"][0]

        cb_res = client.get(
            f"/api/auth/google/callback?code=fake_code&state={state}",
            follow_redirects=False,
        )
        assert cb_res.status_code == 302
        assert cb_res.headers["location"] == "/?signed_in=google"
        return cb_res
    finally:
        app.dependency_overrides.pop(get_google_oauth_service, None)


def test_google_oauth_providers_login_callback_and_state_csrf(client, session, monkeypatch):
    """Google OAuth reports status cleanly, validates CSRF state, and persists google_sub across restart."""
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)

    prov_off = client.get("/api/auth/providers")
    assert prov_off.status_code == 200
    assert prov_off.json() == {"google_enabled": False}

    unconf_login = client.get("/api/auth/google/login", follow_redirects=False)
    assert unconf_login.status_code == 503
    assert unconf_login.json()["error"] == "GOOGLE_OAUTH_NOT_CONFIGURED"

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-google-client-secret")

    prov_on = client.get("/api/auth/providers")
    assert prov_on.status_code == 200
    assert prov_on.json() == {"google_enabled": True}

    # CSRF state mismatch rejected cleanly
    bad_cb = client.get("/api/auth/google/callback?code=abc&state=wrong", follow_redirects=False)
    assert bad_cb.status_code == 302
    assert "auth_error=invalid_state" in bad_cb.headers["location"]

    _google_sign_in(client, sub="g-sub-alice-001", email="alice.maker@gmail.com", name="Alice Maker")

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    me_body = me_res.json()
    assert me_body["authenticated"] is True
    assert me_body["auth_enabled"] is True
    assert me_body["user"]["email"] == "alice.maker@gmail.com"
    assert me_body["user"]["name"] == "Alice Maker"

    reset_engine()
    with Session(get_engine()) as verify_sess:
        db_user = verify_sess.exec(
            select(User).where(User.google_sub == "g-sub-alice-001")
        ).one()
        assert db_user.email == "alice.maker@gmail.com"


def test_guest_mode_flow_zero_db_writes_then_save_on_google_signin(client, session, monkeypatch):
    """Guests can run Discovery -> Preview Plan -> Guest Chat with 0 DB writes, then save privately on sign-in."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-google-client-secret")

    class SpyGemini(GeminiService):
        def generate_discovery_questions(self, idea: str) -> GeminiDiscoveryOutput:
            return GeminiDiscoveryOutput(
                project_title="Smart Desk Lamp",
                vision_summary="Rotary dimmer desk lamp with warm LED strip.",
                questions=[
                    GeminiDiscoveryQuestion(
                        id="power",
                        category="constraints",
                        question="USB-C or 12V wall adapter?",
                        placeholder="e.g., 5V USB-C",
                    )
                ],
            )

        def generate_project_plan(self, title: str, description: str) -> GeminiProjectPlanOutput:
            return GeminiProjectPlanOutput(
                summary="Laser-cut wood base with Arduino Nano dimmer.",
                steps=[
                    GeminiStepOutput(
                        step_order=1,
                        subsystem=SubsystemEnum.MECHANICAL,
                        title="Laser Cut Lamp Base",
                        instructions="Cut 6mm birch plywood sheets on Epilog laser.",
                        facility=FacilityEnum.MAKERSPACE,
                        safety_level=SafetyLevelEnum.NORMAL,
                        requires_steward_signoff=False,
                    ),
                    GeminiStepOutput(
                        step_order=2,
                        subsystem=SubsystemEnum.ELECTRICAL,
                        title="Solder MOSFET Dimmer",
                        instructions="Connect IRLZ44N gate with 220-ohm resistor.",
                        facility=FacilityEnum.EE_STOCKROOM,
                        safety_level=SafetyLevelEnum.NORMAL,
                        requires_steward_signoff=False,
                    ),
                ],
                bom_items=[
                    GeminiBOMOutput(
                        part_name="Arduino Nano",
                        quantity_needed=1,
                        source_status=BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED,
                    )
                ],
            )

        def project_chat(
            self,
            title: str,
            description: str,
            steps: list,
            history: list,
            user_message: str,
            active_step=None,
            subsystem_focus=None,
            team_context=None,
        ) -> str:
            step_hint = f"Step {active_step.step_order}" if active_step else "General"
            return f"[{step_hint}] Use pin D9 (PWM) for the MOSFET gate."

    spy = SpyGemini()
    app.dependency_overrides[get_gemini_service] = lambda: spy
    try:
        # 1. Guest discovery -> succeeds unauthenticated, saves 0 rows
        disc = client.post("/api/projects/discover", json={"idea": "Dimmable desk lamp"})
        assert disc.status_code == 200
        draft = disc.json()["draft"]
        assert session.exec(select(Project)).all() == []

        # 2. Guest preview-plan -> returns plan without persisting to Postgres
        prev = client.post(
            "/api/projects/preview-plan",
            json={
                "title": draft["title"],
                "idea": draft["description"],
                "discovery_answers": "5V USB-C power",
            },
        )
        assert prev.status_code == 200
        prev_data = prev.json()
        assert prev_data["saved"] is False
        assert prev_data["id"] is None
        assert len(prev_data["steps"]) == 2
        assert session.exec(select(Project)).all() == []

        # 3. Guest chat -> succeeds unauthenticated, scoped to Step 2
        gchat = client.post(
            "/api/projects/guest-chat",
            json={
                "title": prev_data["title"],
                "description": prev_data["description"],
                "steps": prev_data["steps"],
                "active_step_order": 2,
                "message": "Which pin for PWM?",
                "history": [],
            },
        )
        assert gchat.status_code == 200
        assert "[Step 2]" in gchat.json()["reply"]
        assert session.exec(select(Project)).all() == []
    finally:
        app.dependency_overrides.pop(get_gemini_service, None)

    # 4. Guest signs in with Google and saves their preview plan privately (zero LLM calls)
    _google_sign_in(client, sub="g-sub-guest-002", email="guest.builder@gmail.com", name="Guest Builder")
    save_res = client.post(
        "/api/projects/save-guest",
        json={
            "title": prev_data["title"],
            "description": prev_data["description"],
            "plan_summary": prev_data["plan_summary"],
            "discovery_notes": prev_data["discovery_notes"],
            "block_diagram_mermaid": prev_data["block_diagram_mermaid"],
            "external_guides": prev_data["external_guides"],
            "steps": prev_data["steps"],
            "bom_items": prev_data["bom_items"],
        },
    )
    assert save_res.status_code == 201
    saved = save_res.json()
    assert saved["id"] is not None
    assert saved["invite_code"]
    assert len(saved["steps"]) == 2
    assert len(saved["bom_items"]) == 1

    # 5. Privacy isolation: outsider & signed-out visitors CANNOT see Guest Builder's project
    client.cookies.clear()
    assert client.get("/api/projects").json() == []
    assert client.get(f"/api/projects/{saved['id']}").status_code == 401

    _google_sign_in(client, sub="g-sub-other-003", email="other.student@gmail.com", name="Other Student")
    assert client.get("/api/projects").json() == []
    assert client.get("/api/projects?mine=true").json() == []
    assert client.get(f"/api/projects/{saved['id']}").status_code == 403


def test_presignup_gmail_invite_links_teammate_on_google_signin(client, session, monkeypatch):
    """Inviting a teammate's Gmail before they sign in pre-assigns steps and links automatically on Google login."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-google-client-secret")

    _google_sign_in(client, sub="g-sub-lead-1", email="lead@gmail.com", name="Team Lead")
    lead_id = client.get("/api/auth/me").json()["user"]["id"]

    saved = client.post(
        "/api/projects/save-guest",
        json={
            "title": "Rover Chassis",
            "description": "4WD aluminum rover with ESP32 controller",
            "steps": [
                {
                    "step_order": 1,
                    "subsystem": "electrical",
                    "title": "Wire Motor Drivers",
                    "instructions": "Connect dual drivers to ESP32.",
                }
            ],
            "bom_items": [],
        },
    ).json()
    pid = saved["id"]

    # Invite teammate@gmail.com BEFORE teammate has ever signed into Wally
    inv = client.post(
        f"/api/projects/{pid}/members",
        json={"email": "maya.rodriguez@gmail.com", "assigned_subsystem": "electrical"},
    )
    assert inv.status_code == 201
    inv_data = inv.json()
    assert any(m["email"] == "maya.rodriguez@gmail.com" for m in inv_data["members"])
    elec_step = inv_data["steps"][0]
    assert elec_step["assigned_to_user_id"] != lead_id
    assert elec_step["assigned_to_name"] == "Maya Rodriguez"

    # Now Maya signs in with Google -> upgrades placeholder user & sees shared project + assigned step
    client.cookies.clear()
    _google_sign_in(client, sub="g-sub-maya-99", email="maya.rodriguez@gmail.com", name="Maya R. (HMC)")

    maya_sync = client.get("/api/projects?mine=true")
    assert maya_sync.status_code == 200
    assert [p["id"] for p in maya_sync.json()] == [pid]
    assert maya_sync.json()[0]["steps"][0]["assigned_to_name"] == "Maya R. (HMC)"


def test_init_db_idempotent_google_sub_migration(tmp_path, monkeypatch):
    """init_db() adds users.google_sub idempotently to pre-existing DBs."""
    sqlite_file = tmp_path / "legacy_google_sub.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{sqlite_file}")
    reset_engine()
    engine = get_engine()

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), "
                "password_hash VARCHAR(255), role VARCHAR(32), created_at DATETIME)"
            )
        )

    init_db()
    init_db()

    user_cols = {c["name"] for c in inspect(get_engine()).get_columns("users")}
    assert "google_sub" in user_cols
    reset_engine()


def test_guest_chat_runs_real_gemini_prompt_builder_with_active_step(client):
    """Regression: /guest-chat with real GeminiService.project_chat must not 500 on step fields."""
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text="Check battery polarity before soldering XT60."
    )
    real_gemini = GeminiService(client=mock_client)
    app.dependency_overrides[get_gemini_service] = lambda: real_gemini
    try:
        res = client.post(
            "/api/projects/guest-chat",
            json={
                "title": "Custom Electric Skateboard",
                "description": "Belt-driven dual-motor electric longboard",
                "steps": [
                    {
                        "step_order": 1,
                        "subsystem": "electrical",
                        "title": "Wire 10S Li-Ion Pack",
                        "instructions": "Solder XT60 connector to BMS output.",
                        "facility": "ee_stockroom",
                        "safety_level": "steward_sign_off_required",
                        "requires_steward_signoff": True,
                        "safety_notes": "Check battery polarity",
                        "is_completed": False,
                    }
                ],
                "active_step_order": 1,
                "message": "What wire gauge should I use?",
                "history": [],
            },
        )
        assert res.status_code == 200
        assert res.json()["reply"] == "Check battery polarity before soldering XT60."
        sys_prompt = mock_client.models.generate_content.call_args.kwargs["config"].system_instruction
        assert "[STEWARD SIGN-OFF REQUIRED]" in sys_prompt
        assert "Check battery polarity" in sys_prompt
    finally:
        app.dependency_overrides.pop(get_gemini_service, None)
