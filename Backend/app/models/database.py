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
DATABASE_ENABLED = os.getenv("DATABASE_ENABLED", "true").lower() in ("true", "1", "yes")
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()
if DATABASE_ENABLED and not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is required")

# Convert postgresql:// to postgresql+asyncpg:// for async
if DATABASE_URL.startswith("postgresql://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
else:
    ASYNC_DATABASE_URL = DATABASE_URL

# SQLAlchemy parses DATABASE_URL at import time; an unencoded password
# containing '@' or ':' used to leak into a ValueError traceback, so only
# the exception type name is kept and re-raised outside the except block.
_engine_err = None
sync_engine = None
async_engine = None
if DATABASE_ENABLED:
    try:
        # Sync engine for migrations
        sync_engine = create_engine(
            DATABASE_URL.replace("+asyncpg", ""),
            pool_pre_ping=True,
            echo=False
        )
        # Async engine for application
        async_engine = create_async_engine(
            ASYNC_DATABASE_URL,
            pool_pre_ping=True,
            echo=False,
            pool_size=10,
            max_overflow=20
        )
    except Exception as _e:  # noqa: BLE001
        _engine_err = type(_e).__name__
    if _engine_err is not None:
        raise RuntimeError("DATABASE_URL khong hop le (%s)" % _engine_err)

# Session factory
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def init_db():
    """Initialize database tables."""
    if not DATABASE_ENABLED:
        logger.info("Database disabled, skipping initialization")
        return
    
    try:
        async with async_engine.begin() as conn:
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
    
    session = AsyncSessionLocal()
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
    if DATABASE_ENABLED:
        await async_engine.dispose()
