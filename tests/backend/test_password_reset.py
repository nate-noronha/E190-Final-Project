"""Tests for Forgot Password / Reset Password flow & idempotent DB migration."""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import inspect, text
from sqlmodel import Session, select

from app.database import get_engine, init_db, reset_engine
from app.main import app
from app.models.domain import User
from app.routers.auth import _hash_reset_token, get_email_service
from app.services.email_service import RESEND_EMAILS_URL, EmailService


def test_forgot_password_returns_503_when_email_not_configured(client, monkeypatch):
    """Unconfigured Resend/SMTP returns honest 503 with Google Sign-In guidance."""
    for env_key in ("RESEND_API_KEY", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.delenv(env_key, raising=False)

    res = client.post("/api/auth/forgot-password", json={"email": "student@hmc.edu"})
    assert res.status_code == 503
    body = res.json()
    assert body["error"] == "EMAIL_NOT_CONFIGURED"
    assert "google" in body["message"].lower()


def test_forgot_and_reset_password_full_lifecycle_via_resend(client, session, monkeypatch):
    """Resend email sends reset link, stores only SHA-256 hash, resets password, and logs in."""
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_123")
    monkeypatch.setenv("EMAIL_FROM", "Wally <noreply@wally.test>")

    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Nathan Maker",
            "email": "nathan@hmc.edu",
            "password": "oldpassword123",
            "role": "student",
        },
    )
    assert reg.status_code == 201
    client.cookies.clear()

    sent_emails: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == RESEND_EMAILS_URL:
            sent_emails.append(json.loads(request.content.decode()))
            return httpx.Response(200, json={"id": "email_123"})
        return httpx.Response(404)

    email_svc = EmailService(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    app.dependency_overrides[get_email_service] = lambda: email_svc
    try:
        # Unknown email returns generic 200 without sending any email
        unk = client.post("/api/auth/forgot-password", json={"email": "nobody@hmc.edu"})
        assert unk.status_code == 200
        assert unk.json()["status"] == "sent"
        assert sent_emails == []

        # Registered user receives reset email; DB stores hash, NOT raw token
        req = client.post("/api/auth/forgot-password", json={"email": "nathan@hmc.edu"})
        assert req.status_code == 200
        assert len(sent_emails) == 1
        assert sent_emails[0]["to"] == ["nathan@hmc.edu"]

        text_body = sent_emails[0]["text"]
        reset_line = next(ln for ln in text_body.splitlines() if "reset_token=" in ln)
        raw_token = parse_qs(urlparse(reset_line.strip()).query)["reset_token"][0]

        with Session(get_engine()) as check_sess:
            db_user = check_sess.exec(select(User).where(User.email == "nathan@hmc.edu")).one()
            assert db_user.reset_token_hash == _hash_reset_token(raw_token)
            assert db_user.reset_token_hash != raw_token
            assert db_user.reset_token_expires_at is not None

        # Wrong token rejected with 400
        bad = client.post(
            "/api/auth/reset-password",
            json={"token": "wrong-token", "new_password": "newpassword123"},
        )
        assert bad.status_code == 400

        # Expired token rejected with 400
        with Session(get_engine()) as exp_sess:
            u_exp = exp_sess.exec(select(User).where(User.email == "nathan@hmc.edu")).one()
            u_exp.reset_token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            exp_sess.add(u_exp)
            exp_sess.commit()

        exp_res = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "newpassword123"},
        )
        assert exp_res.status_code == 400

        # Restore valid expiry and complete password reset -> sets session cookie & clears token
        with Session(get_engine()) as fix_sess:
            u_fix = fix_sess.exec(select(User).where(User.email == "nathan@hmc.edu")).one()
            u_fix.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
            fix_sess.add(u_fix)
            fix_sess.commit()

        reset_res = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "brandnewpass99"},
        )
        assert reset_res.status_code == 200
        assert reset_res.json()["email"] == "nathan@hmc.edu"
        assert "wally_session" in reset_res.cookies

        # Replay of used token must fail
        replay = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "anotherpass99"},
        )
        assert replay.status_code == 400

        # Simulate container restart & verify login works with new password only
        client.cookies.clear()
        reset_engine()
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "nathan@hmc.edu", "password": "oldpassword123"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "nathan@hmc.edu", "password": "brandnewpass99"},
            ).status_code
            == 200
        )
    finally:
        app.dependency_overrides.pop(get_email_service, None)


def test_init_db_idempotent_reset_token_columns_migration(tmp_path, monkeypatch):
    """init_db() adds reset_token_hash and reset_token_expires_at idempotently."""
    sqlite_file = tmp_path / "legacy_reset.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{sqlite_file}")
    reset_engine()
    engine = get_engine()

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), "
                "password_hash VARCHAR(255), google_sub VARCHAR(255), "
                "role VARCHAR(32), created_at DATETIME)"
            )
        )

    init_db()
    init_db()

    user_cols = {c["name"] for c in inspect(get_engine()).get_columns("users")}
    assert "reset_token_hash" in user_cols
    assert "reset_token_expires_at" in user_cols
    reset_engine()
