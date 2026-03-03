"""Order sync API — admin-triggered historical order sync (READ-ONLY)."""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database import get_db
from app.models.historical_order import HistoricalOrder
from app.models.merchant import Merchant, User, UserRole
from app.services.guanmai_client import get_guanmai_client_for_merchant
from app.services.order_sync_service import OrderSyncService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["历史订单"])


# ── Schemas ──────────────────────────────────────────────────────────

class SyncRequest(BaseModel):
    start_date: str | None = Field(None, description="起始日期 YYYY-MM-DD，默认1年前")
    end_date: str | None = Field(None, description="结束日期 YYYY-MM-DD，默认今天")


class SyncResult(BaseModel):
    total: int
    inserted: int
    updated: int


class HistoricalOrderItem(BaseModel):
    id: str
    gm_order_id: str
    customer_id: str | None = None
    customer_name: str | None = None
    total_price: float | None = None
    status: int | None = None
    receive_date: str | None = None
    order_created_at: str | None = None
    synced_at: str


class HistoricalOrderListResponse(BaseModel):
    items: list[HistoricalOrderItem]
    total: int
    page: int
    page_size: int


# ── Admin: trigger sync ─────────────────────────────────────────────

def _require_super_admin(user: User) -> None:
    if user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅超级管理员可执行此操作",
        )


@router.post("/admin/sync-orders/{merchant_id}", response_model=SyncResult)
async def trigger_sync(
    merchant_id: UUID,
    body: SyncRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SyncResult:
    """Trigger historical order sync for a specific merchant (READ-ONLY)."""
    _require_super_admin(current_user)

    result = await db.execute(
        select(Merchant).where(Merchant.id == merchant_id)
    )
    merchant = result.scalar_one_or_none()
    if not merchant:
        raise HTTPException(status_code=404, detail="商户不存在")

    if not merchant.gm_appid or not merchant.gm_secret:
        raise HTTPException(
            status_code=400,
            detail="该商户未配置观麦 API 凭证 (gm_appid/gm_secret)",
        )

    client = get_guanmai_client_for_merchant(merchant)
    sync_service = OrderSyncService(
        db=db,
        client=client,
        merchant_id=str(merchant.id),
    )

    start_date = body.start_date if body else None
    end_date = body.end_date if body else None

    stats = await sync_service.sync_all_orders(
        start_date=start_date,
        end_date=end_date,
    )
    return SyncResult(**stats)


# ── View synced historical orders ────────────────────────────────────

@router.get("/orders/history", response_model=HistoricalOrderListResponse)
async def list_historical_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    receive_date: str | None = None,
    customer_name: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HistoricalOrderListResponse:
    """List synced historical orders for the current merchant."""
    query = select(HistoricalOrder).where(
        HistoricalOrder.merchant_id == current_user.merchant_id
    )
    count_query = select(func.count()).select_from(HistoricalOrder).where(
        HistoricalOrder.merchant_id == current_user.merchant_id
    )

    if receive_date:
        query = query.where(HistoricalOrder.receive_date == receive_date)
        count_query = count_query.where(HistoricalOrder.receive_date == receive_date)
    if customer_name:
        query = query.where(HistoricalOrder.customer_name.ilike(f"%{customer_name}%"))
        count_query = count_query.where(HistoricalOrder.customer_name.ilike(f"%{customer_name}%"))

    total = (await db.execute(count_query)).scalar() or 0

    query = query.order_by(HistoricalOrder.order_created_at.desc().nullslast())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    orders = result.scalars().all()

    return HistoricalOrderListResponse(
        items=[
            HistoricalOrderItem(
                id=str(o.id),
                gm_order_id=o.gm_order_id,
                customer_id=o.customer_id,
                customer_name=o.customer_name,
                total_price=o.total_price,
                status=o.status,
                receive_date=o.receive_date,
                order_created_at=o.order_created_at.isoformat() if o.order_created_at else None,
                synced_at=o.synced_at.isoformat(),
            )
            for o in orders
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
