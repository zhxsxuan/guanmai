"""PromptTemplate ORM model for per-customer prompt customization."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.order_task import Base


class PromptType(str, enum.Enum):
    """Prompt template type."""

    PARSING = "parsing"    # For text/image order parsing (ai_service)
    AGENT = "agent"        # For chat agent (agent_service)


class PromptTemplate(Base):
    """Custom prompt template bound to a merchant or specific group."""

    __tablename__ = "prompt_templates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("merchants.id", ondelete="CASCADE"),
        nullable=False,
        comment="所属商户",
    )
    group_binding_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("group_bindings.id", ondelete="SET NULL"),
        nullable=True,
        comment="绑定的微信群（null=商户级默认）",
    )
    name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="模板名称",
    )
    prompt_type: Mapped[PromptType] = mapped_column(
        Enum(PromptType, name="prompt_type", native_enum=False),
        nullable=False,
        comment="模板类型: parsing / agent",
    )
    content: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=text("''"),
        comment="自定义追加的 Prompt 内容",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("idx_prompt_templates_merchant", "merchant_id"),
        Index("idx_prompt_templates_group", "group_binding_id"),
    )
