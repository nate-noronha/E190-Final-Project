"""
Integrations router — CAD tool bridge and external fabrication endpoints.

Mounted at /api/integrations.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from app.database import get_session
from app.integrations.cad_tool import CADToolService
from app.integrations.digikey import DigiKeyService
from app.integrations.hmc_scraper import HMCScraperService
from app.models.domain import MachineEquipment
from app.models.enums import FacilityEnum
from app.models.schemas import (
    CADExportStubRequest,
    CADExportStubResponse,
    CADStatusResponse,
    DigiKeyStatusResponse,
    HMCSyncResponse,
    MachineEquipmentRead,
)

router = APIRouter(prefix="/api/integrations", tags=["integrations"])

_cad_service = CADToolService()
_hmc_scraper = HMCScraperService()
_digikey_service = DigiKeyService()


def get_cad_service() -> CADToolService:
    return _cad_service


def get_hmc_scraper() -> HMCScraperService:
    return _hmc_scraper


def get_digikey_service() -> DigiKeyService:
    return _digikey_service


@router.get("/cad/status", response_model=CADStatusResponse)
def get_cad_bridge_status(
    service: CADToolService = Depends(get_cad_service),
):
    """Check connectivity and readiness of the classmate CAD 3D software bridge."""
    return service.get_status()


@router.post("/cad/export-stl-stub", response_model=CADExportStubResponse)
def export_stl_stub(
    payload: CADExportStubRequest,
    service: CADToolService = Depends(get_cad_service),
):
    """Trigger a mock STL/STEP export job for classmate's CAD software."""
    result = service.generate_export_stub(
        project_id=payload.project_id,
        part_name=payload.part_name,
        export_format=payload.format,
        parameters=payload.parameters,
    )
    return CADExportStubResponse.model_validate(result)


@router.get("/hmc/equipment", response_model=list[MachineEquipmentRead])
def list_hmc_equipment(
    facility: Optional[FacilityEnum] = Query(default=None),
    session: Session = Depends(get_session),
):
    """Read synced HMC Makerspace & Machine Shop equipment from PostgreSQL (zero external calls)."""
    stmt = select(MachineEquipment)
    if facility is not None:
        stmt = stmt.where(MachineEquipment.facility == facility)
    stmt = stmt.order_by(MachineEquipment.facility, MachineEquipment.name)
    return session.exec(stmt).all()


@router.post("/hmc/sync", response_model=HMCSyncResponse)
def sync_hmc_shops(
    session: Session = Depends(get_session),
    scraper: HMCScraperService = Depends(get_hmc_scraper),
):
    """Explicitly scrape live HMC Makerspace & Machine Shop sites into PostgreSQL."""
    result = scraper.sync_all(session)
    return HMCSyncResponse.model_validate(result)


@router.get("/digikey/status", response_model=DigiKeyStatusResponse)
def get_digikey_status(
    digikey: DigiKeyService = Depends(get_digikey_service),
):
    """Report whether DigiKey API credentials are configured (never exposes secret values)."""
    return DigiKeyStatusResponse(
        configured=digikey.is_configured(),
        sandbox=digikey.is_sandbox(),
    )

