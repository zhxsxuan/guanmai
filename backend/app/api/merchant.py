"""Merchant management API: operator CRUD and group binding management."""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database import get_db
from app.models.merchant import GroupBinding, Merchant, User, UserRole
from app.schemas.auth import (
    GroupBindingCreateRequest,
    GroupBindingResponse,
    GroupBindingUpdateRequest,
    OperatorCreateRequest,
    OperatorResponse,
    QuotaInfo,
)
from app.services.auth_service import AuthService
from app.services.guanmai_client import get_guanmai_client_for_merchant

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/merchant", tags=["Merchant"])


@router.get("/wx-groups")
async def list_wx_groups(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Fetch available WeChat groups from Youjiyun API for the current merchant.

    Returns list of {wxid, nickname, member_count, head_img} for dropdown selector.
    """
    from app.services.yjy_client import yjy_manager

    # Get merchant's yjy config
    result = await db.execute(
        select(Merchant).where(Merchant.id == current_user.merchant_id)
    )
    merchant = result.scalar_one_or_none()

    if not merchant or not merchant.yjy_access_key or not merchant.yjy_robot_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="当前商户未配置有机云 API，无法获取微信群列表。请联系超级管理员配置。",
        )

    client = yjy_manager.get_client_for_merchant(str(current_user.merchant_id))
    if not client:
        # Create a temporary client just for this query
        from app.services.yjy_client import YoujiyunClient
        from app.config import settings as cfg
        client = YoujiyunClient(
            access_key=merchant.yjy_access_key,
            access_secret=merchant.yjy_access_secret or "",
            robot_key=merchant.yjy_robot_key,
            api_url=cfg.yjy_api_url,
        )

    try:
        groups = await client.get_group_list()
        return [
            {
                "wxid": g.get("wxid", ""),
                "nickname": g.get("nickName", "") or g.get("displayName", ""),
                "member_count": g.get("groupMemberCount", 0),
                "head_img": g.get("headImg", ""),
            }
            for g in groups
            if g.get("wxid", "").endswith("@chatroom")
        ]
    except Exception as e:
        logger.error("Failed to fetch wx groups from Youjiyun: %s", e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"获取微信群列表失败: {e}",
        )


@router.get("/yjy-config")
async def get_yjy_config(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """获取当前商户的有机云配置信息（隐藏密码类字段）。"""
    _require_admin(current_user)
    result = await db.execute(
        select(Merchant).where(Merchant.id == current_user.merchant_id)
    )
    merchant = result.scalar_one_or_none()
    if not merchant:
        raise HTTPException(status_code=404, detail="商户不存在")
    return {
        "yjy_access_key": merchant.yjy_access_key or "",
        "yjy_access_secret_set": bool(merchant.yjy_access_secret),
        "yjy_robot_key": merchant.yjy_robot_key or "",
    }


from pydantic import BaseModel as _BaseModel

class _YjyConfigUpdate(_BaseModel):
    yjy_access_key: str | None = None
    yjy_access_secret: str | None = None
    yjy_robot_key: str | None = None


@router.patch("/yjy-config")
async def update_yjy_config(
    data: _YjyConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """商户管理员更新自己的有机云配置。"""
    _require_admin(current_user)
    result = await db.execute(
        select(Merchant).where(Merchant.id == current_user.merchant_id)
    )
    merchant = result.scalar_one_or_none()
    if not merchant:
        raise HTTPException(status_code=404, detail="商户不存在")

    update_fields = data.model_dump(exclude_unset=True)
    for field, value in update_fields.items():
        setattr(merchant, field, value)
    await db.flush()

    return {
        "yjy_access_key": merchant.yjy_access_key or "",
        "yjy_access_secret_set": bool(merchant.yjy_access_secret),
        "yjy_robot_key": merchant.yjy_robot_key or "",
        "message": "有机云配置已更新，重启后生效",
    }

@router.get("/quota", response_model=QuotaInfo)
async def get_quota(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> QuotaInfo:
    """Get current merchant's AI order quota.

    Priority: Guanmai API first, local fallback when unavailable.
    """
    from sqlalchemy import select as sa_select
    from app.models.merchant import Merchant

    result = await db.execute(
        sa_select(Merchant).where(Merchant.id == current_user.merchant_id)
    )
    merchant = result.scalar_one_or_none()
    if merchant is None:
        return QuotaInfo(available_quota=0, is_active=False, name="商户不存在")

    # Try Guanmai API
    try:
        client = get_guanmai_client_for_merchant(merchant)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
        
    try:
        data = await client.get_subscription_quota()
        return QuotaInfo(
            available_quota=data.get("available_quota", 0),
            is_active=bool(data.get("is_active", 0)),
            name=data.get("name", merchant.name or ""),
        )
    except Exception as e:
        logger.error("Failed to fetch Guanmai quota API: %s", e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"无法从观麦服务器获取额度信息: {e}"
        )


def _require_admin(user: User) -> None:
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅商户管理员可执行此操作",
        )


@router.get("/operators", response_model=list[OperatorResponse])
async def list_operators(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OperatorResponse]:
    _require_admin(current_user)
    service = AuthService(db)
    users = await service.list_operators(current_user.merchant_id)
    return [
        OperatorResponse(
            id=u.id,
            username=u.username,
            display_name=u.display_name,
            role=u.role.value,
            is_active=u.is_active,
            created_at=u.created_at.isoformat(),
        )
        for u in users
    ]


@router.get("/auditors", response_model=list[OperatorResponse])
async def list_auditors(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OperatorResponse]:
    """List all operators for the current merchant (accessible by any merchant user).
    Used to populate the assignee dropdown for task filtering.
    """
    service = AuthService(db)
    users = await service.list_operators(current_user.merchant_id)
    return [
        OperatorResponse(
            id=u.id,
            username=u.username,
            display_name=u.display_name,
            role=u.role.value,
            is_active=u.is_active,
            created_at=u.created_at.isoformat(),
        )
        for u in users
    ]


@router.post("/operators", response_model=OperatorResponse, status_code=status.HTTP_201_CREATED)
async def create_operator(
    data: OperatorCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OperatorResponse:
    _require_admin(current_user)
    service = AuthService(db)
    try:
        user = await service.create_operator(
            merchant_id=current_user.merchant_id,
            username=data.username,
            password=data.password,
            display_name=data.display_name,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    return OperatorResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.isoformat(),
    )


@router.delete("/operators/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_operator(
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    _require_admin(current_user)
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不能删除自己的账号",
        )
    service = AuthService(db)
    deleted = await service.delete_operator(current_user.merchant_id, user_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="操作员不存在")


@router.get("/groups", response_model=list[GroupBindingResponse])
async def list_group_bindings(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[GroupBindingResponse]:
    result = await db.execute(
        select(GroupBinding)
        .where(GroupBinding.merchant_id == current_user.merchant_id)
        .order_by(GroupBinding.created_at.desc())
    )
    bindings = result.scalars().all()
    return [
        GroupBindingResponse(
            id=b.id,
            wx_group_id=b.wx_group_id,
            wx_group_name=b.wx_group_name,
            gm_customer_id=b.gm_customer_id,
            gm_customer_name=b.gm_customer_name,
            salemenu_ids=b.salemenu_ids,
            store_mappings=b.store_mappings,
            reviewer_user_ids=b.reviewer_user_ids,
            created_at=b.created_at.isoformat(),
        )
        for b in bindings
    ]


@router.post("/groups", response_model=GroupBindingResponse, status_code=status.HTTP_201_CREATED)
async def create_group_binding(
    data: GroupBindingCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GroupBindingResponse:
    _require_admin(current_user)

    existing = await db.execute(
        select(GroupBinding).where(
            GroupBinding.wx_group_id == data.wx_group_id,
            GroupBinding.merchant_id == current_user.merchant_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该微信群已被绑定",
        )

    binding = GroupBinding(
        merchant_id=current_user.merchant_id,
        wx_group_id=data.wx_group_id,
        wx_group_name=data.wx_group_name,
        gm_customer_id=data.gm_customer_id,
        gm_customer_name=data.gm_customer_name,
        salemenu_ids=data.salemenu_ids,
        store_mappings=data.store_mappings,
        reviewer_user_ids=data.reviewer_user_ids,
    )
    db.add(binding)
    await db.flush()
    await db.refresh(binding)

    return GroupBindingResponse(
        id=binding.id,
        wx_group_id=binding.wx_group_id,
        wx_group_name=binding.wx_group_name,
        gm_customer_id=binding.gm_customer_id,
        gm_customer_name=binding.gm_customer_name,
        salemenu_ids=binding.salemenu_ids,
        store_mappings=binding.store_mappings,
        reviewer_user_ids=binding.reviewer_user_ids,
        created_at=binding.created_at.isoformat(),
    )


@router.patch("/groups/{binding_id}", response_model=GroupBindingResponse)
async def update_group_binding(
    binding_id: UUID,
    data: GroupBindingUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GroupBindingResponse:
    """Update an existing group binding."""
    _require_admin(current_user)
    result = await db.execute(
        select(GroupBinding).where(
            GroupBinding.id == binding_id,
            GroupBinding.merchant_id == current_user.merchant_id,
        )
    )
    binding = result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="绑定不存在")

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(binding, field, value)

    await db.flush()
    await db.refresh(binding)
    return GroupBindingResponse(
        id=binding.id,
        wx_group_id=binding.wx_group_id,
        wx_group_name=binding.wx_group_name,
        gm_customer_id=binding.gm_customer_id,
        gm_customer_name=binding.gm_customer_name,
        salemenu_ids=binding.salemenu_ids,
        store_mappings=binding.store_mappings,
        reviewer_user_ids=binding.reviewer_user_ids,
        created_at=binding.created_at.isoformat(),
    )

@router.delete("/groups/{binding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group_binding(
    binding_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    _require_admin(current_user)
    result = await db.execute(
        select(GroupBinding).where(
            GroupBinding.id == binding_id,
            GroupBinding.merchant_id == current_user.merchant_id,
        )
    )
    binding = result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="绑定不存在")
    await db.delete(binding)
    await db.flush()
