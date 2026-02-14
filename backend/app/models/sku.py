"""SKU cache model for local storage of Guanmai product catalog."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.order_task import Base


class SKUCache(Base):
    """Cached SKU from Guanmai system.

    Global table (not per-merchant) since all users share the same
    Guanmai station.
    """

    __tablename__ = "sku_cache"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    gm_sku_id: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        comment="观麦 SKU ID",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="标准商品名",
    )
    aliases: Mapped[list | None] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=True,
        default=list,
        server_default=text("'[]'::jsonb"),
        comment="别名列表",
    )
    category_1: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="一级分类",
    )
    category_2: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="二级分类",
    )
    std_unit: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="标准单位",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="商品备注",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用",
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
        comment="最后同步时间",
    )

    __table_args__ = (
        Index("idx_sku_cache_name", "name"),
        Index("idx_sku_cache_active", "is_active"),
    )
