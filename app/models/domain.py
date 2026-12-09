from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel

from app.models.enums import (
    BOMSourceStatusEnum,
    FacilityEnum,
    ProjectStatusEnum,
    RoleEnum,
    SafetyLevelEnum,
    SubsystemEnum,
)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(unique=True, index=True, max_length=255)
    password_hash: Optional[str] = Field(default=None, max_length=255)
    google_sub: Optional[str] = Field(default=None, index=True, max_length=255)
    reset_token_hash: Optional[str] = Field(default=None, index=True, max_length=128)
    reset_token_expires_at: Optional[datetime] = Field(default=None)
    role: RoleEnum = Field(default=RoleEnum.STUDENT, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Project(SQLModel, table=True):
    __tablename__ = "projects"

    id: Optional[int] = Field(default=None, primary_key=True)
    student_id: int = Field(foreign_key="users.id", index=True)
    title: str = Field(min_length=1, max_length=200)
    description: str
    status: ProjectStatusEnum = Field(default=ProjectStatusEnum.DRAFT, index=True)
    plan_summary: Optional[str] = Field(default=None)
    discovery_notes: Optional[str] = Field(default=None)
    current_step_order: int = Field(default=1, ge=1)
    block_diagram_mermaid: Optional[str] = Field(default=None)
    external_guides_json: Optional[str] = Field(default=None)
    invite_code: Optional[str] = Field(default=None, index=True, max_length=16)
    # Future hook for classmate's CAD tool integration
    cad_reference_url: Optional[str] = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProjectStep(SQLModel, table=True):
    __tablename__ = "project_steps"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    step_order: int = Field(ge=1)
    subsystem: SubsystemEnum = Field(default=SubsystemEnum.ASSEMBLY)
    title: str = Field(min_length=1, max_length=200)
    instructions: str
    facility: Optional[FacilityEnum] = Field(default=None)
    safety_level: SafetyLevelEnum = Field(default=SafetyLevelEnum.NORMAL)
    requires_steward_signoff: bool = Field(default=False, index=True)
    safety_notes: Optional[str] = Field(default=None)
    is_completed: bool = Field(default=False)
    assigned_to_user_id: Optional[int] = Field(
        default=None, foreign_key="users.id", index=True
    )
    safety_approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    safety_approved_at: Optional[datetime] = Field(default=None)


class InventoryItem(SQLModel, table=True):
    __tablename__ = "inventory_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    sku: str = Field(unique=True, index=True, max_length=64)
    name: str = Field(index=True, max_length=200)
    category: str = Field(max_length=100)
    facility: FacilityEnum = Field(index=True)
    location: str = Field(max_length=120)
    quantity: int = Field(default=0, ge=0)
    unit: str = Field(default="pcs", max_length=32)
    updated_by: Optional[int] = Field(default=None, foreign_key="users.id")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProjectBOMItem(SQLModel, table=True):
    __tablename__ = "project_bom_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    part_name: str = Field(min_length=1, max_length=200)
    quantity_needed: int = Field(default=1, ge=1)
    source_status: BOMSourceStatusEnum = Field(
        default=BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED
    )
    inventory_item_id: Optional[int] = Field(
        default=None, foreign_key="inventory_items.id"
    )
    external_purchase_note: Optional[str] = Field(default=None)
    digikey_part_number: Optional[str] = Field(default=None, max_length=120)
    manufacturer_part_number: Optional[str] = Field(default=None, max_length=120)
    unit_price_usd: Optional[float] = Field(default=None)
    stock_available: Optional[int] = Field(default=None)
    product_url: Optional[str] = Field(default=None, max_length=500)
    datasheet_url: Optional[str] = Field(default=None, max_length=500)
    pinout_summary: Optional[str] = Field(default=None)
    # Result of the last DigiKey lookup: "found", "not_found", or None (never checked).
    digikey_status: Optional[str] = Field(default=None, max_length=20)


class ChatThread(SQLModel, table=True):
    __tablename__ = "chat_threads"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    step_id: Optional[int] = Field(default=None, foreign_key="project_steps.id", index=True)
    parent_thread_id: Optional[int] = Field(default=None, foreign_key="chat_threads.id", index=True)
    # Indexed reference to ChatMessage.id (kept without DB FK to avoid circular FK cycle with chat_messages)
    fork_from_message_id: Optional[int] = Field(default=None, index=True)
    label: str = Field(default="Main", min_length=1, max_length=120)
    subsystem_focus: Optional[SubsystemEnum] = Field(default=None, index=True)
    created_by_user_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatMessage(SQLModel, table=True):
    __tablename__ = "chat_messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    thread_id: int = Field(foreign_key="chat_threads.id", index=True)
    role: str = Field(max_length=20)
    content: str
    step_id: Optional[int] = Field(default=None, foreign_key="project_steps.id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProjectMember(SQLModel, table=True):
    __tablename__ = "project_members"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id", index=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    assigned_subsystem: Optional[SubsystemEnum] = Field(default=None, index=True)
    role: str = Field(default="member", max_length=32)
    joined_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MachineEquipment(SQLModel, table=True):
    __tablename__ = "machine_equipment"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(min_length=1, max_length=200, index=True)
    facility: FacilityEnum = Field(index=True)
    status: str = Field(default="operational", max_length=64)
    required_cert: Optional[str] = Field(default=None, max_length=200)
    description: Optional[str] = Field(default=None)
    source_url: str = Field(max_length=500)
    last_synced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
