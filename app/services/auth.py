"""Password hashing and HMAC-signed cookie session helpers (Python stdlib only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.database import get_session
from app.models.domain import User
from app.models.enums import RoleEnum

SESSION_COOKIE_NAME = "wally_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
_PBKDF2_ITERATIONS = 200_000


def _get_signing_secret() -> bytes:
    secret = os.getenv("SECRET_KEY") or "dev-fallback-session-key"
    return secret.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-SHA256 with a random 16-byte hex salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 hash."""
    if not stored_hash or not password:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4:
        return False
    algo, iter_raw, salt, expected_hex = parts
    if algo != "pbkdf2_sha256":
        return False
    try:
        iterations = int(iter_raw)
    except ValueError:
        return False

    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    return hmac.compare_digest(dk.hex(), expected_hex)


def create_session_token(user_id: int) -> str:
    """Create a signed, expiring session token embedding user_id."""
    exp_ts = int(time.time()) + SESSION_TTL_SECONDS
    payload_str = f"{user_id}:{exp_ts}"
    payload_b64 = base64.urlsafe_b64encode(payload_str.encode("utf-8")).decode("ascii")
    sig = hmac.new(
        _get_signing_secret(),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload_b64}.{sig}"


def verify_session_token(token: Optional[str]) -> Optional[int]:
    """Validate an HMAC session token and return user_id if valid and unexpired."""
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig_hex = token.split(".", 1)
        expected_sig = hmac.new(
            _get_signing_secret(),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig_hex, expected_sig):
            return None

        payload_bytes = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        payload_str = payload_bytes.decode("utf-8")
        user_id_raw, exp_raw = payload_str.split(":", 1)
        user_id = int(user_id_raw)
        exp_ts = int(exp_raw)
        if exp_ts < int(time.time()):
            return None
        return user_id
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Auth toggle
# ---------------------------------------------------------------------------
# Sign-in is temporarily OFF by default (class demo). While off, every request
# acts as one shared demo Student account, so projects/chat work with no login.
# Set AUTH_ENABLED=true to restore private accounts; no other change is needed.

DEMO_USER_EMAIL = "demo-student@wally.local"
DEMO_USER_NAME = "Demo Student"


def is_auth_enabled() -> bool:
    return os.getenv("AUTH_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def get_or_create_demo_user(session: Session) -> User:
    """Return the shared demo Student, creating (and committing) it on first use."""
    user = session.exec(select(User).where(User.email == DEMO_USER_EMAIL)).first()
    if user is not None:
        return user
    user = User(name=DEMO_USER_NAME, email=DEMO_USER_EMAIL, role=RoleEnum.STUDENT)
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        # Another request created it concurrently; use that row.
        session.rollback()
        return session.exec(select(User).where(User.email == DEMO_USER_EMAIL)).one()
    session.refresh(user)
    return user


def get_optional_current_user(
    request: Request,
    session: Session = Depends(get_session),
) -> Optional[User]:
    """Resolve the signed-in User from the session cookie, or None if unauthenticated.

    When auth is disabled, always returns the shared demo Student.
    """
    if not is_auth_enabled():
        return get_or_create_demo_user(session)

    token = request.cookies.get(SESSION_COOKIE_NAME)
    user_id = verify_session_token(token)
    if user_id is None:
        return None
    return session.get(User, user_id)


def get_current_user(
    user: Optional[User] = Depends(get_optional_current_user),
) -> User:
    """Require an authenticated session User, raising 401 otherwise."""
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user
