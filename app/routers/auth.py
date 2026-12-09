"""Authentication router — mounted at /api/auth.

Provides user registration, login, logout, and current-session inspection using
HMAC-signed HttpOnly session cookies. Never calls any LLM.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlmodel import Session, select

from app.database import get_session
from app.models.domain import User
from app.models.enums import RoleEnum
from app.models.schemas import (
    AuthLoginRequest,
    AuthProvidersResponse,
    AuthRegisterRequest,
    AuthStatusResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ResetPasswordRequest,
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
from app.services.email_service import EmailDeliveryError, EmailService
from app.services.google_oauth import GoogleOAuthConfigError, GoogleOAuthError, GoogleOAuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])

OAUTH_STATE_COOKIE = "wally_oauth_state"

_google_oauth_service = GoogleOAuthService()
_email_service = EmailService()


def get_google_oauth_service() -> GoogleOAuthService:
    return _google_oauth_service


def get_email_service() -> EmailService:
    return _email_service


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _build_app_base_url(request: Request) -> str:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    return f"{proto}://{host}"


def _is_https_request(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )


def _set_session_cookie(response: Response, request: Request, user_id: int) -> None:
    token = create_session_token(user_id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=SESSION_TTL_SECONDS,
        secure=_is_https_request(request),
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


@router.get("/providers", response_model=AuthProvidersResponse)
def get_auth_providers(
    google_svc: GoogleOAuthService = Depends(get_google_oauth_service),
) -> AuthProvidersResponse:
    """Report available OAuth sign-in providers (never exposes credentials)."""
    return AuthProvidersResponse(google_enabled=google_svc.is_configured())


@router.get("/google/login")
def google_login(
    request: Request,
    google_svc: GoogleOAuthService = Depends(get_google_oauth_service),
):
    """Redirect browser to Google OAuth 2.0 consent screen with a CSRF state cookie."""
    try:
        state = secrets.token_urlsafe(24)
        auth_url = google_svc.build_authorization_url(request, state)
    except GoogleOAuthConfigError as exc:
        return JSONResponse(
            status_code=503,
            content={
                "error": "GOOGLE_OAUTH_NOT_CONFIGURED",
                "message": str(exc),
            },
        )

    resp = RedirectResponse(url=auth_url, status_code=302)
    resp.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=600,
        secure=_is_https_request(request),
    )
    return resp


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
    google_svc: GoogleOAuthService = Depends(get_google_oauth_service),
):
    """Handle Google OAuth callback, verify CSRF state, upsert User, and set session cookie."""
    expected_state = request.cookies.get(OAUTH_STATE_COOKIE) or ""

    def _fail_redirect(reason: str) -> RedirectResponse:
        resp = RedirectResponse(url=f"/?auth_error={reason}", status_code=302)
        resp.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
        return resp

    if error:
        return _fail_redirect("google_cancelled")
    if not code or not state or not expected_state or not hmac.compare_digest(state, expected_state):
        return _fail_redirect("invalid_state")

    try:
        redirect_uri = google_svc.build_redirect_uri(request)
        info = google_svc.exchange_code_for_userinfo(code, redirect_uri)
    except GoogleOAuthError:
        return _fail_redirect("google_failed")

    user = session.exec(select(User).where(User.google_sub == info["sub"])).first()
    if user is None:
        user = session.exec(select(User).where(User.email == info["email"])).first()
        if user is not None:
            user.google_sub = info["sub"]
            if info["name"]:
                user.name = info["name"]
            session.add(user)
            session.commit()
            session.refresh(user)
        else:
            user = User(
                name=info["name"],
                email=info["email"],
                google_sub=info["sub"],
                role=RoleEnum.STUDENT,
            )
            session.add(user)
            session.commit()
            session.refresh(user)

    assert user.id is not None
    resp = RedirectResponse(url="/?signed_in=google", status_code=302)
    _set_session_cookie(resp, request, user.id)
    resp.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
    return resp


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: Session = Depends(get_session),
    email_svc: EmailService = Depends(get_email_service),
):
    """Issue a 15-minute password reset link if email delivery is configured."""
    if not email_svc.is_configured():
        return JSONResponse(
            status_code=503,
            content={
                "error": "EMAIL_NOT_CONFIGURED",
                "message": (
                    "Password reset email isn't configured on this server yet. "
                    "If your account uses Gmail or @g.hmc.edu, click 'Continue with Google' "
                    "to sign straight in without a password."
                ),
            },
        )

    normalized_email = payload.email.strip().lower()
    user = session.exec(select(User).where(User.email == normalized_email)).first()
    if user is not None:
        raw_token = secrets.token_urlsafe(32)
        user.reset_token_hash = _hash_reset_token(raw_token)
        user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        session.add(user)
        session.commit()

        reset_url = f"{_build_app_base_url(request)}/?reset_token={raw_token}"
        try:
            email_svc.send_password_reset_email(user.email, reset_url)
        except EmailDeliveryError as exc:
            return JSONResponse(
                status_code=502,
                content={
                    "error": "EMAIL_DELIVERY_FAILED",
                    "message": str(exc),
                },
            )

    return ForgotPasswordResponse(
        status="sent",
        message="If an account exists for that email, a password reset link has been sent (valid for 15 minutes).",
    )


@router.post("/reset-password", response_model=UserRead)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> UserRead:
    """Validate a one-time reset token, update password_hash, and sign the user in."""
    token_hash = _hash_reset_token(payload.token.strip())
    user = session.exec(
        select(User).where(User.reset_token_hash == token_hash)
    ).first()

    now = datetime.now(timezone.utc)
    expires = user.reset_token_expires_at if user is not None else None
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)

    if user is None or expires is None or expires < now:
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has expired. Please request a new one.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.reset_token_hash = None
    user.reset_token_expires_at = None
    session.add(user)
    session.commit()
    session.refresh(user)

    assert user.id is not None
    _set_session_cookie(response, request, user.id)
    return UserRead.model_validate(user)
