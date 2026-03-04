"""ChatMessage ORM model for storing conversation history."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.order_task import Base


class ChatMessage(Base):
    """Stores chat messages between users and the bot for context-aware parsing."""

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    merchant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="所属商户 ID（为空=旧数据）",
    )
    group_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="群组ID"
    )
    user_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="用户ID"
    )
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="角色: user / assistant"
    )
    content: Mapped[str] = mapped_column(
        Text, nullable=False, comment="消息内容"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )

    __table_args__ = (
        Index("idx_chat_merchant_group_user", "merchant_id", "group_id", "user_id"),
        Index("idx_chat_created", "created_at"),
    )
