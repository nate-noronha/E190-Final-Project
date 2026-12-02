"""
Forkable multi-path chat branches router — mounted under /api/projects/{id}/threads
and /api/threads/{id}/...

CRITICAL: Only POST /api/threads/{thread_id}/messages calls Gemini. All GET
endpoints and POST /fork perform zero LLM calls.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.database import get_session
from app.models.domain import ChatMessage, ChatThread, Project, ProjectStep, User
from app.models.schemas import (
    ChatForkRequest,
    ChatMessageRead,
    ChatThreadDetailResponse,
    ChatThreadMessageCreate,
    ChatThreadMessageResponse,
    ChatThreadRead,
)
from app.routers.projects import (
    _build_team_context,
    _compose_effective_description,
    _gemini_error_response,
    _get_authorized_project,
    get_gemini_service,
)
from app.services.auth import get_optional_current_user
from app.services.gemini import GeminiService, GeminiServiceError

router = APIRouter(tags=["chat"])


def _get_or_create_main_thread(
    project: Project,
    session: Session,
    current_user: Optional[User],
) -> ChatThread:
    """Return the root Main thread for a project, creating one if absent."""
    main_thread = session.exec(
        select(ChatThread)
        .where(
            ChatThread.project_id == project.id,
            ChatThread.parent_thread_id.is_(None),
        )
        .order_by(ChatThread.id)
    ).first()
    if main_thread is not None:
        return main_thread

    main_thread = ChatThread(
        project_id=project.id,
        label="Main",
        created_by_user_id=current_user.id if current_user is not None else project.student_id,
    )
    session.add(main_thread)
    session.commit()
    session.refresh(main_thread)
    return main_thread


def _resolve_thread_messages(
    thread: ChatThread,
    session: Session,
) -> list[ChatMessageRead]:
    """Walk parent lineage from root to leaf, returning inherited + own messages in order."""
    lineage: list[tuple[ChatThread, Optional[int]]] = []
    visited: set[int] = set()

    current: Optional[ChatThread] = thread
    cutoff_msg_id: Optional[int] = None

    while current is not None and current.id is not None and current.id not in visited:
        visited.add(current.id)
        lineage.append((current, cutoff_msg_id))
        cutoff_msg_id = current.fork_from_message_id
        if current.parent_thread_id is None:
            break
        current = session.get(ChatThread, current.parent_thread_id)

    lineage.reverse()
    resolved: list[ChatMessageRead] = []

    for anc_thread, cutoff in lineage:
        stmt = select(ChatMessage).where(ChatMessage.thread_id == anc_thread.id)
        if cutoff is not None:
            stmt = stmt.where(ChatMessage.id <= cutoff)
        stmt = stmt.order_by(ChatMessage.id)

        rows = session.exec(stmt).all()
        inherited = anc_thread.id != thread.id
        for row in rows:
            resolved.append(
                ChatMessageRead.model_validate(
                    {
                        **row.model_dump(),
                        "is_inherited": inherited,
                    }
                )
            )

    return resolved


def _serialize_thread(thread: ChatThread, session: Session) -> ChatThreadRead:
    """Build ChatThreadRead with resolved lineage message count."""
    count = len(_resolve_thread_messages(thread, session))
    return ChatThreadRead.model_validate(
        {
            **thread.model_dump(),
            "message_count": count,
        }
    )


def _get_authorized_thread(
    thread_id: int,
    session: Session,
    current_user: Optional[User],
) -> tuple[ChatThread, Project]:
    """Fetch a ChatThread or raise 404, then enforce project ownership (403)."""
    thread = session.get(ChatThread, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Chat thread not found")
    project = _get_authorized_project(thread.project_id, session, current_user)
    return thread, project


@router.get("/api/projects/{project_id}/threads", response_model=list[ChatThreadRead])
def list_project_threads(
    project_id: int,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> list[ChatThreadRead]:
    """List Main and all forked branches for a project (creates Main if needed)."""
    project = _get_authorized_project(project_id, session, current_user)
    _get_or_create_main_thread(project, session, current_user)

    threads = session.exec(
        select(ChatThread)
        .where(ChatThread.project_id == project_id)
        .order_by(ChatThread.id)
    ).all()
    return [_serialize_thread(t, session) for t in threads]


@router.get("/api/threads/{thread_id}/messages", response_model=ChatThreadDetailResponse)
def get_thread_messages(
    thread_id: int,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ChatThreadDetailResponse:
    """Return a thread's metadata plus inherited ancestor and branch-local messages."""
    thread, _ = _get_authorized_thread(thread_id, session, current_user)
    messages = _resolve_thread_messages(thread, session)
    return ChatThreadDetailResponse(
        thread=_serialize_thread(thread, session),
        messages=messages,
    )


@router.post(
    "/api/threads/{thread_id}/fork",
    status_code=201,
    response_model=ChatThreadDetailResponse,
)
def fork_thread(
    thread_id: int,
    payload: ChatForkRequest,
    session: Session = Depends(get_session),
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> ChatThreadDetailResponse:
    """Fork a new conversation branch from a message (or tip) without calling the LLM."""
    source_thread, project = _get_authorized_thread(thread_id, session, current_user)
    source_messages = _resolve_thread_messages(source_thread, session)

    if payload.fork_from_message_id is not None:
        matched = next(
            (m for m in source_messages if m.id == payload.fork_from_message_id),
            None,
        )
        if matched is None:
            raise HTTPException(
                status_code=404,
                detail="Reference message not found in this thread lineage.",
            )
        parent_id = matched.thread_id
        cutoff_msg_id: Optional[int] = matched.id
    else:
        parent_id = source_thread.id
        cutoff_msg_id = source_messages[-1].id if source_messages else None

    existing_threads = session.exec(
        select(ChatThread).where(ChatThread.project_id == project.id)
    ).all()

    if payload.label and payload.label.strip():
        label = payload.label.strip()
    elif payload.subsystem_focus is not None:
        label = f"{payload.subsystem_focus.value.capitalize()} Fork"
    else:
        label = f"Fork #{len(existing_threads)}"

    new_thread = ChatThread(
        project_id=project.id,
        step_id=payload.step_id if payload.step_id is not None else source_thread.step_id,
        parent_thread_id=parent_id,
        fork_from_message_id=cutoff_msg_id,
        label=label[:120],
        subsystem_focus=payload.subsystem_focus,
        created_by_user_id=current_user.id if current_user is not None else project.student_id,
    )
    session.add(new_thread)
    session.commit()
    session.refresh(new_thread)

    messages = _resolve_thread_messages(new_thread, session)
    return ChatThreadDetailResponse(
        thread=_serialize_thread(new_thread, session),
        messages=messages,
    )


@router.post("/api/threads/{thread_id}/messages", response_model=ChatThreadMessageResponse)
def post_thread_message(
    thread_id: int,
    payload: ChatThreadMessageCreate,
    session: Session = Depends(get_session),
    gemini: GeminiService = Depends(get_gemini_service),
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """Send a message on a thread using inherited history, optional step focus, and subsystem lens."""
    thread, project = _get_authorized_thread(thread_id, session, current_user)
    prior_messages = _resolve_thread_messages(thread, session)
    history = [{"role": m.role, "content": m.content} for m in prior_messages]

    steps = session.exec(
        select(ProjectStep)
        .where(ProjectStep.project_id == project.id)
        .order_by(ProjectStep.step_order)
    ).all()

    steps_snapshots = [ProjectStep.model_validate(s) for s in steps]

    effective_step_id = payload.step_id if payload.step_id is not None else thread.step_id
    active_step = (
        next((s for s in steps_snapshots if s.id == effective_step_id), None)
        if effective_step_id is not None
        else None
    )
    persisted_step_id = active_step.id if active_step is not None else None

    chat_kwargs = {
        "title": project.title,
        "description": _compose_effective_description(project),
        "steps": steps_snapshots,
        "history": history,
        "user_message": payload.message,
    }
    if active_step is not None:
        chat_kwargs["active_step"] = active_step
    if thread.subsystem_focus is not None:
        chat_kwargs["subsystem_focus"] = thread.subsystem_focus.value
    team_ctx = _build_team_context(project, session, current_user)
    if team_ctx:
        chat_kwargs["team_context"] = team_ctx

    try:
        reply = gemini.project_chat(**chat_kwargs)
    except GeminiServiceError as exc:
        return _gemini_error_response(exc, "thread-chat")

    user_msg = ChatMessage(
        thread_id=thread.id,
        role="user",
        content=payload.message,
        step_id=persisted_step_id,
    )
    assistant_msg = ChatMessage(
        thread_id=thread.id,
        role="model",
        content=reply,
        step_id=persisted_step_id,
    )
    session.add(user_msg)
    session.add(assistant_msg)
    session.commit()
    session.refresh(user_msg)
    session.refresh(assistant_msg)

    return ChatThreadMessageResponse(
        thread=_serialize_thread(thread, session),
        user_message=ChatMessageRead.model_validate(
            {**user_msg.model_dump(), "is_inherited": False}
        ),
        assistant_message=ChatMessageRead.model_validate(
            {**assistant_msg.model_dump(), "is_inherited": False}
        ),
        reply=reply,
    )
