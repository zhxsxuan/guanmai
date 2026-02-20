"""Pydantic schemas for authentication and user management."""

import uuid

from pydantic import BaseModel, Field


# ── Auth ──────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    """Login request body."""

    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)


class TokenResponse(BaseModel):
    """JWT token response."""

    access_token: str
    token_type: str = "bearer"


class UserInfo(BaseModel):
    """Current user info returned by /me."""

    id: uuid.UUID
    merchant_id: uuid.UUID
    merchant_name: str
    username: str
    display_name: str
    role: str

    model_config = {"from_attributes": True}


# ── Merchant Registration ─────────────────────────────────────────────

class MerchantRegisterRequest(BaseModel):
    """Register a new merchant + admin user."""

    merchant_name: str = Field(..., min_length=2, max_length=255, description="商户名称")
    username: str = Field(..., min_length=2, max_length=100, description="管理员用户名")
    password: str = Field(..., min_length=6, max_length=128, description="密码")
    display_name: str = Field(..., min_length=1, max_length=100, description="显示名称")


class MerchantInfo(BaseModel):
    """Merchant info."""

    id: uuid.UUID
    name: str
    gm_station_id: str | None
    is_active: bool

    model_config = {"from_attributes": True}


# ── Operator Management ──────────────────────────────────────────────

class OperatorCreateRequest(BaseModel):
    """Admin creates an operator."""

    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = Field(..., min_length=1, max_length=100)


class OperatorResponse(BaseModel):
    """Operator info response."""

    id: uuid.UUID
    username: str
    display_name: str
    role: str
    is_active: bool
    created_at: str

    model_config = {"from_attributes": True}


# ── Group Binding ────────────────────────────────────────────────────

class GroupBindingCreateRequest(BaseModel):
    """Bind a WeChat group to a merchant."""

    wx_group_id: str = Field(..., min_length=1, max_length=255, description="微信群 ID")
    wx_group_name: str = Field("", max_length=255, description="微信群名称")
    gm_customer_id: str | None = Field(None, max_length=100, description="观麦客户 ID (sid)")
    gm_customer_name: str | None = Field(None, max_length=255, description="客户名称")


class GroupBindingResponse(BaseModel):
    """Group binding info."""

    id: uuid.UUID
    wx_group_id: str
    wx_group_name: str
    gm_customer_id: str | None = None
    gm_customer_name: str | None = None
    created_at: str

    model_config = {"from_attributes": True}
