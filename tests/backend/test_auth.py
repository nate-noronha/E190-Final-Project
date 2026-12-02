"""
Backend tests for Phase 2 authentication, session cookies, and private project scoping.
"""
import os
import sqlite3

from sqlalchemy import inspect

from app.database import get_engine, init_db, reset_engine


def _register_user(client, name: str, email: str, password: str = "secret123"):
    """Register a user via POST /api/auth/register and return the response."""
    return client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": password,
            "role": "student",
        },
    )


def test_register_sets_session_cookie_and_rejects_duplicates(client):
    """Registering creates a user, sets HttpOnly cookie, hides password_hash, and rejects 409 duplicates."""
    res = _register_user(client, "Ada Lovelace", "ada@hmc.edu", "analytical99")
    assert res.status_code == 201

    payload = res.json()
    assert payload["name"] == "Ada Lovelace"
    assert payload["email"] == "ada@hmc.edu"
    assert payload["role"] == "student"
    assert "password_hash" not in payload
    assert "wally_session" in res.cookies

    set_cookie_header = res.headers.get("set-cookie", "").lower()
    assert "wally_session=" in set_cookie_header
    assert "httponly" in set_cookie_header

    dup_res = _register_user(client, "Ada Clone", "ada@hmc.edu", "different99")
    assert dup_res.status_code == 409


def test_login_logout_and_auth_me_lifecycle(client):
    """Test invalid credentials (401), logout clearing session, and valid login restoring /api/auth/me."""
    reg_res = _register_user(client, "Grace Hopper", "grace@hmc.edu", "compiler42")
    assert reg_res.status_code == 201

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["authenticated"] is True
    assert me_res.json()["user"]["email"] == "grace@hmc.edu"

    logout_res = client.post("/api/auth/logout")
    assert logout_res.status_code == 200
    assert logout_res.json() == {"status": "logged_out"}

    me_after_logout = client.get("/api/auth/me")
    assert me_after_logout.status_code == 200
    assert me_after_logout.json() == {"authenticated": False, "user": None, "auth_enabled": True}

    bad_pw_res = client.post(
        "/api/auth/login",
        json={"email": "grace@hmc.edu", "password": "wrongpassword"},
    )
    assert bad_pw_res.status_code == 401

    unknown_email_res = client.post(
        "/api/auth/login",
        json={"email": "nobody@hmc.edu", "password": "compiler42"},
    )
    assert unknown_email_res.status_code == 401

    login_res = client.post(
        "/api/auth/login",
        json={"email": "grace@hmc.edu", "password": "compiler42"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["email"] == "grace@hmc.edu"
    assert "password_hash" not in login_res.json()
    assert "wally_session" in login_res.cookies

    me_after_login = client.get("/api/auth/me")
    assert me_after_login.status_code == 200
    assert me_after_login.json()["authenticated"] is True
    assert me_after_login.json()["user"]["email"] == "grace@hmc.edu"


def test_private_project_scoping_and_cross_user_isolation(client):
    """Users only see their own projects in Sync/listing and receive 403 on other users' projects."""
    # Unauthenticated ?mine=true requires authentication
    unauth_mine = client.get("/api/projects?mine=true")
    assert unauth_mine.status_code == 401

    # Backward compatibility: unauthenticated plain GET /api/projects remains 200
    unauth_public = client.get("/api/projects")
    assert unauth_public.status_code == 200

    # Register User A and create Project A
    reg_a = _register_user(client, "Student Alpha", "alpha@hmc.edu", "alpha-pass1")
    assert reg_a.status_code == 201
    cookie_a = client.cookies.get("wally_session")
    assert cookie_a

    proj_a_res = client.post(
        "/api/projects",
        json={
            "title": "Alpha Autonomous Rover",
            "description": "Rover with lidar and custom aluminum chassis",
        },
    )
    assert proj_a_res.status_code == 201
    proj_a = proj_a_res.json()
    assert proj_a["student_id"] == reg_a.json()["id"]

    # Switch to User B and create Project B
    client.cookies.clear()
    reg_b = _register_user(client, "Student Beta", "beta@hmc.edu", "beta-pass1")
    assert reg_b.status_code == 201
    cookie_b = client.cookies.get("wally_session")
    assert cookie_b

    proj_b_res = client.post(
        "/api/projects",
        json={
            "title": "Beta CubeSat Frame",
            "description": "1U anodized aluminum satellite structure",
        },
    )
    assert proj_b_res.status_code == 201
    proj_b = proj_b_res.json()
    assert proj_b["student_id"] == reg_b.json()["id"]

    # User B sees only Project B
    b_list = client.get("/api/projects?mine=true").json()
    assert [p["id"] for p in b_list] == [proj_b["id"]]

    # Switch back to User A
    client.cookies.clear()
    client.cookies.set("wally_session", cookie_a)

    # User A sees only Project A in both ?mine=true and default /api/projects while signed in
    a_mine = client.get("/api/projects?mine=true")
    assert a_mine.status_code == 200
    assert [p["id"] for p in a_mine.json()] == [proj_a["id"]]

    a_all = client.get("/api/projects")
    assert a_all.status_code == 200
    assert [p["id"] for p in a_all.json()] == [proj_a["id"]]

    # User A can read Project A, but gets 403 on Project B read/generate-steps/chat
    assert client.get(f"/api/projects/{proj_a['id']}").status_code == 200
    assert client.get(f"/api/projects/{proj_b['id']}").status_code == 403
    assert client.post(f"/api/projects/{proj_b['id']}/generate-steps").status_code == 403
    assert (
        client.post(
            f"/api/projects/{proj_b['id']}/chat",
            json={"message": "What alloy should I machine?", "history": []},
        ).status_code
        == 403
    )


def test_init_db_idempotent_password_hash_migration(tmp_path):
    """Verify init_db() adds password_hash to an existing users table lacking it and stays idempotent."""
    db_file = tmp_path / "legacy_users.db"
    conn = sqlite3.connect(db_file)
    try:
        conn.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                email VARCHAR(255) NOT NULL UNIQUE,
                role VARCHAR(20) NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    original_db_url = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"
        reset_engine()

        init_db()
        cols_first = {col["name"] for col in inspect(get_engine()).get_columns("users")}
        assert "password_hash" in cols_first

        # Running init_db() a second time must succeed without duplicate-column errors
        init_db()
        cols_second = {col["name"] for col in inspect(get_engine()).get_columns("users")}
        assert "password_hash" in cols_second
    finally:
        reset_engine()
        if original_db_url is not None:
            os.environ["DATABASE_URL"] = original_db_url
        else:
            os.environ.pop("DATABASE_URL", None)
        reset_engine()
