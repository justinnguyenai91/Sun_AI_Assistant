"""
Database connection and session management.
"""
import os
import logging
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session
from sqlalchemy import create_engine
from .conversation import Base
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

# Database configuration
# DATABASE_URL comes only from the environment: there is no default DSN.
# Importing this module never raises for a missing DATABASE_URL. The
# mandatory check runs only on first real database use (init_db() and
# the lazy engine getters below), so importing app modules is safe
# with no database configured.
DATABASE_ENABLED = os.getenv("DATABASE_ENABLED", "true").lower() in ("true", "1", "yes")
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()

# Convert postgresql:// to postgresql+asyncpg:// for async
if DATABASE_URL.startswith("postgresql://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
else:
    ASYNC_DATABASE_URL = DATABASE_URL

# Engines are created lazily on first real use, never at import time.
# The globals stay settable so tests can substitute a fake engine.
sync_engine = None
async_engine = None


def _require_database_url():
    """Raise a clear error naming only the variable when it is missing."""
    if DATABASE_ENABLED and not DATABASE_URL:
        raise RuntimeError("DATABASE_URL environment variable is required")


def _create_sync_engine():
    # SQLAlchemy parses DATABASE_URL here; an unencoded password
    # containing '@' or ':' used to leak into a ValueError traceback, so
    # only the exception type name is kept and the error is raised
    # outside the except block.
    err_type = None
    try:
        return create_engine(
            DATABASE_URL.replace("+asyncpg", ""),
            pool_pre_ping=True,
            echo=False
        )
    except Exception as e:  # noqa: BLE001
        err_type = type(e).__name__
    raise RuntimeError("DATABASE_URL is invalid (%s)" % err_type)


def _create_async_engine():
    # Same no-leak rule as _create_sync_engine: keep only the type name.
    err_type = None
    try:
        return create_async_engine(
            ASYNC_DATABASE_URL,
            pool_pre_ping=True,
            echo=False,
            pool_size=10,
            max_overflow=20
        )
    except Exception as e:  # noqa: BLE001
        err_type = type(e).__name__
    raise RuntimeError("DATABASE_URL is invalid (%s)" % err_type)


def _get_sync_engine():
    """Return the sync engine, creating it on first use."""
    global sync_engine
    if sync_engine is None:
        _require_database_url()
        sync_engine = _create_sync_engine()
    return sync_engine


def _get_async_engine():
    """Return the async engine, creating it on first use."""
    global async_engine
    if async_engine is None:
        _require_database_url()
        async_engine = _create_async_engine()
    return async_engine


def _get_engine():
    """Return the async engine, creating it on first use."""
    return _get_async_engine()


# Session factory (unbound until first use; get_db_session binds it).
AsyncSessionLocal = async_sessionmaker(
    class_=AsyncSession,
    expire_on_commit=False
)


async def init_db():
    """Initialize database tables."""
    if not DATABASE_ENABLED:
        logger.info("Database disabled, skipping initialization")
        return
    # Mandatory check at startup / first real use, never at import time.
    # A substituted engine (e.g. a test fake) counts as configured.
    if async_engine is None:
        _require_database_url()
    try:
        engine = _get_async_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # create_all KHONG them cot moi vao bang da ton tai -> bo sung tay.
            from sqlalchemy import text as _text
            for stmt in (
                "ALTER TABLE messages ADD COLUMN IF NOT EXISTS request_id VARCHAR(40)",
                "ALTER TABLE messages ADD COLUMN IF NOT EXISTS response_json JSON",
                "ALTER TABLE llm_usage ADD COLUMN IF NOT EXISTS key_ref VARCHAR(24)",
                "ALTER TABLE session_contexts ADD COLUMN IF NOT EXISTS nguong_gia_dinh JSON",
                "CREATE INDEX IF NOT EXISTS ix_messages_request_id ON messages (request_id)",
                "CREATE INDEX IF NOT EXISTS idx_conversations_user_updated ON conversations (user_id, updated_at)",
            ):
                await conn.execute(_text(stmt))
        logger.info("Database initialized successfully")
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:
        logger.warning("Database initialization failed: %s", type(e).__name__)


@asynccontextmanager
async def get_db_session():
    """Get async database session."""
    if not DATABASE_ENABLED:
        yield None
        return
    
    session = AsyncSessionLocal(bind=_get_async_engine())
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def cleanup_db():
    """Cleanup database connections."""
    if DATABASE_ENABLED and async_engine is not None:
        await async_engine.dispose()
