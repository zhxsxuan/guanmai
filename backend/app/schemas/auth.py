"""Pydantic schemas for authentication and merchant management."""

import uuid

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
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


class GroupBindingResponse(BaseModel):
    id: uuid.UUID
    wx_group_id: str
    wx_group_name: str
    gm_customer_id: str | None = None
    gm_customer_name: str | None = None
    salemenu_ids: list[str] | None = None
    store_mappings: dict[str, str] | None = None
    created_at: str

    model_config = {"from_attributes": True}
