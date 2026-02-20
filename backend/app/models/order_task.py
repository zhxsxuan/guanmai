"""OrderTask ORM model."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


class TaskStatus(str, enum.Enum):
    """Order task status enum."""

    PENDING = "pending"
    REVIEWING = "reviewing"
    SUBMITTED = "submitted"   # 已推送到观麦
    DONE = "done"
    FAILED = "failed"


class OrderTask(Base):
    """Core order task table (MVP: items stored as JSONB, no separate order_items)."""

    __tablename__ = "order_tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        unique=True,
        nullable=False,
        comment="幂等控制: 来源事件ID",
    )
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("merchants.id", ondelete="CASCADE"),
        nullable=False,
        comment="所属商户",
    )
    group_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="群组ID",
    )
    user_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="用户ID",
    )
    message_type: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        comment="消息类型: text | image",
    )
    raw_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="原始文本/OCR结果",
    )
    raw_media_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="原始图片URL",
    )
    ai_result_json: Mapped[dict | None] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=True,
        comment="AI 解析结果 (ParsedItem[])",
    )
    human_result_json: Mapped[dict | None] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=True,
        comment="人工修正结果",
    )
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, name="task_status", native_enum=False),
        nullable=False,
        default=TaskStatus.PENDING,
        server_default=text("'pending'"),
        comment="任务状态",
    )
    openapi_order_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="观麦订单号",
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="错误信息",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
        onupdate=datetime.now,
    )

    __table_args__ = (
        Index("idx_tasks_status", "status"),
        Index("idx_tasks_created", "created_at"),
        Index("idx_tasks_merchant", "merchant_id"),
    )
