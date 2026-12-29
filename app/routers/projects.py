"""
Projects router — mounted at /api/projects.

CRITICAL: LLM calls are NEVER made on GET endpoints or at module import time.
Only explicit POST requests to /generate-steps and /chat trigger Gemini.
"""

import json
import logging
import re
import secrets
from types import SimpleNamespace
from typing import Any, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import or_
from sqlmodel import Session, select

from app.database import get_session
from app.integrations.digikey import (
    DigiKeyConfigurationError,
    DigiKeyNetworkError,
    DigiKeyRateLimitError,
    DigiKeyService,
    DigiKeyServiceError,
)
from app.integrations.hmc_scraper import build_live_shop_context
from app.models.domain import Project, ProjectBOMItem, ProjectMember, ProjectStep, User
from app.models.enums import BOMSourceStatusEnum, ProjectStatusEnum, RoleEnum, SubsystemEnum
from app.models.schemas import (
    DigiKeyEnrichRequest,
    DigiKeyEnrichResponse,
    DiscoveryQuestionRead,
    ErrorResponse,
    GenerateStepsRequest,
    GuestBOMPayload,
    GuestChatRequest,
    GuestPreviewPlanResponse,
    GuestProjectSaveRequest,
    GuestStepPayload,
    ProjectBOMItemRead,
    ProjectChatRequest,
    ProjectChatResponse,
    ProjectCreate,
    ProjectDiscoverRequest,
    ProjectDiscoverResponse,
    ProjectDraftRead,
    ProjectJoinByCodeRequest,
    ProjectMemberAddRequest,
    ProjectMemberRead,
    ProjectMemberUpdateRequest,
    ProjectPlanCreateRequest,
    ProjectProgressUpdate,
    ProjectRead,
)
from app.routers.integrations import get_digikey_service
from app.services.auth import get_current_user, get_optional_current_user, is_auth_enabled
from app.services.gemini import (
    GeminiConfigurationError,
    GeminiNetworkError,
    GeminiService,
    GeminiServiceError,
    build_fallback_block_diagram,
    sanitize_external_guides,
    sanitize_mermaid_diagram,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/projects", tags=["projects"])

# ---------------------------------------------------------------------------
# Dependency: injectable Gemini service (override in tests via dependency_overrides)
# ---------------------------------------------------------------------------

_gemini_service = GeminiService()


def get_gemini_service() -> GeminiService:
    return _gemini_service


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_external_guides(raw_json: Optional[str]) -> list[dict]:
    """Parse stored external_guides_json safely and sanitize entries."""
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError):
        return []
    if not isinstance(parsed, list):
        return []
    return sanitize_external_guides(parsed)


def _generate_invite_code() -> str:
    """Return an 8-character unambiguous uppercase team invite code."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def _ensure_project_team_setup(project: Project, session: Session) -> None:
    """Ensure every project has an invite_code and an owner ProjectMember row."""
    changed = False
    if not project.invite_code:
        project.invite_code = _generate_invite_code()
        session.add(project)
        changed = True

    owner_member = session.exec(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == project.student_id,
        )
    ).first()
    if owner_member is None:
        owner_user = session.get(User, project.student_id)
        if owner_user is not None:
            session.add(
                ProjectMember(
                    project_id=project.id,
                    user_id=project.student_id,
                    role="owner",
                )
            )
            changed = True

    if changed:
        session.commit()
        session.refresh(project)


def _load_project_members(project_id: int, session: Session) -> list[ProjectMemberRead]:
    """Load ordered ProjectMember rows enriched with user name and email."""
    rows = session.exec(
        select(ProjectMember)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.id)
    ).all()
    if not rows:
        return []

    user_ids = [r.user_id for r in rows]
    users = session.exec(select(User).where(User.id.in_(user_ids))).all()
    user_map = {u.id: u for u in users}

    members: list[ProjectMemberRead] = []
    for r in rows:
        u = user_map.get(r.user_id)
        if u is None:
            continue
        members.append(
            ProjectMemberRead(
                id=r.id,
                project_id=r.project_id,
                user_id=r.user_id,
                name=u.name,
                email=u.email,
                assigned_subsystem=r.assigned_subsystem,
                role=r.role,
                joined_at=r.joined_at,
            )
        )
    return members


def _auto_assign_subsystem_steps(
    project_id: int,
    user_id: int,
    subsystem: SubsystemEnum,
    session: Session,
) -> None:
    """Assign unassigned steps matching a subsystem to the designated teammate."""
    steps = session.exec(
        select(ProjectStep).where(
            ProjectStep.project_id == project_id,
            ProjectStep.subsystem == subsystem,
            ProjectStep.assigned_to_user_id.is_(None),
        )
    ).all()
    for step in steps:
        step.assigned_to_user_id = user_id
        session.add(step)


def _build_team_context(
    project: Project,
    session: Session,
    current_user: Optional[User],
) -> Optional[str]:
    """Return a concise team breakdown string when teammates or section leads exist."""
    if project.id is None:
        return None
    members = _load_project_members(project.id, session)
    has_assignments = any(m.assigned_subsystem is not None for m in members)
    if len(members) <= 1 and not has_assignments:
        return None

    lines = []
    for m in members:
        sub = (
            m.assigned_subsystem.value.upper()
            if m.assigned_subsystem is not None
            else "GENERAL"
        )
        me_tag = " (CURRENT USER)" if current_user and m.user_id == current_user.id else ""
        lines.append(f"- {m.name} [{m.role}, section: {sub}]{me_tag}")
    return "Project Team Breakdown:\n" + "\n".join(lines)


def _load_project_read(project: Project, session: Session) -> ProjectRead:
    """Load related steps, BOM items, external guides, and team members into ProjectRead."""
    _ensure_project_team_setup(project, session)
    members = _load_project_members(project.id, session)

    steps = session.exec(
        select(ProjectStep)
        .where(ProjectStep.project_id == project.id)
        .order_by(ProjectStep.step_order)
    ).all()

    bom_items = session.exec(
        select(ProjectBOMItem).where(ProjectBOMItem.project_id == project.id)
    ).all()

    user_name_map = {m.user_id: m.name for m in members}
    missing_uids = {
        s.assigned_to_user_id
        for s in steps
        if s.assigned_to_user_id is not None and s.assigned_to_user_id not in user_name_map
    }
    if missing_uids:
        extra_users = session.exec(select(User).where(User.id.in_(list(missing_uids)))).all()
        for u in extra_users:
            user_name_map[u.id] = u.name

    step_dicts = []
    for s in steps:
        d = s.model_dump()
        d["assigned_to_name"] = (
            user_name_map.get(s.assigned_to_user_id)
            if s.assigned_to_user_id is not None
            else None
        )
        step_dicts.append(d)

    return ProjectRead.model_validate(
        {
            **project.model_dump(),
            "steps": step_dicts,
            "bom_items": [b.model_dump() for b in bom_items],
            "external_guides": _parse_external_guides(project.external_guides_json),
            "members": [m.model_dump() for m in members],
        }
    )


def _get_authorized_project(
    project_id: int,
    session: Session,
    current_user: Optional[User],
) -> Project:
    """Fetch a project or raise 404; allow owner or ProjectMember, else 401/403."""
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if current_user is None:
        if is_auth_enabled():
            owner = session.get(User, project.student_id)
            if owner is not None and (
                owner.password_hash is not None or owner.google_sub is not None
            ):
                raise HTTPException(
                    status_code=401,
                    detail="Sign in to access this private project.",
                )
        return project
    if project.student_id != current_user.id:
        member = session.exec(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == current_user.id,
            )
        ).first()
        if member is None:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to this project.",
            )
    return project


def _gemini_error_response(exc: GeminiServiceError, action_label: str) -> JSONResponse:
    """Map GeminiServiceError subclasses to honest structured HTTP responses."""
    if isinstance(exc, GeminiConfigurationError):
        logger.warning("Gemini not configured (%s): %s", action_label, exc)
        return JSONResponse(
            status_code=503,
            content=ErrorResponse(
                error="GEMINI_NOT_CONFIGURED",
                message="Google Gemini API key is not configured on this server.",
                retryable=False,
            ).model_dump(),
        )
    if isinstance(exc, GeminiNetworkError):
        logger.warning("Gemini network timeout (%s): %s", action_label, exc)
        return JSONResponse(
            status_code=504,
            content=ErrorResponse(
                error="GEMINI_NETWORK_TIMEOUT",
                message="Network timeout contacting Google Gemini API. Please retry.",
                retryable=True,
            ).model_dump(),
        )
    logger.error("Gemini service error (%s): %s", action_label, exc)
    return JSONResponse(
        status_code=502,
        content=ErrorResponse(
            error="GEMINI_UPSTREAM_ERROR",
            message=f"Upstream error from Google Gemini API: {exc}",
            retryable=False,
        ).model_dump(),
    )


def _compose_effective_description(project: Project) -> str:
    """Combine initial project description with clarified discovery notes if present."""
    notes = (project.discovery_notes or "").strip()
    if notes:
        return f"{project.description}\n\nClarified Requirements & Constraints:\n{notes}"
    return project.description


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("", status_code=201, response_model=ProjectRead)
def create_project(
    payload: ProjectCreate,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Create a new project record. Does NOT call the LLM."""
    owner_id = current_user.id if current_user is not None else payload.student_id
    if owner_id is None:
        raise HTTPException(
            status_code=422,
            detail="student_id is required when unauthenticated.",
        )

    project = Project(
        student_id=owner_id,
        title=payload.title,
        description=payload.description,
        invite_code=_generate_invite_code(),
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return _load_project_read(project, session)


@router.get("", response_model=List[ProjectRead])
def list_projects(
    mine: bool = False,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> List[ProjectRead]:
    """List projects owned by or shared with the signed-in user."""
    if mine and current_user is None:
        raise HTTPException(
            status_code=401,
            detail="Sign in to sync your private projects.",
        )

    if current_user is None:
        return []

    stmt = select(Project)
    member_pids = list(
        session.exec(
            select(ProjectMember.project_id).where(
                ProjectMember.user_id == current_user.id
            )
        ).all()
    )
    if member_pids:
        stmt = stmt.where(
            or_(
                Project.student_id == current_user.id,
                Project.id.in_(member_pids),
            )
        )
    else:
        stmt = stmt.where(Project.student_id == current_user.id)
    stmt = stmt.order_by(Project.created_at.desc())

    projects = session.exec(stmt).all()
    return [_load_project_read(p, session) for p in projects]


@router.post("/join", response_model=ProjectRead)
def join_project_by_code(
    payload: ProjectJoinByCodeRequest,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Join an existing group project using its 8-character invite code."""
    if current_user is None:
        raise HTTPException(status_code=401, detail="Sign in to join a team project.")

    project = session.exec(
        select(Project).where(Project.invite_code == payload.invite_code)
    ).first()
    if project is None:
        raise HTTPException(status_code=404, detail="Invalid project invite code.")

    _ensure_project_team_setup(project, session)

    existing = session.exec(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == current_user.id,
        )
    ).first()

    if existing is None:
        session.add(
            ProjectMember(
                project_id=project.id,
                user_id=current_user.id,
                assigned_subsystem=payload.assigned_subsystem,
                role="member",
            )
        )
    elif payload.assigned_subsystem is not None:
        existing.assigned_subsystem = payload.assigned_subsystem
        session.add(existing)

    if payload.assigned_subsystem is not None:
        _auto_assign_subsystem_steps(
            project.id, current_user.id, payload.assigned_subsystem, session
        )

    session.commit()
    session.refresh(project)
    return _load_project_read(project, session)


@router.post("/discover", response_model=ProjectDiscoverResponse)
def discover_project(
    payload: ProjectDiscoverRequest,
    session: Session = Depends(get_session),
    gemini: GeminiService = Depends(get_gemini_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Stage 1 explicit user-triggered endpoint: ask clarifying questions, tailored to
    the idea's detail and the user's apparent experience, before full build-plan
    generation. Works for both signed-in users and guests (nothing saved here).
    """
    existing_project: Optional[Project] = None
    if payload.project_id is not None:
        existing_project = _get_authorized_project(
            payload.project_id, session, current_user
        )

    try:
        discovery = gemini.generate_discovery_questions(payload.idea)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "discover")

    derived_title = (discovery.project_title or "").strip()[:200] or "Hardware Prototype"
    draft = ProjectDraftRead(
        title=derived_title,
        description=payload.idea,
        plan_summary=discovery.vision_summary,
    )

    # A brand-new idea is NOT saved here: abandoned discoveries would pile up
    # as empty drafts. The project is created by POST /generate-plan once a
    # plan exists. Re-running discovery on a saved project still updates it.
    project_read: Optional[ProjectRead] = None
    if existing_project is not None:
        project = existing_project
        project.title = derived_title
        project.description = payload.idea
        project.plan_summary = discovery.vision_summary
        project.current_step_order = 1
        session.add(project)
        session.commit()
        session.refresh(project)
        project_read = _load_project_read(project, session)

    return ProjectDiscoverResponse(
        project=project_read,
        draft=draft,
        vision_summary=discovery.vision_summary,
        detail_level=discovery.detail_level,
        experience_level=discovery.experience_level,
        questions=[DiscoveryQuestionRead(**q.model_dump()) for q in discovery.questions],
    )


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: int,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Return a single project with steps and BOM items, or 404/403."""
    project = _get_authorized_project(project_id, session, current_user)
    return _load_project_read(project, session)


def _persist_generated_plan(project: Project, plan: Any, session: Session) -> None:
    """Replace a project's steps/BOM/diagram/guides with a generated plan and commit."""
    # Clear any previously generated draft steps and BOM items for this project
    old_steps = session.exec(
        select(ProjectStep).where(ProjectStep.project_id == project.id)
    ).all()
    for s in old_steps:
        session.delete(s)

    old_bom = session.exec(
        select(ProjectBOMItem).where(ProjectBOMItem.project_id == project.id)
    ).all()
    for b in old_bom:
        session.delete(b)

    sub_owner_map = {
        m.assigned_subsystem: m.user_id
        for m in _load_project_members(project.id, session)
        if m.assigned_subsystem is not None
    }

    # Persist new steps (pre-assigning to teammate owning that subsystem if set)
    for step_data in plan.steps:
        step = ProjectStep(
            project_id=project.id,
            step_order=step_data.step_order,
            subsystem=step_data.subsystem,
            title=step_data.title,
            instructions=step_data.instructions,
            facility=step_data.facility,
            safety_level=step_data.safety_level,
            requires_steward_signoff=step_data.requires_steward_signoff,
            safety_notes=step_data.safety_notes,
            assigned_to_user_id=sub_owner_map.get(step_data.subsystem),
        )
        session.add(step)

    # Persist BOM items
    for bom_data in plan.bom_items:
        bom = ProjectBOMItem(
            project_id=project.id,
            part_name=bom_data.part_name,
            quantity_needed=bom_data.quantity_needed,
            source_status=bom_data.source_status,
            external_purchase_note=bom_data.external_purchase_note,
        )
        session.add(bom)

    diagram = sanitize_mermaid_diagram(getattr(plan, "block_diagram_mermaid", None))
    if diagram is None and plan.steps:
        diagram = build_fallback_block_diagram(project.title, plan.steps)
    guides = sanitize_external_guides(getattr(plan, "external_guides", None) or [])

    # Save plan summary, diagram, external guides, reset active build cursor to step 1, and commit
    project.plan_summary = plan.summary
    project.block_diagram_mermaid = diagram
    project.external_guides_json = json.dumps(guides) if guides else None
    project.current_step_order = 1
    project.status = ProjectStatusEnum.IN_PROGRESS
    session.add(project)
    session.commit()
    session.refresh(project)


@router.post("/generate-plan", status_code=201)
def create_project_with_plan(
    payload: ProjectPlanCreateRequest,
    session: Session = Depends(get_session),
    gemini: GeminiService = Depends(get_gemini_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Explicit user-triggered endpoint: generate a plan for a discovery draft and
    only then save the project. If Gemini fails, nothing is persisted.
    """
    owner_id = current_user.id if current_user is not None else payload.student_id
    if owner_id is None:
        raise HTTPException(
            status_code=422,
            detail="student_id is required when unauthenticated.",
        )

    notes = (payload.discovery_answers or "").strip() or None
    project = Project(
        student_id=owner_id,
        title=payload.title[:200],
        description=payload.idea,
        plan_summary=payload.vision_summary,
        discovery_notes=notes,
        status=ProjectStatusEnum.DRAFT,
        current_step_order=1,
        invite_code=_generate_invite_code(),
    )

    effective_description = _compose_effective_description(project)
    shop_ctx = build_live_shop_context(session)
    if shop_ctx:
        effective_description = f"{effective_description}\n\n{shop_ctx}"

    try:
        plan = gemini.generate_project_plan(project.title, effective_description)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "generate-plan")

    session.add(project)
    session.flush()  # assign project.id before steps/BOM reference it
    _ensure_project_team_setup(project, session)
    _persist_generated_plan(project, plan, session)
    session.refresh(project)
    return _load_project_read(project, session)


@router.post("/preview-plan", response_model=GuestPreviewPlanResponse)
def preview_guest_plan(
    payload: ProjectPlanCreateRequest,
    session: Session = Depends(get_session),
    gemini: GeminiService = Depends(get_gemini_service),
):
    """
    Guest-mode plan generation: runs Gemini and returns an unsaved preview plan
    (zero database writes so guests can explore before signing in).
    """
    notes = (payload.discovery_answers or "").strip()
    effective_description = (
        f"{payload.idea}\n\nClarified Requirements & Constraints:\n{notes}"
        if notes
        else payload.idea
    )
    shop_ctx = build_live_shop_context(session)
    if shop_ctx:
        effective_description = f"{effective_description}\n\n{shop_ctx}"

    try:
        plan = gemini.generate_project_plan(payload.title[:200], effective_description)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "preview-plan")

    diagram = sanitize_mermaid_diagram(getattr(plan, "block_diagram_mermaid", None))
    if diagram is None and plan.steps:
        diagram = build_fallback_block_diagram(payload.title[:200], plan.steps)
    guides = sanitize_external_guides(getattr(plan, "external_guides", None) or [])

    return GuestPreviewPlanResponse(
        id=None,
        student_id=None,
        saved=False,
        title=payload.title[:200],
        description=payload.idea,
        status=ProjectStatusEnum.IN_PROGRESS,
        plan_summary=plan.summary,
        discovery_notes=notes or None,
        current_step_order=1,
        block_diagram_mermaid=diagram,
        external_guides=guides,
        steps=[
            GuestStepPayload(
                step_order=s.step_order,
                subsystem=s.subsystem,
                title=s.title,
                instructions=s.instructions,
                facility=s.facility,
                safety_level=s.safety_level,
                requires_steward_signoff=s.requires_steward_signoff,
                safety_notes=s.safety_notes,
                is_completed=False,
            )
            for s in plan.steps
        ],
        bom_items=[
            GuestBOMPayload(
                part_name=b.part_name,
                quantity_needed=b.quantity_needed,
                source_status=b.source_status,
                external_purchase_note=b.external_purchase_note,
            )
            for b in plan.bom_items
        ],
        members=[],
    )


@router.post("/guest-chat", response_model=ProjectChatResponse)
def guest_project_chat(
    payload: GuestChatRequest,
    gemini: GeminiService = Depends(get_gemini_service),
):
    """
    Guest-mode follow-up chat: answers step-scoped questions for an unsaved plan
    with zero database writes.
    """
    sim_steps = [
        SimpleNamespace(
            step_order=s.step_order,
            subsystem=s.subsystem,
            title=s.title,
            instructions=s.instructions,
            facility=s.facility,
            safety_level=s.safety_level,
            requires_steward_signoff=s.requires_steward_signoff,
            safety_notes=s.safety_notes,
        )
        for s in payload.steps
    ]
    active_step = (
        next((s for s in sim_steps if s.step_order == payload.active_step_order), None)
        if payload.active_step_order is not None
        else None
    )

    try:
        chat_kwargs: dict[str, Any] = {
            "title": payload.title,
            "description": payload.description,
            "steps": sim_steps,
            "history": payload.history,
            "user_message": payload.message,
        }
        if active_step is not None:
            chat_kwargs["active_step"] = active_step
        reply = gemini.project_chat(**chat_kwargs)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "guest-chat")

    return ProjectChatResponse(reply=reply)


@router.post("/save-guest", status_code=201, response_model=ProjectRead)
def save_guest_project(
    payload: GuestProjectSaveRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ProjectRead:
    """
    Persist an already-generated guest build plan into the signed-in user's
    private account (zero LLM calls).
    """
    assert current_user.id is not None
    diagram = sanitize_mermaid_diagram(payload.block_diagram_mermaid)
    guides = [g.model_dump() for g in (payload.external_guides or [])]
    project = Project(
        student_id=current_user.id,
        title=payload.title[:200],
        description=payload.description,
        plan_summary=payload.plan_summary,
        discovery_notes=payload.discovery_notes,
        block_diagram_mermaid=diagram,
        external_guides_json=json.dumps(guides) if guides else None,
        current_step_order=max(1, payload.current_step_order),
        status=ProjectStatusEnum.IN_PROGRESS,
        invite_code=_generate_invite_code(),
    )
    session.add(project)
    session.flush()
    _ensure_project_team_setup(project, session)

    for s in payload.steps:
        session.add(
            ProjectStep(
                project_id=project.id,
                step_order=max(1, s.step_order),
                subsystem=s.subsystem,
                title=s.title[:200],
                instructions=s.instructions,
                facility=s.facility,
                safety_level=s.safety_level,
                requires_steward_signoff=s.requires_steward_signoff,
                safety_notes=s.safety_notes,
                is_completed=bool(s.is_completed),
                assigned_to_user_id=None,
            )
        )

    for b in payload.bom_items:
        session.add(
            ProjectBOMItem(
                project_id=project.id,
                part_name=b.part_name[:200],
                quantity_needed=max(1, b.quantity_needed),
                source_status=b.source_status,
                external_purchase_note=b.external_purchase_note,
                digikey_part_number=b.digikey_part_number,
                manufacturer_part_number=b.manufacturer_part_number,
                unit_price_usd=b.unit_price_usd,
                stock_available=b.stock_available,
                product_url=b.product_url,
                datasheet_url=b.datasheet_url,
                pinout_summary=b.pinout_summary,
                digikey_status=b.digikey_status,
            )
        )

    session.commit()
    session.refresh(project)
    return _load_project_read(project, session)


@router.post("/{project_id}/generate-steps")
def generate_steps(
    project_id: int,
    payload: Optional[GenerateStepsRequest] = Body(default=None),
    session: Session = Depends(get_session),
    gemini: GeminiService = Depends(get_gemini_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Stage 2 explicit user-triggered endpoint: calls Gemini to generate fabrication steps.

    CRITICAL: This is only reachable via an explicit POST. No GET endpoint or
    page-load path ever invokes the LLM.
    """
    project = _get_authorized_project(project_id, session, current_user)

    if payload is not None and payload.discovery_answers is not None:
        cleaned_notes = payload.discovery_answers.strip()
        if cleaned_notes:
            project.discovery_notes = cleaned_notes

    effective_description = _compose_effective_description(project)
    team_ctx = _build_team_context(project, session, current_user)
    if team_ctx:
        effective_description = f"{effective_description}\n\n{team_ctx}"
    shop_ctx = build_live_shop_context(session)
    if shop_ctx:
        effective_description = f"{effective_description}\n\n{shop_ctx}"

    # Call the LLM service (preserves 2-argument contract for mocks/spies)
    try:
        plan = gemini.generate_project_plan(project.title, effective_description)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "generate-steps")

    _persist_generated_plan(project, plan, session)
    return _load_project_read(project, session)


@router.patch("/{project_id}/progress", response_model=ProjectRead)
def update_project_progress(
    project_id: int,
    payload: ProjectProgressUpdate,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Persist the student's current active step cursor in Step-by-Step Build Mode."""
    project = _get_authorized_project(project_id, session, current_user)

    steps = session.exec(
        select(ProjectStep).where(ProjectStep.project_id == project_id)
    ).all()
    step_count = len(steps)
    if step_count > 0 and payload.current_step_order > step_count:
        raise HTTPException(
            status_code=422,
            detail=f"current_step_order must be between 1 and {step_count}",
        )

    project.current_step_order = payload.current_step_order
    session.add(project)
    session.commit()
    session.refresh(project)
    return _load_project_read(project, session)


@router.post("/{project_id}/chat")
def project_chat(
    project_id: int,
    payload: ProjectChatRequest,
    session: Session = Depends(get_session),
    gemini: GeminiService = Depends(get_gemini_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Explicit user-triggered chat endpoint. Passes project context (+ optional active step
    and team section context) and conversation history to Gemini.

    CRITICAL: Only reachable via an explicit POST from the user pressing "Send".
    """
    project = _get_authorized_project(project_id, session, current_user)

    steps = session.exec(
        select(ProjectStep)
        .where(ProjectStep.project_id == project_id)
        .order_by(ProjectStep.step_order)
    ).all()

    active_step = None
    if payload.step_id is not None:
        active_step = next((s for s in steps if s.id == payload.step_id), None)

    effective_description = _compose_effective_description(project)

    try:
        chat_kwargs = {
            "title": project.title,
            "description": effective_description,
            "steps": list(steps),
            "history": payload.history,
            "user_message": payload.message,
        }
        if active_step is not None:
            chat_kwargs["active_step"] = active_step
        team_ctx = _build_team_context(project, session, current_user)
        if team_ctx:
            chat_kwargs["team_context"] = team_ctx
        reply = gemini.project_chat(**chat_kwargs)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "chat")

    return ProjectChatResponse(reply=reply)


# ---------------------------------------------------------------------------
# Group Project Collaboration & Teammate Ownership (Phase 6)
# ---------------------------------------------------------------------------


@router.get("/{project_id}/members", response_model=list[ProjectMemberRead])
def list_project_members(
    project_id: int,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> list[ProjectMemberRead]:
    """List teammates on a project (owner + invited members). Zero LLM calls."""
    project = _get_authorized_project(project_id, session, current_user)
    _ensure_project_team_setup(project, session)
    return _load_project_members(project_id, session)


@router.post("/{project_id}/members", status_code=201, response_model=ProjectRead)
def add_project_member(
    project_id: int,
    payload: ProjectMemberAddRequest,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Invite a teammate by email or join a specific project using its invite_code."""
    if payload.invite_code and not payload.email:
        if current_user is None:
            raise HTTPException(
                status_code=401, detail="Sign in to join a team project."
            )
        project = session.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        _ensure_project_team_setup(project, session)

        cleaned_code = payload.invite_code.strip().upper()
        if not project.invite_code or project.invite_code.upper() != cleaned_code:
            raise HTTPException(status_code=403, detail="Invalid project invite code.")

        dup = session.exec(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == current_user.id,
            )
        ).first()
        if dup is not None:
            raise HTTPException(
                status_code=409,
                detail="You are already a member of this project.",
            )

        session.add(
            ProjectMember(
                project_id=project_id,
                user_id=current_user.id,
                assigned_subsystem=payload.assigned_subsystem,
                role="member",
            )
        )
        if payload.assigned_subsystem is not None:
            _auto_assign_subsystem_steps(
                project_id, current_user.id, payload.assigned_subsystem, session
            )
        session.commit()
        session.refresh(project)
        return _load_project_read(project, session)

    if payload.email and payload.email.strip():
        project = _get_authorized_project(project_id, session, current_user)
        _ensure_project_team_setup(project, session)

        target_email = payload.email.strip().lower()
        users = session.exec(select(User)).all()
        target_user = next(
            (u for u in users if u.email.strip().lower() == target_email),
            None,
        )
        if target_user is None:
            if "@" not in target_email or "." not in target_email.split("@", 1)[1]:
                raise HTTPException(
                    status_code=422,
                    detail="Please enter a valid teammate email address.",
                )
            local_part = target_email.split("@", 1)[0]
            placeholder_name = (
                re.sub(r"[._+-]+", " ", local_part).strip().title() or target_email
            )
            target_user = User(
                name=placeholder_name[:120],
                email=target_email,
                role=RoleEnum.STUDENT,
            )
            session.add(target_user)
            session.flush()

        existing = session.exec(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == target_user.id,
            )
        ).first()
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"{target_user.name} is already on this project team.",
            )

        session.add(
            ProjectMember(
                project_id=project_id,
                user_id=target_user.id,
                assigned_subsystem=payload.assigned_subsystem,
                role="member",
            )
        )
        if payload.assigned_subsystem is not None:
            _auto_assign_subsystem_steps(
                project_id, target_user.id, payload.assigned_subsystem, session
            )
        session.commit()
        session.refresh(project)
        return _load_project_read(project, session)

    raise HTTPException(
        status_code=422,
        detail="Provide either teammate email or project invite_code.",
    )


@router.patch("/{project_id}/members/{user_id}", response_model=ProjectRead)
def update_project_member(
    project_id: int,
    user_id: int,
    payload: ProjectMemberUpdateRequest,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Assign or update a teammate's subsystem section lead."""
    project = _get_authorized_project(project_id, session, current_user)
    _ensure_project_team_setup(project, session)

    member = session.exec(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    ).first()
    if member is None:
        raise HTTPException(status_code=404, detail="Team member not found")

    member.assigned_subsystem = payload.assigned_subsystem
    session.add(member)

    if payload.auto_assign_steps and payload.assigned_subsystem is not None:
        _auto_assign_subsystem_steps(
            project_id, user_id, payload.assigned_subsystem, session
        )

    session.commit()
    session.refresh(project)
    return _load_project_read(project, session)


@router.delete("/{project_id}/members/{user_id}", response_model=ProjectRead)
def remove_project_member(
    project_id: int,
    user_id: int,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectRead:
    """Remove a non-owner teammate and clear their step assignments."""
    project = _get_authorized_project(project_id, session, current_user)
    _ensure_project_team_setup(project, session)

    if project.student_id == user_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot remove the project owner.",
        )

    member = session.exec(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    ).first()
    if member is None:
        raise HTTPException(status_code=404, detail="Team member not found")

    assigned_steps = session.exec(
        select(ProjectStep).where(
            ProjectStep.project_id == project_id,
            ProjectStep.assigned_to_user_id == user_id,
        )
    ).all()
    for step in assigned_steps:
        step.assigned_to_user_id = None
        session.add(step)

    session.delete(member)
    session.commit()
    session.refresh(project)
    return _load_project_read(project, session)


@router.post("/{project_id}/bom/enrich-digikey")
def enrich_bom_with_digikey(
    project_id: int,
    payload: Optional[DigiKeyEnrichRequest] = Body(default=None),
    session: Session = Depends(get_session),
    digikey: DigiKeyService = Depends(get_digikey_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """Enrich external BOM items with live DigiKey pricing, datasheets, and pinouts."""
    project = _get_authorized_project(project_id, session, current_user)

    target_id = payload.bom_item_id if payload is not None else None
    if target_id is not None:
        items = session.exec(
            select(ProjectBOMItem).where(
                ProjectBOMItem.id == target_id,
                ProjectBOMItem.project_id == project.id,
            )
        ).all()
        if not items:
            raise HTTPException(status_code=404, detail="BOM item not found")
    else:
        items = session.exec(
            select(ProjectBOMItem).where(
                ProjectBOMItem.project_id == project.id,
                ProjectBOMItem.source_status
                == BOMSourceStatusEnum.EXTERNAL_PURCHASE_NEEDED,
            )
        ).all()

    if not items:
        all_bom = session.exec(
            select(ProjectBOMItem).where(ProjectBOMItem.project_id == project.id)
        ).all()
        return DigiKeyEnrichResponse(
            enriched_count=0,
            warnings=["No external BOM items need DigiKey lookup."],
            bom_items=[ProjectBOMItemRead.model_validate(b) for b in all_bom],
        )

    enriched_count = 0
    warnings: list[str] = []

    for item in items:
        try:
            match = digikey.search_part(item.part_name)
        except DigiKeyConfigurationError as exc:
            return JSONResponse(
                status_code=503,
                content=ErrorResponse(
                    error=exc.error_code,
                    message=str(exc),
                    detail="digikey-enrich",
                ).model_dump(),
            )
        except DigiKeyRateLimitError as exc:
            return JSONResponse(
                status_code=429,
                content=ErrorResponse(
                    error=exc.error_code,
                    message=str(exc),
                    detail="digikey-enrich",
                ).model_dump(),
            )
        except DigiKeyNetworkError as exc:
            return JSONResponse(
                status_code=504,
                content=ErrorResponse(
                    error=exc.error_code,
                    message=str(exc),
                    detail="digikey-enrich",
                ).model_dump(),
            )
        except DigiKeyServiceError as exc:
            return JSONResponse(
                status_code=502,
                content=ErrorResponse(
                    error=exc.error_code,
                    message=str(exc),
                    detail="digikey-enrich",
                ).model_dump(),
            )

        if not match:
            warnings.append(f"No DigiKey match found for '{item.part_name}'.")
            item.digikey_status = "not_found"
            session.add(item)
            continue

        item.digikey_status = "found"
        item.digikey_part_number = match.get("digikey_part_number")
        item.manufacturer_part_number = match.get("manufacturer_part_number")
        item.unit_price_usd = match.get("unit_price_usd")
        item.stock_available = match.get("stock_available")
        item.product_url = match.get("product_url")
        item.datasheet_url = match.get("datasheet_url")
        item.pinout_summary = match.get("pinout_summary")
        if item.digikey_part_number:
            price_str = (
                f" (${item.unit_price_usd:.2f} ea)"
                if item.unit_price_usd is not None
                else ""
            )
            item.external_purchase_note = (
                f"DigiKey #{item.digikey_part_number}{price_str}"
            )
        session.add(item)
        enriched_count += 1

    session.commit()
    all_bom = session.exec(
        select(ProjectBOMItem).where(ProjectBOMItem.project_id == project.id)
    ).all()
    return DigiKeyEnrichResponse(
        enriched_count=enriched_count,
        warnings=warnings,
        bom_items=[ProjectBOMItemRead.model_validate(b) for b in all_bom],
    )
