"""Merchant, User, and GroupBinding ORM models for multi-tenant auth."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.order_task import Base


class UserRole(str, enum.Enum):
    """User role within a merchant."""

    ADMIN = "admin"
    OPERATOR = "operator"
    SUPER_ADMIN = "super_admin"


class Merchant(Base):
    """Merchant using the platform."""

    __tablename__ = "merchants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="商户名称")
    gm_station_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="观麦站点 ID"
    )
    gm_group_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, unique=True, comment="观麦 group_id (partner_id)，SSO 关联键"
    )
    gm_appid: Mapped[str | None] = mapped_column(
        String(200), nullable=True, comment="观麦 OpenAPI AppID"
    )
    gm_secret: Mapped[str | None] = mapped_column(
        String(200), nullable=True, comment="观麦 OpenAPI Secret"
    )
    gm_api_token: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="观麦 API Token"
    )
    yjy_access_key: Mapped[str | None] = mapped_column(
        String(200), nullable=True, comment="有机云账号 (accessKey)"
    )
    yjy_access_secret: Mapped[str | None] = mapped_column(
        String(200), nullable=True, comment="有机云密码 (accessSecret)"
    )
    yjy_robot_key: Mapped[str | None] = mapped_column(
        String(200), nullable=True, comment="有机云机器人 robotKey"
    )
    quota_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"),
        comment="AI 订单已使用条目数",
    )
    total_quota: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1000, server_default=text("1000"),
        comment="AI 订单总额度",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )

    users: Mapped[list["User"]] = relationship(back_populates="merchant")
    group_bindings: Mapped[list["GroupBinding"]] = relationship(back_populates="merchant")


class User(Base):
    """Operator/admin user."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("merchant_id", "username", name="uq_users_merchant_username"),
    )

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
        String(100), nullable=False, comment="登录用户名"
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="密码哈希"
    )
    display_name: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="显示名称"
    )
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False),
        nullable=False,
        default=UserRole.OPERATOR,
        server_default=text("'OPERATOR'"),
        comment="角色",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="users")

    __table_args__ = (Index("idx_users_merchant", "merchant_id"),)


class GroupBinding(Base):
    """Bind one WeChat group to merchant/customer scope."""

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
        String(255), nullable=False, comment="微信群 wxid (如 123@chatroom)"
    )
    wx_group_name: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", server_default=text("''"), comment="微信群名称（仅作展示）"
    )
    gm_customer_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="观麦客户 ID"
    )
    gm_customer_name: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="观麦客户名称"
    )
    salemenu_ids: Mapped[list[str] | None] = mapped_column(
        JSONB, nullable=True, comment="绑定的报价单 ID 列表"
    )
    store_mappings: Mapped[dict | None] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=True,
        comment="门店别名到观麦客户ID映射",
    )
    reviewer_user_ids: Mapped[list | None] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=True,
        comment="绑定的审核员 User ID 列表（空则所有人可见）",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()")
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="group_bindings")

    __table_args__ = (
        Index("idx_group_bindings_merchant", "merchant_id"),
        Index("uq_group_bindings_merchant_wx_group", "merchant_id", "wx_group_id", unique=True),
    )
