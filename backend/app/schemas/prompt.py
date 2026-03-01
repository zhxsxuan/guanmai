"""Pydantic schemas for PromptTemplate CRUD and testing."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class PromptTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="模板名称")
    prompt_type: str = Field(..., description="模板类型: parsing / agent")
    group_binding_id: uuid.UUID | None = Field(None, description="绑定的微信群ID（留空=商户默认）")
    content: str = Field("", description="自定义追加的 Prompt 内容")
    is_active: bool = Field(True, description="是否启用")


class PromptTemplateUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    content: str | None = None
    group_binding_id: uuid.UUID | None = None
    is_active: bool | None = None


class PromptTemplateResponse(BaseModel):
    id: uuid.UUID
    merchant_id: uuid.UUID
    group_binding_id: uuid.UUID | None = None
    name: str
    prompt_type: str
    content: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    # Include group name for display
    group_name: str | None = None

    model_config = {"from_attributes": True}


class PromptTestRequest(BaseModel):
    """Test a prompt template by sending text to the LLM."""
    prompt_content: str = Field(..., description="要测试的 Prompt 追加内容")
    test_text: str = Field(..., min_length=1, description="测试用的订单文本")


class PromptTestResponse(BaseModel):
    """Result of prompt testing."""
    result: dict = Field(..., description="LLM 解析结果 JSON")
    prompt_used: str = Field(..., description="实际发送给 LLM 的完整 system prompt (截断)")
