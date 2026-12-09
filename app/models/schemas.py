from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator

from app.models.enums import (
    BOMSourceStatusEnum,
    FacilityEnum,
    ProjectStatusEnum,
    RoleEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)


class UserCreate(BaseModel):
    name: str
    email: str
    role: RoleEnum = RoleEnum.STUDENT


class UserRead(BaseModel):
    id: int
    name: str
    email: str
    role: RoleEnum
    created_at: datetime

    model_config = {"from_attributes": True}


class RoleUpdate(BaseModel):
    role: RoleEnum


class AuthRegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    role: RoleEnum = RoleEnum.STUDENT

    @field_validator("name", "email")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank")
        return stripped

    @field_validator("password")
    @classmethod
    def _min_password_length(cls, value: str) -> str:
        if len(value) < 6:
            raise ValueError("Password must be at least 6 characters")
        return value


class AuthLoginRequest(BaseModel):
    email: str
    password: str


class AuthStatusResponse(BaseModel):
    authenticated: bool
    user: Optional[UserRead] = None
    auth_enabled: bool = True


class AuthProvidersResponse(BaseModel):
    google_enabled: bool = False


class ForgotPasswordRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _non_empty_email(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Email must not be blank")
        return stripped


class ForgotPasswordResponse(BaseModel):
    status: str
    message: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

    @field_validator("token")
    @classmethod
    def _non_empty_token(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Reset token must not be blank")
        return stripped

    @field_validator("new_password")
    @classmethod
    def _min_new_password_length(cls, value: str) -> str:
        if len(value) < 6:
            raise ValueError("Password must be at least 6 characters")
        return value


class HealthResponse(BaseModel):
    status: str
    database: str
    detail: Optional[str] = None


# ---------------------------------------------------------------------------
# Project DTOs
# ---------------------------------------------------------------------------


class ProjectCreate(BaseModel):
    title: str
    description: str
    student_id: Optional[int] = None


class ProjectStepRead(BaseModel):
    id: int
    project_id: int
    step_order: int
    subsystem: SubsystemEnum
    title: str
    instructions: str
    facility: Optional[FacilityEnum] = None
    safety_level: SafetyLevelEnum
    requires_steward_signoff: bool
    safety_notes: Optional[str] = None
    is_completed: bool
    assigned_to_user_id: Optional[int] = None
    assigned_to_name: Optional[str] = None
    safety_approved_by: Optional[int] = None
    safety_approved_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ProjectBOMItemRead(BaseModel):
    id: int
    project_id: int
    part_name: str
    quantity_needed: int
    source_status: BOMSourceStatusEnum
    inventory_item_id: Optional[int] = None
    external_purchase_note: Optional[str] = None
    digikey_part_number: Optional[str] = None
    manufacturer_part_number: Optional[str] = None
    unit_price_usd: Optional[float] = None
    stock_available: Optional[int] = None
    product_url: Optional[str] = None
    datasheet_url: Optional[str] = None
    pinout_summary: Optional[str] = None
    digikey_status: Optional[str] = None

    model_config = {"from_attributes": True}


class ProjectMemberRead(BaseModel):
    id: int
    project_id: int
    user_id: int
    name: str
    email: str
    assigned_subsystem: Optional[SubsystemEnum] = None
    role: str
    joined_at: datetime

    model_config = {"from_attributes": True}


class ExternalGuideRead(BaseModel):
    title: str
    source: str
    url: str
    why_helpful: str


class ProjectRead(BaseModel):
    id: int
    student_id: int
    title: str
    description: str
    status: ProjectStatusEnum
    plan_summary: Optional[str] = None
    discovery_notes: Optional[str] = None
    current_step_order: int = 1
    block_diagram_mermaid: Optional[str] = None
    external_guides: list[ExternalGuideRead] = []
    invite_code: Optional[str] = None
    members: list[ProjectMemberRead] = []
    created_at: datetime
    steps: list[ProjectStepRead] = []
    bom_items: list[ProjectBOMItemRead] = []

    model_config = {"from_attributes": True}


class ProjectDiscoverRequest(BaseModel):
    idea: str
    student_id: Optional[int] = None
    project_id: Optional[int] = None

    @field_validator("idea")
    @classmethod
    def _idea_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project idea must not be blank")
        return stripped


class DiscoveryQuestionRead(BaseModel):
    question: str
    category: str
    placeholder: Optional[str] = None


class ProjectDraftRead(BaseModel):
    """Unsaved project draft from discovery; saved only once a plan exists."""
    title: str
    description: str
    plan_summary: Optional[str] = None


class ProjectDiscoverResponse(BaseModel):
    # Only set when discovery re-ran on an existing saved project (project_id).
    project: Optional[ProjectRead] = None
    draft: ProjectDraftRead
    vision_summary: str
    detail_level: Optional[str] = None
    experience_level: Optional[str] = None
    questions: list[DiscoveryQuestionRead]


class GenerateStepsRequest(BaseModel):
    discovery_answers: Optional[str] = None


class ProjectPlanCreateRequest(BaseModel):
    """Create a project and its plan in one step (nothing is saved on failure)."""
    title: str
    idea: str
    vision_summary: Optional[str] = None
    discovery_answers: Optional[str] = None
    student_id: Optional[int] = None

    @field_validator("title", "idea")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class ProjectProgressUpdate(BaseModel):
    current_step_order: int

    @field_validator("current_step_order")
    @classmethod
    def _step_order_positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError("current_step_order must be >= 1")
        return value


# ---------------------------------------------------------------------------
# Chat DTOs
# ---------------------------------------------------------------------------


class ProjectChatRequest(BaseModel):
    message: str
    history: list[dict] = []
    step_id: Optional[int] = None


class ProjectChatResponse(BaseModel):
    reply: str


class ChatMessageRead(BaseModel):
    id: int
    thread_id: int
    role: str
    content: str
    step_id: Optional[int] = None
    is_inherited: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatThreadRead(BaseModel):
    id: int
    project_id: int
    step_id: Optional[int] = None
    parent_thread_id: Optional[int] = None
    fork_from_message_id: Optional[int] = None
    label: str
    subsystem_focus: Optional[SubsystemEnum] = None
    created_by_user_id: Optional[int] = None
    created_at: datetime
    message_count: int = 0

    model_config = {"from_attributes": True}


class ChatThreadDetailResponse(BaseModel):
    thread: ChatThreadRead
    messages: list[ChatMessageRead]


class ChatForkRequest(BaseModel):
    fork_from_message_id: Optional[int] = None
    label: Optional[str] = None
    subsystem_focus: Optional[SubsystemEnum] = None
    step_id: Optional[int] = None


class ChatThreadMessageCreate(BaseModel):
    message: str
    step_id: Optional[int] = None

    @field_validator("message")
    @classmethod
    def _message_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message must not be blank")
        return stripped


class ChatThreadMessageResponse(BaseModel):
    thread: ChatThreadRead
    user_message: ChatMessageRead
    assistant_message: ChatMessageRead
    reply: str


# ---------------------------------------------------------------------------
# Error envelope
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    error: str
    message: str
    retryable: bool = False


# ---------------------------------------------------------------------------
# Step DTOs
# ---------------------------------------------------------------------------


class StepCompleteToggle(BaseModel):
    student_id: int
    is_completed: bool


class StepAssignRequest(BaseModel):
    assigned_to_user_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Group Team DTOs (Phase 6)
# ---------------------------------------------------------------------------


class ProjectMemberAddRequest(BaseModel):
    email: Optional[str] = None
    invite_code: Optional[str] = None
    assigned_subsystem: Optional[SubsystemEnum] = None


class ProjectMemberUpdateRequest(BaseModel):
    assigned_subsystem: Optional[SubsystemEnum] = None
    auto_assign_steps: bool = True


class ProjectJoinByCodeRequest(BaseModel):
    invite_code: str
    assigned_subsystem: Optional[SubsystemEnum] = None

    @field_validator("invite_code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        stripped = value.strip().upper()
        if not stripped:
            raise ValueError("invite_code must not be blank")
        return stripped


# ---------------------------------------------------------------------------
# Inventory DTOs
# ---------------------------------------------------------------------------


class InventoryItemCreate(BaseModel):
    sku: str
    name: str
    category: str
    facility: FacilityEnum
    location: str
    quantity: int = 0
    unit: str = "pcs"
    updated_by: Optional[int] = None


class InventoryItemUpdate(BaseModel):
    quantity: Optional[int] = None
    location: Optional[str] = None
    name: Optional[str] = None
    category: Optional[str] = None
    facility: Optional[FacilityEnum] = None
    unit: Optional[str] = None
    updated_by: Optional[int] = None


class InventoryItemRead(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    facility: FacilityEnum
    location: str
    quantity: int
    unit: str
    updated_by: Optional[int] = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class CSVImportSummary(BaseModel):
    imported_count: int
    skipped_count: int
    errors: list[str] = []


# ---------------------------------------------------------------------------
# Classmate CAD 3D Tool Integration DTOs
# ---------------------------------------------------------------------------


class CADStatusResponse(BaseModel):
    status: str
    bridge_version: str
    webhook_url: Optional[str] = None
    supported_formats: list[str]


class CADExportStubRequest(BaseModel):
    project_id: int
    part_name: str
    format: str = "stl"
    parameters: dict = {}


class CADExportStubResponse(BaseModel):
    job_id: str
    status: str
    part_name: str
    download_stub_url: str
    note: str


# ---------------------------------------------------------------------------
# Phase 7: Live HMC Shop Scraper & DigiKey API DTOs
# ---------------------------------------------------------------------------


class MachineEquipmentRead(BaseModel):
    id: int
    name: str
    facility: FacilityEnum
    status: str
    required_cert: Optional[str] = None
    description: Optional[str] = None
    source_url: str
    last_synced_at: datetime

    model_config = {"from_attributes": True}


class HMCSourceSyncResult(BaseModel):
    source: str
    url: str
    status: str
    items_found: int = 0
    note: Optional[str] = None


class HMCSyncResponse(BaseModel):
    synced_equipment_count: int
    synced_inventory_count: int
    sources: list[HMCSourceSyncResult] = []
    warnings: list[str] = []
    equipment: list[MachineEquipmentRead] = []


class DigiKeyStatusResponse(BaseModel):
    configured: bool
    sandbox: bool


class DigiKeyEnrichRequest(BaseModel):
    bom_item_id: Optional[int] = None


class DigiKeyEnrichResponse(BaseModel):
    enriched_count: int
    warnings: list[str] = []
    bom_items: list[ProjectBOMItemRead] = []


# ---------------------------------------------------------------------------
# Guest Mode Preview & Deferred-Save DTOs
# ---------------------------------------------------------------------------


class GuestStepPayload(BaseModel):
    step_order: int
    title: str
    instructions: str
    subsystem: SubsystemEnum = SubsystemEnum.ASSEMBLY
    facility: Optional[FacilityEnum] = None
    safety_level: SafetyLevelEnum = SafetyLevelEnum.NORMAL
    requires_steward_signoff: bool = False
    safety_notes: Optional[str] = None
    is_completed: bool = False


class GuestBOMPayload(BaseModel):
    part_name: str
    quantity_needed: int = 1
    source_status: BOMSourceStatusEnum = BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED
    external_purchase_note: Optional[str] = None
    digikey_part_number: Optional[str] = None
    manufacturer_part_number: Optional[str] = None
    unit_price_usd: Optional[float] = None
    stock_available: Optional[int] = None
    product_url: Optional[str] = None
    datasheet_url: Optional[str] = None
    pinout_summary: Optional[str] = None
    digikey_status: Optional[str] = None


class GuestPreviewPlanResponse(BaseModel):
    id: Optional[int] = None
    student_id: Optional[int] = None
    saved: bool = False
    title: str
    description: str
    status: ProjectStatusEnum = ProjectStatusEnum.IN_PROGRESS
    plan_summary: Optional[str] = None
    discovery_notes: Optional[str] = None
    current_step_order: int = 1
    block_diagram_mermaid: Optional[str] = None
    external_guides: list[ExternalGuideRead] = []
    invite_code: Optional[str] = None
    steps: list[GuestStepPayload] = []
    bom_items: list[GuestBOMPayload] = []
    members: list[ProjectMemberRead] = []


class GuestChatRequest(BaseModel):
    title: str
    description: str
    steps: list[GuestStepPayload] = []
    active_step_order: Optional[int] = None
    message: str
    history: list[dict] = []


class GuestProjectSaveRequest(BaseModel):
    title: str
    description: str
    plan_summary: Optional[str] = None
    discovery_notes: Optional[str] = None
    block_diagram_mermaid: Optional[str] = None
    external_guides: list[ExternalGuideRead] = []
    current_step_order: int = 1
    steps: list[GuestStepPayload] = []
    bom_items: list[GuestBOMPayload] = []

