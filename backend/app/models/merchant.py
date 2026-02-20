"""Merchant, User, and GroupBinding ORM models for multi-tenant auth."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.order_task import Base


# ── Enums ─────────────────────────────────────────────────────────────

class UserRole(str, enum.Enum):
    """User role within a merchant."""

    ADMIN = "admin"
    OPERATOR = "operator"


# ── Merchant ──────────────────────────────────────────────────────────

class Merchant(Base):
    """Merchant (商户): a company using the platform."""

    __tablename__ = "merchants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="商户名称",
    )
    gm_station_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="观麦站点 ID",
    )
    gm_api_token: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="观麦 API Token",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    )

    # Relationships
    users: Mapped[list["User"]] = relationship(back_populates="merchant")
    group_bindings: Mapped[list["GroupBinding"]] = relationship(back_populates="merchant")


# ── User ──────────────────────────────────────────────────────────────

class User(Base):
    """User (操作员): a person who logs in to review orders."""

    __tablename__ = "users"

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
    username: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, comment="登录用户名",
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="bcrypt 密码哈希",
    )
    display_name: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="显示名称",
    )
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False),
        nullable=False,
        default=UserRole.OPERATOR,
        server_default=text("'operator'"),
        comment="角色: admin / operator",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    )

    # Relationships
    merchant: Mapped["Merchant"] = relationship(back_populates="users")

    __table_args__ = (
        Index("idx_users_merchant", "merchant_id"),
    )


# ── GroupBinding ──────────────────────────────────────────────────────

class GroupBinding(Base):
    """GroupBinding (微信群绑定): maps a WeChat group to a merchant + customer."""

    __tablename__ = "group_bindings"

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
    wx_group_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="微信群 ID",
    )
    wx_group_name: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", server_default=text("''"),
        comment="微信群名称",
    )
    gm_customer_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="观麦客户 ID (sid)",
    )
    gm_customer_name: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="客户名称",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    )

    # Relationships
    merchant: Mapped["Merchant"] = relationship(back_populates="group_bindings")

    __table_args__ = (
        Index("idx_group_bindings_merchant", "merchant_id"),
        Index("idx_group_bindings_wx_group", "wx_group_id", unique=True),
    )
