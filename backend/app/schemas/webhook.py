"""Pydantic schemas for webhook message reception."""

from datetime import datetime

from pydantic import BaseModel, Field


class WebhookMessage(BaseModel):
    """Incoming webhook message from WeChat relay service."""

    event_id: str = Field(..., description="事件唯一ID，用于幂等控制")
    group_id: str = Field(..., description="微信群 ID")
    user_id: str = Field(..., description="发送者微信 ID")
    message_type: str = Field(..., pattern=r"^(text|image)$", description="消息类型: text | image")
    content: str = Field("", description="文本内容")
    media_url: str = Field("", description="图片/媒体 URL")
    timestamp: datetime = Field(..., description="消息时间戳 ISO8601")


class WebhookResponse(BaseModel):
    """Response after accepting a webhook message."""

    status: str = Field("accepted", description="处理状态")
    task_id: str = Field(..., description="创建的任务ID")
    message: str = Field("消息已接收，正在处理", description="提示信息")
