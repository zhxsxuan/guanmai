"""Historical order model — stores synced orders from Guanmai."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.order_task import Base


class HistoricalOrder(Base):
    """Synced historical order from Guanmai OpenAPI."""

    __tablename__ = "historical_orders"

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
    )
    gm_order_id: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="观麦订单号"
    )
    customer_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="观麦客户 ID"
    )
    customer_name: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="客户名称"
    )
    order_data: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True, comment="订单原始数据 (完整 JSON)"
    )
    order_details: Mapped[list | None] = mapped_column(
        JSONB, nullable=True, comment="订单明细 SKU 列表 (JSON)"
    )
    total_price: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="订单总价"
    )
    status: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="观麦订单状态码"
    )
    receive_date: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="收货日期 YYYY-MM-DD"
    )
    order_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="观麦端下单时间"
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("NOW()"),
        comment="同步时间",
    )

    __table_args__ = (
        Index("ix_historical_orders_merchant_gm", "merchant_id", "gm_order_id", unique=True),
        Index("ix_historical_orders_receive_date", "merchant_id", "receive_date"),
    )
