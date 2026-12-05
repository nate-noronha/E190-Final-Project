"""Authentication router — mounted at /api/auth.

Provides user registration, login, logout, and current-session inspection using
HMAC-signed HttpOnly session cookies. Never calls any LLM.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlmodel import Session, select

from app.database import get_session
from app.models.domain import User
from app.models.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthStatusResponse,
    UserRead,
)
from app.services.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    get_optional_current_user,
    hash_password,
    is_auth_enabled,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, request: Request, user_id: int) -> None:
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    token = create_session_token(user_id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=SESSION_TTL_SECONDS,
        secure=is_https,
    )


@router.post("/register", status_code=201, response_model=UserRead)
def register_user(
    payload: AuthRegisterRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> UserRead:
    """Create a new user account with a hashed password and establish a session cookie."""
    normalized_email = payload.email.strip().lower()
    existing = session.exec(
        select(User).where(User.email == normalized_email)
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )

    user = User(
        name=payload.name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    session.add(user)
    session.commit()
    session.refresh(user)

    assert user.id is not None
    _set_session_cookie(response, request, user.id)
    return UserRead.model_validate(user)


@router.post("/login", response_model=UserRead)
def login_user(
    payload: AuthLoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> UserRead:
    """Authenticate by email and password and set an HttpOnly session cookie."""
    normalized_email = payload.email.strip().lower()
    user = session.exec(
        select(User).where(User.email == normalized_email)
    ).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
        )

    assert user.id is not None
    _set_session_cookie(response, request, user.id)
    return UserRead.model_validate(user)


@router.post("/logout")
def logout_user(response: Response) -> dict[str, str]:
    """Clear the active session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthStatusResponse)
def get_auth_status(
    current_user: Optional[User] = Depends(get_optional_current_user),
) -> AuthStatusResponse:
    """Return the current authenticated user's profile, or authenticated=False.

    `auth_enabled` tells the frontend whether to show sign-in controls at all.
    """
    auth_enabled = is_auth_enabled()
    if current_user is None:
        return AuthStatusResponse(authenticated=False, user=None, auth_enabled=auth_enabled)
    return AuthStatusResponse(
        authenticated=True,
        user=UserRead.model_validate(current_user),
        auth_enabled=auth_enabled,
    )
