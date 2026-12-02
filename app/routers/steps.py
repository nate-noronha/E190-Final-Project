"""
Project step router.

Handles toggling completion status and assigning individual steps to teammates.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.database import get_session
from app.models.domain import ProjectMember, ProjectStep, User
from app.models.schemas import ProjectStepRead, StepAssignRequest, StepCompleteToggle
from app.routers.projects import _get_authorized_project
from app.services.auth import get_optional_current_user

router = APIRouter(tags=["steps"])


def _serialize_step(step: ProjectStep, session: Session) -> ProjectStepRead:
    """Serialize a ProjectStep including optional assignee name."""
    assignee_name: Optional[str] = None
    if step.assigned_to_user_id is not None:
        assignee = session.get(User, step.assigned_to_user_id)
        if assignee is not None:
            assignee_name = assignee.name
    return ProjectStepRead.model_validate(
        {
            **step.model_dump(),
            "assigned_to_name": assignee_name,
        }
    )


@router.post("/api/steps/{step_id}/toggle-complete", response_model=ProjectStepRead)
def toggle_step_complete(
    step_id: int,
    payload: StepCompleteToggle,
    session: Session = Depends(get_session),
):
    """Toggle step completion status."""
    step = session.get(ProjectStep, step_id)
    if not step:
        raise HTTPException(status_code=404, detail="Step not found")

    user = session.get(User, payload.student_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    step.is_completed = payload.is_completed
    session.add(step)
    session.commit()
    session.refresh(step)

    return _serialize_step(step, session)


@router.patch("/api/steps/{step_id}/assign", response_model=ProjectStepRead)
def assign_step_to_teammate(
    step_id: int,
    payload: StepAssignRequest,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ProjectStepRead:
    """Assign (or unassign) an individual step to a member of the project team."""
    step = session.get(ProjectStep, step_id)
    if step is None:
        raise HTTPException(status_code=404, detail="Step not found")

    project = _get_authorized_project(step.project_id, session, current_user)

    if payload.assigned_to_user_id is not None:
        target_user = session.get(User, payload.assigned_to_user_id)
        if target_user is None:
            raise HTTPException(status_code=404, detail="Target user not found")

        is_owner = project.student_id == target_user.id
        is_member = (
            session.exec(
                select(ProjectMember).where(
                    ProjectMember.project_id == project.id,
                    ProjectMember.user_id == target_user.id,
                )
            ).first()
            is not None
        )
        if not is_owner and not is_member:
            raise HTTPException(
                status_code=400,
                detail="Target user is not a member of this project.",
            )

    step.assigned_to_user_id = payload.assigned_to_user_id
    session.add(step)
    session.commit()
    session.refresh(step)
    return _serialize_step(step, session)
