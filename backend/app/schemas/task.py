"""Task-related Pydantic schemas."""

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class ParsedItem(BaseModel):
    raw_name: str = Field(..., description="原始商品名")
    quantity: float | None = Field(None, description="数量")
    unit: str | None = Field(None, description="单位")
    suggest_sku_id: str | None = Field(None, description="建议SKU ID")
    suggest_sku_name: str | None = Field(None, description="建议SKU名称")
    confidence: float = Field(0.0, ge=0.0, le=1.0, description="匹配置信度")
    unit_price: float | None = Field(None, description="单价")
    note: str | None = Field(None, description="备注")


class ParsedStore(BaseModel):
    store_name: str = Field(..., description="识别到的门店名称")
    items: list[ParsedItem] = Field(default_factory=list)


class ParsedDateGroup(BaseModel):
    """A group of items sharing the same (date, store) combination."""
    receive_date: str | None = Field(None, description="该组收货日期 YYYY-MM-DD")
    store_name: str = Field("默认", description="门店名")
    items: list[ParsedItem] = Field(default_factory=list)


class AIParseResult(BaseModel):
    items: list[ParsedItem] = Field(default_factory=list)
    stores: list[ParsedStore] | None = Field(None, description="多门店结构(兼容)")
    date_groups: list[ParsedDateGroup] | None = Field(None, description="多日期+多门店分组")
    raw_text: str = Field("", description="OCR/原始文本")
    receive_time: str | None = Field(None, description="识别到的收货时间")
    receive_date: str | None = Field(None, description="识别到的收货日期")


class HumanEditItem(BaseModel):
    sku_id: str = Field(..., description="确认SKU ID")
    sku_name: str = Field(..., description="确认SKU名称")
    quantity: float = Field(..., gt=0, description="确认数量")
    unit: str = Field(..., description="确认单位")
    unit_price: float | None = Field(None, description="单价")
    note: str | None = Field(None, description="备注")


class HumanEditStore(BaseModel):
    store_name: str = Field(..., description="门店名")
    items: list[HumanEditItem] = Field(default_factory=list)


class HumanDateGroup(BaseModel):
    """Human-edited group for one (date, store) combination."""
    receive_date: str | None = Field(None, description="收货日期 YYYY-MM-DD")
    store_name: str = Field("默认", description="门店名")
    items: list[HumanEditItem] = Field(default_factory=list)


class HumanEditResult(BaseModel):
    items: list[HumanEditItem] = Field(default_factory=list)
    stores: list[HumanEditStore] | None = Field(None, description="多门店人工修正(兼容)")
    date_groups: list[HumanDateGroup] | None = Field(None, description="多日期+多门店分组")


class TaskStatusEnum(str, Enum):
    PENDING = "pending"
    PENDING_MANUAL_SKU = "pending_manual_sku"
    PENDING_MANUAL_STORE = "pending_manual_store"
    REVIEWING = "reviewing"
    SUBMITTED = "submitted"
    DONE = "done"
    FAILED = "failed"


class TaskCreate(BaseModel):
    source_event_id: UUID
    group_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    message_type: str = Field(..., pattern=r"^(text|image)$")
    raw_text: str | None = None
    raw_media_url: str | None = None
    ai_result: AIParseResult | None = None


class TaskUpdate(BaseModel):
    human_result: HumanEditResult | None = None
    status: TaskStatusEnum | None = None


class TaskConfirm(BaseModel):
    human_result: HumanEditResult
    receive_begin_time: str | None = None
    receive_end_time: str | None = None
    group_index: int | None = Field(None, description="逐组下单时指定的组索引 (0-based)")


class TaskResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    source_event_id: UUID
    group_id: str
    user_id: str
    message_type: str
    raw_text: str | None
    raw_media_url: str | None
    ai_result_json: AIParseResult | None
    human_result_json: HumanEditResult | None
    status: TaskStatusEnum
    openapi_order_id: str | dict | list | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int
    page: int
    page_size: int
