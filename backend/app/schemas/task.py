"""Task-related Pydantic schemas (Request/Response DTOs)."""

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


# ── AI Parse Result (结构化输出) ──────────────────────────────────────


class ParsedItem(BaseModel):
    """Single parsed item from AI extraction."""

    raw_name: str = Field(..., description="原始识别的商品名")
    quantity: float | None = Field(None, description="数量")
    unit: str | None = Field(None, description="单位")
    suggest_sku_id: str | None = Field(None, description="建议匹配的 SKU ID")
    suggest_sku_name: str | None = Field(None, description="建议匹配的 SKU 名称")
    confidence: float = Field(0.0, ge=0.0, le=1.0, description="匹配置信度 0.0-1.0")
    unit_price: float | None = Field(None, description="单价 (元)")
    note: str | None = Field(None, description="备注")


class AIParseResult(BaseModel):
    """AI parse result containing a list of parsed items."""

    items: list[ParsedItem] = Field(default_factory=list)
    raw_text: str = Field("", description="OCR/原始文本")
    receive_time: str | None = Field(None, description="AI 提取的收货时间原始表述")
    receive_date: str | None = Field(None, description="AI 推算的收货日期 (YYYY-MM-DD)")


# ── Human Edit Result (人工修正) ──────────────────────────────────────


class HumanEditItem(BaseModel):
    """Single item after human editing."""

    sku_id: str = Field(..., description="确认的 SKU ID")
    sku_name: str = Field(..., description="确认的 SKU 名称")
    quantity: float = Field(..., gt=0, description="确认的数量")
    unit: str = Field(..., description="确认的单位")
    unit_price: float | None = Field(None, description="单价 (元)")
    note: str | None = Field(None, description="备注")


class HumanEditResult(BaseModel):
    """Human-edited result for the order."""

    items: list[HumanEditItem] = Field(default_factory=list)


# ── Task Status ──────────────────────────────────────────────────────


class TaskStatusEnum(str, Enum):
    """Task status values (mirrors ORM enum)."""

    PENDING = "pending"
    REVIEWING = "reviewing"
    SUBMITTED = "submitted"
    DONE = "done"
    FAILED = "failed"


# ── Request Schemas ──────────────────────────────────────────────────


class TaskCreate(BaseModel):
    """Request body to create a new task (for testing / manual creation)."""

    source_event_id: UUID = Field(..., description="幂等: 来源事件ID")
    group_id: str = Field(..., min_length=1, description="群组ID")
    user_id: str = Field(..., min_length=1, description="用户ID")
    message_type: str = Field(..., pattern=r"^(text|image)$", description="消息类型")
    raw_text: str | None = Field(None, description="原始文本")
    raw_media_url: str | None = Field(None, description="图片URL")
    ai_result: AIParseResult | None = Field(None, description="AI 解析结果")


class TaskUpdate(BaseModel):
    """Request body to update a task (human review edits)."""

    human_result: HumanEditResult | None = Field(None, description="人工修正结果")
    status: TaskStatusEnum | None = Field(None, description="更新状态")


class TaskConfirm(BaseModel):
    """Request body to confirm and place the order."""

    human_result: HumanEditResult = Field(..., description="最终确认的订单商品")
    receive_begin_time: str | None = Field(None, description="收货开始时间 (YYYY-MM-DD HH:MM:SS)")
    receive_end_time: str | None = Field(None, description="收货截止时间 (YYYY-MM-DD HH:MM:SS)")


# ── Response Schemas ────────────────────────────────────────────────


class TaskResponse(BaseModel):
    """Full task response (single task)."""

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
    openapi_order_id: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    """Paginated task list response."""

    items: list[TaskResponse]
    total: int
    page: int
    page_size: int
