"""
Database models for conversation history and session management.
"""
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, JSON, Boolean, Index, UniqueConstraint
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class Conversation(Base):
    """Represents a conversation session between user and AI."""
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(100), nullable=False, index=True)
    user_id = Column(String(100), nullable=True, index=True)
    factory_code = Column(String(20), nullable=True, index=True)
    locale = Column(String(10), default="vi")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")
    context = relationship("SessionContext", back_populates="conversation", uselist=False, cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_session_updated", "session_id", "updated_at"),
    )


class Message(Base):
    """Individual messages within a conversation."""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(20), nullable=False)  # user, assistant, system
    content = Column(Text, nullable=False)
    
    # Query execution details (for assistant messages)
    query_type = Column(String(50), nullable=True)  # report, statistic, explain, ui
    entity = Column(String(50), nullable=True)  # production, defect, etc.
    execution_plan = Column(JSON, nullable=True)
    result_rows = Column(Integer, nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    token_count = Column(Integer, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    # Lich su chat cho FE: NGUYEN VAN phan hoi (blocks) de hien thi lai y het.
    # Truoc day cau tra loi du lieu chi luu "Retrieved N records".
    request_id = Column(String(40), nullable=True, index=True)
    response_json = Column(JSON, nullable=True)
    
    # Relationships
    conversation = relationship("Conversation", back_populates="messages")

    __table_args__ = (
        Index("idx_conversation_created", "conversation_id", "created_at"),
    )


class SessionContext(Base):
    """Persistent context for a conversation session."""
    __tablename__ = "session_contexts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, unique=True)
    
    # Factory context
    factory_code = Column(String(20), nullable=True)
    factory_codes = Column(JSON, nullable=True)  # Array of factory codes
    
    # Time context
    last_time_from = Column(String(20), nullable=True)
    last_time_to = Column(String(20), nullable=True)
    
    # Entity context
    last_entity = Column(String(50), nullable=True)
    last_metrics = Column(JSON, nullable=True)  # Array of metric IDs
    last_group_by = Column(JSON, nullable=True)  # Array of dimensions
    
    # MES-specific filters
    line_codes = Column(JSON, nullable=True)
    model_codes = Column(JSON, nullable=True)
    process_types = Column(JSON, nullable=True)

    # B65-3b (H53): nguong nguoi dung dat trong hoi thoai {chi_so: {min|max}} — chi hoi thoai nay, het khi bo
    nguong_gia_dinh = Column(JSON, nullable=True)
    
    # Metadata
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    conversation = relationship("Conversation", back_populates="context")

    __table_args__ = (
        Index("idx_context_factory", "factory_code"),
    )


class QueryCache(Base):
    """Cache for expensive query results."""
    __tablename__ = "query_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cache_key = Column(String(255), nullable=False, unique=True, index=True)
    result_data = Column(JSON, nullable=False)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    hit_count = Column(Integer, default=0)
    
    __table_args__ = (
        Index("idx_cache_expires", "expires_at"),
    )


# ---------------------------------------------------------------------------
# Do luong token & tinh phi
# ---------------------------------------------------------------------------
from sqlalchemy import Numeric, Date  # noqa: E402


class LlmUsage(Base):
    """Mot lan goi LLM (Groq hoac model local). Don vi tinh phi nho nhat."""
    __tablename__ = "llm_usage"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    # Ngay theo gio Viet Nam (UTC+7): tinh phi theo ngay phai theo gio dia phuong.
    usage_date = Column(String(10), nullable=False, index=True)
    request_id = Column(String(40), nullable=True, index=True)
    session_id = Column(String(120), nullable=True)
    user_id = Column(String(100), nullable=True, index=True)
    user_name = Column(String(200), nullable=True)
    factory_code = Column(String(40), nullable=True)
    channel = Column(String(40), nullable=True)
    purpose = Column(String(40), nullable=True)
    provider = Column(String(20), nullable=True)
    model = Column(String(80), nullable=True)
    # Dau van tay key (8 dau...4 cuoi): biet key nao ton nhat, key nao sap het han muc.
    key_ref = Column(String(24), nullable=True, index=True)
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    latency_ms = Column(Integer, default=0)
    success = Column(Boolean, default=True)
    error = Column(String(300), nullable=True)

    __table_args__ = (
        Index("idx_llm_usage_user_date", "user_id", "usage_date"),
    )


class RequestLog(Base):
    """Mot cau hoi gui toi Sun, kem tong token cua ca cau do."""
    __tablename__ = "request_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    usage_date = Column(String(10), nullable=False, index=True)
    request_id = Column(String(40), nullable=False, index=True)
    session_id = Column(String(120), nullable=True)
    user_id = Column(String(100), nullable=True, index=True)
    user_name = Column(String(200), nullable=True)
    factory_code = Column(String(40), nullable=True)
    channel = Column(String(40), nullable=True)
    question = Column(Text, nullable=True)
    answer_kind = Column(String(40), nullable=True)
    entity = Column(String(60), nullable=True)
    result_rows = Column(Integer, nullable=True)
    status_code = Column(Integer, nullable=True)
    error_code = Column(String(60), nullable=True)
    prompt_tokens = Column(Integer, default=0, nullable=False)
    completion_tokens = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    llm_calls = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)

    __table_args__ = (
        Index("idx_request_log_user_date", "user_id", "usage_date"),
    )


class ProviderPrice(Base):
    """Bang gia niem yet cua cac nha cung cap LLM — de SO SANH.

    Khac PricingPlan (gia Sun tinh cho khach): bang nay chi dung tra loi cau
    "cung luong token nay, thue ben nao re hon".
    """
    __tablename__ = "provider_price"

    id = Column(Integer, primary_key=True, autoincrement=True)
    provider = Column(String(60), nullable=False, index=True)     # groq / anthropic / openai / google
    model = Column(String(120), nullable=False)
    price_input_per_1m = Column(Numeric(18, 4), nullable=False, default=0)
    price_output_per_1m = Column(Numeric(18, 4), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="USD")
    note = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class MessageFeedback(Base):
    """Phieu up/down cua nguoi dung cho mot cau tra loi (B56a).

    Khong FK toi messages/conversations: xoa cuoc tro chuyen KHONG duoc mat phieu —
    phieu la du lieu de Sun tu ra va cai tien, giong request_log giu lai de tinh phi.
    factory_code chep tu cuoc tro chuyen luc bo phieu vi cuoc do co the bi xoa sau.
    """
    __tablename__ = "message_feedback"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_id = Column(String(40), nullable=False)
    user_id = Column(String(100), nullable=False)
    vote = Column(String(4), nullable=False)  # up / down
    ly_do = Column(Text, nullable=True)
    factory_code = Column(String(40), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        # Moi nguoi mot phieu cho mot cau tra loi; bo phieu lai = ghi de (ON CONFLICT).
        UniqueConstraint("request_id", "user_id", name="uq_message_feedback_request_user"),
        Index("idx_message_feedback_created", "created_at"),
    )


class UserProfile(Base):
    """Ho so ca nhan nguoi dung tu khai (B55a): chuyen / model / nha may mac dinh.

    Khoa = user_id do client gui (context.userId, cung luat /feedback). Khong FK: ho so khong gan voi cuoc tro
    chuyen nao. KHONG noi quyen — du lieu van lay bang mesToken cua nguoi hoi; line/model kiem theo factory_code.
    """
    __tablename__ = "user_profile"

    user_id = Column(String(100), primary_key=True)
    factory_code = Column(String(40), nullable=True)
    line_code = Column(String(40), nullable=True)
    model_code = Column(String(60), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PricingPlan(Base):
    """Don gia theo thoi gian: ap dung tu ngay effective_from cho den bang gia sau."""
    __tablename__ = "pricing_plan"

    id = Column(Integer, primary_key=True, autoincrement=True)
    effective_from = Column(String(10), nullable=False, index=True)   # YYYY-MM-DD
    # Gia cho 1 TRIEU token (cach cac nha cung cap LLM niem yet).
    price_input_per_1m = Column(Numeric(18, 4), nullable=False, default=0)
    price_output_per_1m = Column(Numeric(18, 4), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="VND")
    note = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
