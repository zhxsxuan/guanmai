"""SKU cache model for local storage of Guanmai product catalog."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.order_task import Base


class SKUCache(Base):
    """Cached SKU from Guanmai system.

    Per-merchant table — each merchant has its own set of SKUs.
    """

    __tablename__ = "sku_cache"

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
        comment="所属商户 ID (为空=旧数据/全局)",
    )
    gm_sku_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="观麦 SKU ID",
    )
    gm_customer_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="",
        server_default=text("''"),
        index=True,
        comment="所属客户 ID (sid), 空字符串=全局",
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
    # ── 观麦 API 完整字段 ──────────────────────────────────────────────
    spu_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="SPU ID",
    )
    category_1: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="一级分类 ID",
    )
    category_2: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="二级分类 ID",
    )
    pinlei_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="品类 ID",
    )
    std_unit: Mapped[str | None] = mapped_column(
        String(50), nullable=True, comment="标准单位",
    )
    sale_unit: Mapped[str | None] = mapped_column(
        String(50), nullable=True, comment="销售单位",
    )
    sale_ratio: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="销售比例（销售单位/标准单位）",
    )
    sale_price: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="销售单价",
    )
    std_sale_price: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="标准销售单价",
    )
    salemenu_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="报价单 ID",
    )
    spec_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="规格 ID",
    )
    state: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="观麦状态 (1=启用)",
    )
    weighing: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="是否称重 (1=是)",
    )
    is_price_timing: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="是否时价 (0=否 1=是)",
    )
    sale_num_least: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="最低起订量",
    )
    origin_place: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="产地",
    )
    image_url: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="商品图片 URL",
    )
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="商品备注",
    )
    # ── 系统字段 ─────────────────────────────────────────────────────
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
        Index("uq_sku_cache_sku_customer_merchant", "gm_sku_id", "gm_customer_id", "merchant_id", unique=True),
    )
