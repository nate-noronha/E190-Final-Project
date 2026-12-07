"""
Phase 7 backend tests: Live HMC Makerspace/Machine Shop scraper & DigiKey API v4 integration.
"""

import json

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlmodel import Session, select

from app.database import get_engine, init_db, reset_engine
from app.integrations.digikey import DigiKeyService
from app.integrations.hmc_scraper import (
    HMCScraperService,
    MACHINE_SHOP_METAL_URL,
    MACHINE_SHOP_WOOD_URL,
    MAKERSPACE_CERTS_URL,
    MAKERSPACE_INVENTORY_URL,
    parse_google_sites_machines,
    parse_makerspace_certifications,
)
from app.main import app
from app.models.domain import InventoryItem, MachineEquipment, Project, ProjectBOMItem
from app.models.enums import BOMSourceStatusEnum, FacilityEnum, SafetyLevelEnum, SubsystemEnum
from app.routers.integrations import get_digikey_service, get_hmc_scraper
from app.routers.projects import get_gemini_service
from app.services.gemini import (
    GeminiBOMOutput,
    GeminiProjectPlanOutput,
    GeminiService,
    GeminiStepOutput,
)

_SAMPLE_METAL_HTML = """
<html><body><div role="main">
  <h1>METAL Shop</h1>
  <h3>Lathe\t\t\tOvens</h3>
  <h3>Mill\t\t\tSandblaster</h3>
  <h3>Horizontal Bandsaw</h3>
</div></body></html>
"""

_SAMPLE_WOOD_HTML = """
<html><body><div role="main">
  <h1>Wood Shop</h1>
  <h3>Table Saw (Sawstop)\t\t\tMiter (Chop) saw</h3>
  <h3>CNC ROUTER (SHOPBOT)</h3>
</div></body></html>
"""

_SAMPLE_CERTS = [
    {"name": "General Safety", "description": "Required prerequisite safety quiz."},
    {"name": "Laser Cutting", "description": "Epilog and Full Spectrum laser cutters."},
    {"name": "3D Printing", "description": "Prusa MK4 and Bambu Lab FDM printers."},
    {"name": "Wazer Waterjet", "description": "Desktop abrasive waterjet cutter."},
]


def test_hmc_scraper_parsers_and_sync_persistence_across_engine_reset(
    client: TestClient, session: Session
):
    """Explicit HMC sync parses real Makerspace JSON + Machine Shop HTML and persists across reset."""
    assert parse_google_sites_machines(_SAMPLE_METAL_HTML) == [
        "Lathe",
        "Ovens",
        "Mill",
        "Sandblaster",
        "Horizontal Bandsaw",
    ]
    certs = parse_makerspace_certifications(_SAMPLE_CERTS)
    assert [c["name"] for c in certs] == ["Laser Cutting", "3D Printing", "Wazer Waterjet"]

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == MAKERSPACE_CERTS_URL:
            return httpx.Response(200, json=_SAMPLE_CERTS)
        if url == MAKERSPACE_INVENTORY_URL:
            return httpx.Response(401, json={"error": "Unauthorized"})
        if url == MACHINE_SHOP_METAL_URL:
            return httpx.Response(200, text=_SAMPLE_METAL_HTML)
        if url == MACHINE_SHOP_WOOD_URL:
            return httpx.Response(200, text=_SAMPLE_WOOD_HTML)
        return httpx.Response(404)

    scraper = HMCScraperService(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    app.dependency_overrides[get_hmc_scraper] = lambda: scraper
    try:
        res = client.post("/api/integrations/hmc/sync")
        assert res.status_code == 200
        body = res.json()
        assert body["synced_equipment_count"] == 11
        assert body["synced_inventory_count"] == 0
        assert any("401" in w for w in body["warnings"])
    finally:
        app.dependency_overrides.pop(get_hmc_scraper, None)

    # Simulate restart and confirm DB-only GET returns persisted equipment cleanly
    reset_engine()
    eq_res = client.get("/api/integrations/hmc/equipment?facility=machine_shop")
    assert eq_res.status_code == 200
    metal_names = [e["name"] for e in eq_res.json()]
    assert "Lathe" in metal_names
    assert "Mill" in metal_names

    maker_res = client.get("/api/integrations/hmc/equipment?facility=makerspace")
    assert maker_res.status_code == 200
    assert "Wazer Waterjet" in [e["name"] for e in maker_res.json()]


def test_live_shop_context_injected_into_gemini_plan_generation(
    client: TestClient, session: Session
):
    """Synced HMC equipment & inventory are injected into Gemini generate_project_plan prompt."""
    session.add(
        MachineEquipment(
            name="Bridgeport Mill",
            facility=FacilityEnum.MACHINE_SHOP,
            status="operational",
            source_url=MACHINE_SHOP_METAL_URL,
        )
    )
    session.add(
        InventoryItem(
            sku="MS-6061-TEST",
            name="6061 Aluminum Bar",
            category="Raw Stock",
            facility=FacilityEnum.MACHINE_SHOP,
            location="BIN MS-01",
            quantity=12,
            unit="pcs",
        )
    )
    session.commit()

    captured: dict[str, str] = {}

    class SpyGemini(GeminiService):
        def generate_project_plan(self, title: str, description: str) -> GeminiProjectPlanOutput:
            captured["description"] = description
            return GeminiProjectPlanOutput(
                title=title,
                summary="Plan using live shop capabilities.",
                steps=[
                    GeminiStepOutput(
                        step_order=1,
                        subsystem=SubsystemEnum.MECHANICAL,
                        title="Mill Bracket",
                        instructions="Mill 6061 bracket on Bridgeport Mill.",
                        facility=FacilityEnum.MACHINE_SHOP,
                        safety_level=SafetyLevelEnum.STEWARD_SIGN_OFF_REQUIRED,
                        requires_steward_signoff=True,
                    )
                ],
                bom_items=[
                    GeminiBOMOutput(
                        part_name="ESP32-S3-DevKitC-1",
                        quantity_needed=1,
                        source_status=BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED,
                    )
                ],
            )

    app.dependency_overrides[get_gemini_service] = lambda: SpyGemini()
    try:
        u_res = client.post(
            "/api/users",
            json={"name": "Shop Builder", "email": "shop@hmc.edu", "role": "student"},
        )
        uid = u_res.json()["id"]
        p_res = client.post(
            "/api/projects",
            json={"title": "Bracket Test", "description": "Custom bracket", "student_id": uid},
        )
        pid = p_res.json()["id"]
        g_res = client.post(f"/api/projects/{pid}/generate-steps")
        assert g_res.status_code == 200
        assert "Bridgeport Mill" in captured["description"]
        assert "6061 Aluminum Bar" in captured["description"]
    finally:
        app.dependency_overrides.pop(get_gemini_service, None)


def test_digikey_oauth2_search_pinout_extraction_and_honest_503(
    client: TestClient, session: Session, monkeypatch
):
    """Unconfigured DigiKey returns honest 503; configured OAuth2+v4 enriches BOM & pinouts."""
    monkeypatch.delenv("DIGIKEY_CLIENT_ID", raising=False)
    monkeypatch.delenv("DIGIKEY_CLIENT_SECRET", raising=False)

    # Register two users so we verify session auth + cross-user 403 isolation too
    owner_res = client.post(
        "/api/auth/register",
        json={"name": "Alice", "email": "alice_dk@hmc.edu", "password": "password123"},
    )
    assert owner_res.status_code == 201
    owner_id = owner_res.json()["id"]

    proj_res = client.post(
        "/api/projects",
        json={"title": "Plant Waterer", "description": "ESP32 plant waterer", "student_id": owner_id},
    )
    pid = proj_res.json()["id"]

    ext_bom = ProjectBOMItem(
        project_id=pid,
        part_name="ESP32-S3-WROOM-1",
        quantity_needed=1,
        source_status=BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED,
    )
    campus_bom = ProjectBOMItem(
        project_id=pid,
        part_name="6061 Aluminum Bar",
        quantity_needed=1,
        source_status=BOMSourceStatusEnum.IN_STOCK_ON_CAMPUS,
    )
    session.add(ext_bom)
    session.add(campus_bom)
    session.commit()

    # 1. Missing keys -> honest 503 DIGIKEY_NOT_CONFIGURED
    unconf = client.post(f"/api/projects/{pid}/bom/enrich-digikey")
    assert unconf.status_code == 503
    assert unconf.json()["error"] == "DIGIKEY_NOT_CONFIGURED"

    # 2. With keys + mocked DigiKey v4 OAuth2 & Keyword Search -> enriches & persists across restart
    monkeypatch.setenv("DIGIKEY_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("DIGIKEY_CLIENT_SECRET", "test-client-secret")

    def dk_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "dk_tok_123", "expires_in": 600})
        if request.url.path == "/products/v4/search/keyword":
            assert request.headers.get("X-DIGIKEY-Client-Id") == "test-client-id"
            assert request.headers.get("Authorization") == "Bearer dk_tok_123"
            body = json.loads(request.content.decode())
            assert "ESP32-S3" in body["Keywords"]
            return httpx.Response(
                200,
                json={
                    "Products": [
                        {
                            "ManufacturerProductNumber": "ESP32-S3-WROOM-1-N8",
                            "UnitPrice": 3.45,
                            "QuantityAvailable": 4200,
                            "ProductUrl": "https://www.digikey.com/en/products/detail/espressif/ESP32-S3-WROOM-1-N8/15295890",
                            "DatasheetUrl": "https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_datasheet_en.pdf",
                            "ProductVariations": [
                                {"DigiKeyProductNumber": "1965-ESP32-S3-WROOM-1-N8-ND"}
                            ],
                            "Parameters": [
                                {"ParameterText": "Package / Case", "ValueText": "41-SMD Module"},
                                {"ParameterText": "Number of I/O", "ValueText": "36"},
                                {"ParameterText": "Voltage - Supply", "ValueText": "3V ~ 3.6V"},
                            ],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    dk_svc = DigiKeyService(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(dk_handler))
    )
    app.dependency_overrides[get_digikey_service] = lambda: dk_svc
    try:
        status_res = client.get("/api/integrations/digikey/status")
        assert status_res.status_code == 200
        assert status_res.json()["configured"] is True

        enrich_res = client.post(f"/api/projects/{pid}/bom/enrich-digikey")
        assert enrich_res.status_code == 200
        edata = enrich_res.json()
        assert edata["enriched_count"] == 1
        updated_ext = next(b for b in edata["bom_items"] if b["part_name"] == "ESP32-S3-WROOM-1")
        assert updated_ext["digikey_part_number"] == "1965-ESP32-S3-WROOM-1-N8-ND"
        assert updated_ext["unit_price_usd"] == 3.45
        assert "41-SMD Module" in updated_ext["pinout_summary"]
        assert "Number of I/O: 36" in updated_ext["pinout_summary"]
        assert updated_ext["datasheet_url"].endswith(".pdf")
        assert updated_ext["digikey_status"] == "found"
        campus = next(b for b in edata["bom_items"] if b["part_name"] == "6061 Aluminum Bar")
        assert campus["digikey_status"] is None  # campus stock is never looked up

        # Cross-user isolation check
        client.post(
            "/api/auth/register",
            json={"name": "Outsider", "email": "outsider_dk@hmc.edu", "password": "password123"},
        )
        forbidden = client.post(f"/api/projects/{pid}/bom/enrich-digikey")
        assert forbidden.status_code == 403
    finally:
        app.dependency_overrides.pop(get_digikey_service, None)

    reset_engine()
    with Session(get_engine()) as verify_sess:
        persisted = verify_sess.exec(
            select(ProjectBOMItem).where(
                ProjectBOMItem.project_id == pid,
                ProjectBOMItem.part_name == "ESP32-S3-WROOM-1",
            )
        ).one()
        assert persisted.digikey_part_number == "1965-ESP32-S3-WROOM-1-N8-ND"
        assert persisted.unit_price_usd == 3.45
        assert "Number of I/O: 36" in (persisted.pinout_summary or "")
        assert persisted.digikey_status == "found"


def test_init_db_idempotent_phase7_bom_columns_migration(tmp_path, monkeypatch):
    """init_db() adds Phase 7 DigiKey BOM columns to pre-existing DBs idempotently."""
    sqlite_file = tmp_path / "legacy_phase7.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{sqlite_file}")
    reset_engine()
    engine = get_engine()

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE project_bom_items ("
                "id INTEGER PRIMARY KEY, project_id INTEGER, part_name VARCHAR(200), "
                "quantity_needed INTEGER, source_status VARCHAR(64), "
                "inventory_item_id INTEGER, external_purchase_note TEXT)"
            )
        )

    init_db()
    init_db()  # second run must remain idempotent

    cols = {c["name"] for c in inspect(get_engine()).get_columns("project_bom_items")}
    for expected in (
        "digikey_part_number",
        "manufacturer_part_number",
        "unit_price_usd",
        "stock_available",
        "product_url",
        "datasheet_url",
        "pinout_summary",
        "digikey_status",
    ):
        assert expected in cols
    reset_engine()


def test_digikey_no_match_is_saved_as_not_found(client: TestClient, session: Session, monkeypatch):
    """A part DigiKey can't find is remembered as not_found so the BOM can say so."""
    monkeypatch.setenv("DIGIKEY_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("DIGIKEY_CLIENT_SECRET", "test-client-secret")

    owner_res = client.post(
        "/api/auth/register",
        json={"name": "Bea", "email": "bea_dk@hmc.edu", "password": "password123"},
    )
    owner_id = owner_res.json()["id"]
    pid = client.post(
        "/api/projects",
        json={"title": "Odd Part", "description": "Uses a custom part", "student_id": owner_id},
    ).json()["id"]
    session.add(
        ProjectBOMItem(
            project_id=pid,
            part_name="Hand-carved walnut knob",
            quantity_needed=1,
            source_status=BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED,
        )
    )
    session.commit()

    def dk_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 600})
        if request.url.path == "/products/v4/search/keyword":
            return httpx.Response(200, json={"Products": []})
        return httpx.Response(404)

    dk_svc = DigiKeyService(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(dk_handler))
    )
    app.dependency_overrides[get_digikey_service] = lambda: dk_svc
    try:
        res = client.post(f"/api/projects/{pid}/bom/enrich-digikey")
    finally:
        app.dependency_overrides.pop(get_digikey_service, None)

    assert res.status_code == 200
    data = res.json()
    assert data["enriched_count"] == 0
    item = data["bom_items"][0]
    assert item["digikey_status"] == "not_found"
    assert item["digikey_part_number"] is None

    reset_engine()
    with Session(get_engine()) as verify_sess:
        persisted = verify_sess.exec(
            select(ProjectBOMItem).where(ProjectBOMItem.project_id == pid)
        ).one()
        assert persisted.digikey_status == "not_found"


def test_digikey_keyword_candidates_simplify_llm_part_names():
    """LLM part names fall back to simpler DigiKey keywords, most specific first."""
    from app.integrations.digikey import keyword_candidates

    assert keyword_candidates("Capacitive Soil Moisture Sensor v1.2") == [
        "Capacitive Soil Moisture Sensor v1.2",
        "Capacitive Soil Moisture Sensor",
    ]
    assert keyword_candidates("ESP8266 or ESP32 Wi-Fi Microcontroller")[1] == "ESP8266 Wi-Fi Microcontroller"
    assert keyword_candidates("TMC2209 (SilentStepStick) Driver")[1] == "TMC2209 Driver"
    assert keyword_candidates("Micro-USB or USB-C Cable and Wall Power Adapter")[-1] == "Micro-USB Cable"
    assert keyword_candidates("Jumper wires") == ["Jumper wires"]
    assert keyword_candidates("") == []


def test_digikey_part_number_tokens_skip_sizes_and_versions():
    from app.integrations.digikey import part_number_tokens

    assert part_number_tokens("A000005 Arduino Nano board") == ["A000005"]
    assert part_number_tokens("ESP32-DEVKITC-32E development board") == ["ESP32-DEVKITC-32E"]
    assert part_number_tokens("TCRT5000 reflective IR sensor") == ["TCRT5000"]
    for generic in (
        "PLA filament 1.75mm",
        "M3x10 socket head screws",
        "NEMA 17 stepper motor 42x40mm",
        "Capacitive Soil Moisture Sensor v1.2",
        "18650 dual battery holder",
    ):
        assert part_number_tokens(generic) == [], generic


def test_digikey_parser_prefers_exact_matches_over_keyword_ranking():
    from app.integrations.digikey import parse_digikey_product

    payload = {
        "Products": [{"ManufacturerProductNumber": "PLUG-USBC", "ProductVariations": [{"DigiKeyProductNumber": "WRONG-ND"}]}],
        "ExactMatches": [{"ManufacturerProductNumber": "A000005", "ProductVariations": [{"DigiKeyProductNumber": "1050-1001-ND"}]}],
    }
    assert parse_digikey_product(payload)["digikey_part_number"] == "1050-1001-ND"

    # Without exact matches, fall back to the top keyword result.
    payload.pop("ExactMatches")
    assert parse_digikey_product(payload)["digikey_part_number"] == "WRONG-ND"
