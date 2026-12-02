"""
Projects router — mounted at /api/projects.

CRITICAL: LLM calls are NEVER made on GET endpoints or at module import time.
Only explicit POST requests to /generate-steps and /chat trigger Gemini.
"""

import json
import logging
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from app.database import get_session
from app.models.domain import Project, ProjectBOMItem, ProjectStep, User
from app.models.enums import ProjectStatusEnum
from app.models.schemas import (
    DiscoveryQuestionRead,
    ErrorResponse,
    GenerateStepsRequest,
    ProjectChatRequest,
    ProjectChatResponse,
    ProjectCreate,
    ProjectDiscoverRequest,
    ProjectDiscoverResponse,
    ProjectProgressUpdate,
    ProjectRead,
)
from app.services.auth import get_optional_current_user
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


def _load_project_read(project: Project, session: Session) -> ProjectRead:
    """Load related steps, BOM items, and external guides into ProjectRead DTO."""
    steps = session.exec(
        select(ProjectStep)
        .where(ProjectStep.project_id == project.id)
        .order_by(ProjectStep.step_order)
    ).all()

    bom_items = session.exec(
        select(ProjectBOMItem).where(ProjectBOMItem.project_id == project.id)
    ).all()

    return ProjectRead.model_validate(
        {
            **project.model_dump(),
            "steps": [s.model_dump() for s in steps],
            "bom_items": [b.model_dump() for b in bom_items],
            "external_guides": _parse_external_guides(project.external_guides_json),
        }
    )


def _get_authorized_project(
    project_id: int,
    session: Session,
    current_user: Optional[User],
) -> Project:
    """Fetch a project or raise 404; enforce ownership (403) when authenticated."""
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if current_user is not None and project.student_id != current_user.id:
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
    """List projects scoped to the signed-in user (or all when unauthenticated and mine=False)."""
    if mine and current_user is None:
        raise HTTPException(
            status_code=401,
            detail="Sign in to sync your private projects.",
        )

    stmt = select(Project)
    if current_user is not None:
        stmt = stmt.where(Project.student_id == current_user.id).order_by(
            Project.created_at.desc()
        )

    projects = session.exec(stmt).all()
    return [_load_project_read(p, session) for p in projects]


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
    generation.
    """
    owner_id = current_user.id if current_user is not None else payload.student_id
    if owner_id is None:
        raise HTTPException(
            status_code=422,
            detail="student_id is required when unauthenticated.",
        )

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
    if existing_project is not None:
        project = existing_project
        project.title = derived_title
        project.description = payload.idea
        project.plan_summary = discovery.vision_summary
        project.current_step_order = 1
    else:
        project = Project(
            student_id=owner_id,
            title=derived_title,
            description=payload.idea,
            plan_summary=discovery.vision_summary,
            status=ProjectStatusEnum.DRAFT,
            current_step_order=1,
        )

    session.add(project)
    session.commit()
    session.refresh(project)

    return ProjectDiscoverResponse(
        project=_load_project_read(project, session),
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

    # Call the LLM service (preserves 2-argument contract for mocks/spies)
    try:
        plan = gemini.generate_project_plan(project.title, effective_description)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "generate-steps")

    # Clear any previously generated draft steps and BOM items for this project
    old_steps = session.exec(
        select(ProjectStep).where(ProjectStep.project_id == project_id)
    ).all()
    for s in old_steps:
        session.delete(s)

    old_bom = session.exec(
        select(ProjectBOMItem).where(ProjectBOMItem.project_id == project_id)
    ).all()
    for b in old_bom:
        session.delete(b)

    # Persist new steps
    for step_data in plan.steps:
        step = ProjectStep(
            project_id=project_id,
            step_order=step_data.step_order,
            subsystem=step_data.subsystem,
            title=step_data.title,
            instructions=step_data.instructions,
            facility=step_data.facility,
            safety_level=step_data.safety_level,
            requires_steward_signoff=step_data.requires_steward_signoff,
            safety_notes=step_data.safety_notes,
        )
        session.add(step)

    # Persist BOM items
    for bom_data in plan.bom_items:
        bom = ProjectBOMItem(
            project_id=project_id,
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
    Explicit user-triggered chat endpoint. Passes project context (+ optional active step)
    and conversation history to Gemini.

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
        reply = gemini.project_chat(**chat_kwargs)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "chat")

    return ProjectChatResponse(reply=reply)
