"""Pydantic schemas for authentication and merchant management."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    merchant_name: str = Field(..., min_length=2, max_length=255)
    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserInfo(BaseModel):
    id: uuid.UUID
    merchant_id: uuid.UUID
    merchant_name: str
    username: str
    display_name: str
    role: str

    model_config = {"from_attributes": True}


class MerchantRegisterRequest(BaseModel):
    merchant_name: str = Field(..., min_length=2, max_length=255, description="商户名称")
    username: str = Field(..., min_length=2, max_length=100, description="管理员用户名")
    password: str = Field(..., min_length=6, max_length=128, description="密码")
    display_name: str = Field(..., min_length=1, max_length=100, description="显示名称")


class MerchantInfo(BaseModel):
    id: uuid.UUID
    name: str
    gm_station_id: str | None
    is_active: bool

    model_config = {"from_attributes": True}


class OperatorCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = Field(..., min_length=1, max_length=100)


class OperatorResponse(BaseModel):
    id: uuid.UUID
    username: str
    display_name: str
    role: str
    is_active: bool
    created_at: str

    model_config = {"from_attributes": True}


class GroupBindingCreateRequest(BaseModel):
    wx_group_id: str = Field(..., min_length=1, max_length=255, description="微信群ID")
    wx_group_name: str = Field("", max_length=255, description="微信群名称")
    gm_customer_id: str | None = Field(None, max_length=100, description="观麦客户ID")
    gm_customer_name: str | None = Field(None, max_length=255, description="观麦客户名称")
    salemenu_ids: list[str] | None = Field(None, description="绑定的报价单ID列表")
    store_mappings: dict[str, str] | None = Field(
        None,
        description="门店别名到观麦客户ID映射，如 {'柠檬':'S12345'}",
    )
    reviewer_user_ids: list[str] | None = Field(None, description="审核员 User ID 列表，空则所有人可见")


class GroupBindingUpdateRequest(BaseModel):
    wx_group_name: str | None = None
    gm_customer_id: str | None = None
    gm_customer_name: str | None = None
    salemenu_ids: list[str] | None = None
    store_mappings: dict[str, str] | None = None
    reviewer_user_ids: list[str] | None = None


class GroupBindingResponse(BaseModel):
    id: uuid.UUID
    wx_group_id: str
    wx_group_name: str
    gm_customer_id: str | None = None
    gm_customer_name: str | None = None
    salemenu_ids: list[str] | None = None
    store_mappings: dict[str, str] | None = None
    reviewer_user_ids: list[str] | None = None
    created_at: str

    model_config = {"from_attributes": True}


# ── SSO schemas ────────────────────────────────────────────────────────


class GmSsoRequest(BaseModel):
    code: str = Field(..., min_length=1, description="观麦 ERP 跳转携带的 base64url 认证码")


class QuotaInfo(BaseModel):
    available_quota: int = Field(0, description="剩余可用额度")
    is_active: bool = Field(True, description="是否已开通")
    name: str = Field("", description="租户名称")


class GmSsoResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserInfo
    quota: QuotaInfo


# ── Super Admin schemas ────────────────────────────────────────────────


class AdminMerchantRead(BaseModel):
    id: uuid.UUID
    name: str
    gm_station_id: str | None = None
    gm_group_id: str | None = None
    gm_appid: str | None = None
    gm_secret: str | None = None
    yjy_access_key: str | None = None
    yjy_access_secret: str | None = None
    yjy_robot_key: str | None = None
    quota_used: int
    total_quota: int
    upstream_quota: int | None = None
    upstream_quota_error: str | None = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminMerchantCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    admin_username: str = Field(..., min_length=2, max_length=100)
    admin_password: str = Field(..., min_length=6, max_length=128)
    admin_display_name: str = Field(..., min_length=1, max_length=100)
    gm_station_id: str | None = None
    gm_group_id: str | None = None
    gm_appid: str | None = None
    gm_secret: str | None = None
    yjy_access_key: str | None = None
    yjy_access_secret: str | None = None
    yjy_robot_key: str | None = None
    total_quota: int = 1000


class AdminMerchantUpdate(BaseModel):
    name: str | None = None
    gm_station_id: str | None = None
    gm_appid: str | None = None
    gm_secret: str | None = None
    yjy_access_key: str | None = None
    yjy_access_secret: str | None = None
    yjy_robot_key: str | None = None
    total_quota: int | None = None
    is_active: bool | None = None

