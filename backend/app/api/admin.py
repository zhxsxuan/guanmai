"""Super Admin API: manage all merchants and global settings."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_super_admin
from app.database import get_db
from app.models.merchant import Merchant, User
from app.schemas.auth import (
    AdminMerchantCreate,
    AdminMerchantRead,
    AdminMerchantUpdate,
)
from app.services.auth_service import AuthService
from app.services.guanmai_client import get_guanmai_client_for_merchant
import asyncio

router = APIRouter(prefix="/admin", tags=["Super Admin"])


@router.get("/merchants", response_model=list[AdminMerchantRead])
async def list_merchants(
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_super_admin),
) -> list[AdminMerchantRead]:
    """List all merchants in the system."""
    result = await db.execute(select(Merchant).order_by(Merchant.created_at.desc()))
    return result.scalars().all()


@router.get("/merchants/{merchant_id}/quota")
async def get_merchant_quota(
    merchant_id: UUID,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_super_admin),
):
    """Fetch real upstream quota for a specific merchant."""
    merchant = await db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=404, detail="Merchant not found")

    response = {"upstream_quota": None, "upstream_quota_error": None}
    try:
        client = get_guanmai_client_for_merchant(merchant)
        if client.is_configured:
            data = await client.get_subscription_quota()
            response["upstream_quota"] = data.get("available_quota", 0)
        else:
            response["upstream_quota_error"] = "未配置观麦 API 凭证"
    except Exception as e:
        response["upstream_quota_error"] = str(e)

    return response


@router.post("/merchants", response_model=AdminMerchantRead, status_code=status.HTTP_201_CREATED)
async def create_merchant(
    data: AdminMerchantCreate,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_super_admin),
) -> AdminMerchantRead:
    """Create a new merchant entry."""
    # Check if gm_group_id is already taken if provided
    if data.gm_group_id:
        existing = await db.execute(
            select(Merchant).where(Merchant.gm_group_id == data.gm_group_id)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"观麦 Group ID {data.gm_group_id} 已存在",
            )

    service = AuthService(db)
    try:
        merchant, _admin_user = await service.register_merchant(
            merchant_name=data.name,
            username=data.admin_username,
            password=data.admin_password,
            display_name=data.admin_display_name,
            gm_station_id=data.gm_station_id,
            gm_group_id=data.gm_group_id,
            gm_appid=data.gm_appid,
            gm_secret=data.gm_secret,
            total_quota=data.total_quota,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    
    return merchant


@router.patch("/merchants/{merchant_id}", response_model=AdminMerchantRead)
async def update_merchant(
    merchant_id: UUID,
    data: AdminMerchantUpdate,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_super_admin),
) -> AdminMerchantRead:
    """Update merchant details (quota, status, etc.)."""
    merchant = await db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="商户不存在")

    if data.name is not None:
        merchant.name = data.name
    if data.gm_station_id is not None:
        merchant.gm_station_id = data.gm_station_id
    if data.gm_appid is not None:
        merchant.gm_appid = data.gm_appid
    if data.gm_secret is not None:
        merchant.gm_secret = data.gm_secret
    if data.total_quota is not None:
        merchant.total_quota = data.total_quota
    if data.is_active is not None:
        merchant.is_active = data.is_active

    await db.commit()
    await db.refresh(merchant)
    return merchant


@router.delete("/merchants/{merchant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_merchant(
    merchant_id: UUID,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_super_admin),
) -> None:
    """Delete a merchant. Note: cascading delete for users/bindings is handled by DB."""
    merchant = await db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="商户不存在")

    await db.delete(merchant)
    await db.commit()
