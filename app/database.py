import os
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine

load_dotenv()

_engine = None


def normalize_database_url(raw_url: str) -> str:
    """Normalize a database URL to use the postgresql+psycopg:// driver scheme.

    Raises ValueError if raw_url is empty or None.
    Converts:
      - postgres://...         -> postgresql+psycopg://...
      - postgresql://...       -> postgresql+psycopg://...
      - postgresql+psycopg://  -> unchanged
      - sqlite://...           -> unchanged
    """
    if not raw_url:
        raise ValueError("DATABASE_URL must not be empty")

    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://"):]

    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://"):]

    # Already has a driver (e.g. postgresql+psycopg://) or is sqlite://
    return raw_url


def get_engine():
    """Return the singleton SQLAlchemy engine, creating it if needed."""
    global _engine
    if _engine is None:
        raw_url = os.getenv("DATABASE_URL")
        if not raw_url:
            raise RuntimeError(
                "DATABASE_URL environment variable is not set. "
                "Set it before calling get_engine()."
            )
        url = normalize_database_url(raw_url)

        # pool_pre_ping keeps Postgres connections healthy after restarts.
        # SQLite does not support pool_pre_ping, so omit it for sqlite:// URLs.
        if url.startswith("sqlite"):
            _engine = create_engine(url)
        else:
            _engine = create_engine(url, pool_pre_ping=True)

    return _engine


def reset_engine():
    """Dispose and clear the singleton engine (used in tests to simulate a container restart)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None


def init_db():
    """Create all tables defined in SQLModel.metadata and apply idempotent column migrations."""
    # Import models so their table definitions are registered on SQLModel.metadata
    import app.models  # noqa: F401

    engine = get_engine()
    SQLModel.metadata.create_all(engine)

    # Idempotent migration for existing databases lacking newer columns
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    if "users" in table_names:
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        user_migrations = []
        if "password_hash" not in user_cols:
            user_migrations.append("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)")
        if "google_sub" not in user_cols:
            user_migrations.append("ALTER TABLE users ADD COLUMN google_sub VARCHAR(255)")
        if "reset_token_hash" not in user_cols:
            user_migrations.append("ALTER TABLE users ADD COLUMN reset_token_hash VARCHAR(128)")
        if "reset_token_expires_at" not in user_cols:
            user_migrations.append(
                "ALTER TABLE users ADD COLUMN reset_token_expires_at TIMESTAMP WITH TIME ZONE"
            )
        if user_migrations:
            with engine.begin() as conn:
                for ddl in user_migrations:
                    conn.execute(text(ddl))

        if "reset_token_expires_at" in user_cols and engine.dialect.name == "postgresql":
            with engine.begin() as conn:
                data_type = conn.execute(
                    text(
                        "SELECT data_type FROM information_schema.columns "
                        "WHERE table_name = 'users' AND column_name = 'reset_token_expires_at' "
                        "AND table_schema = current_schema()"
                    )
                ).scalar_one_or_none()
                if data_type == "timestamp without time zone":
                    conn.execute(
                        text(
                            "ALTER TABLE users "
                            "ALTER COLUMN reset_token_expires_at "
                            "TYPE TIMESTAMP WITH TIME ZONE "
                            "USING reset_token_expires_at AT TIME ZONE 'UTC'"
                        )
                    )

    if "projects" in table_names:
        project_cols = {col["name"] for col in inspector.get_columns("projects")}
        migrations = []
        if "plan_summary" not in project_cols:
            migrations.append("ALTER TABLE projects ADD COLUMN plan_summary TEXT")
        if "discovery_notes" not in project_cols:
            migrations.append("ALTER TABLE projects ADD COLUMN discovery_notes TEXT")
        if "current_step_order" not in project_cols:
            migrations.append(
                "ALTER TABLE projects ADD COLUMN current_step_order INTEGER NOT NULL DEFAULT 1"
            )
        if "block_diagram_mermaid" not in project_cols:
            migrations.append(
                "ALTER TABLE projects ADD COLUMN block_diagram_mermaid TEXT"
            )
        if "external_guides_json" not in project_cols:
            migrations.append(
                "ALTER TABLE projects ADD COLUMN external_guides_json TEXT"
            )
        if "invite_code" not in project_cols:
            migrations.append(
                "ALTER TABLE projects ADD COLUMN invite_code VARCHAR(16)"
            )
        if migrations:
            with engine.begin() as conn:
                for ddl in migrations:
                    conn.execute(text(ddl))

    if "project_steps" in table_names:
        step_cols = {col["name"] for col in inspector.get_columns("project_steps")}
        if "assigned_to_user_id" not in step_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE project_steps ADD COLUMN assigned_to_user_id INTEGER")
                )

    if "project_bom_items" in table_names:
        bom_cols = {col["name"] for col in inspector.get_columns("project_bom_items")}
        bom_migrations = []
        if "digikey_part_number" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN digikey_part_number VARCHAR(120)"
            )
        if "manufacturer_part_number" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN manufacturer_part_number VARCHAR(120)"
            )
        if "unit_price_usd" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN unit_price_usd DOUBLE PRECISION"
            )
        if "stock_available" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN stock_available INTEGER"
            )
        if "product_url" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN product_url VARCHAR(500)"
            )
        if "datasheet_url" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN datasheet_url VARCHAR(500)"
            )
        if "pinout_summary" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN pinout_summary TEXT"
            )
        if "digikey_status" not in bom_cols:
            bom_migrations.append(
                "ALTER TABLE project_bom_items ADD COLUMN digikey_status VARCHAR(20)"
            )
        if bom_migrations:
            with engine.begin() as conn:
                for ddl in bom_migrations:
                    conn.execute(text(ddl))


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session with automatic rollback on error."""
    session = Session(get_engine())
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
