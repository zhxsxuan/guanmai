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
    task_id: str = Field("", description="创建的任务ID (为空时说明未创建任务)")
    message: str = Field("消息已接收，正在处理", description="提示信息")


class DifyWebhookPayload(BaseModel):
    """Incoming message from Dify Chatflow HTTP request node.

    Dify sends this when the intent classifier routes to '下单'.
    The `user` field is formatted as "wxbot:{session}::{sender}" by operator.
    """

    message_id: str = Field(..., description="Dify sys.message_id (用于幂等)")
    user: str = Field(..., description="格式: wxbot:{session}::{sender}")
    query: str = Field(..., description="用户消息内容")
    conversation_id: str = Field("", description="Dify conversation ID")
    force_manual: bool = Field(False, description="如果是多次识别失败，Dify可传True强制转人工挂起")


class DifyValidatePayload(BaseModel):
    """Payload for pre-validating order messages from Dify."""
    
    query: str = Field(..., description="用户当前发送的订单内容")
    user: str = Field(..., description="格式: wxbot:{session}::{sender}")


class DifyValidateResponse(BaseModel):
    """Response returned to Dify indicating if the order is valid or needs clarification."""
    
    is_valid: bool = Field(..., description="订单信息是否完整无歧义")
    reply_suggest: str = Field("", description="如果无效，提供给用户的修正话术建议")
    parsed_items: list[dict] = Field(default_factory=list, description="解析出的中间商品信息，供调试或拼装修饰")


class SubscriptionPayload(BaseModel):
    """Incoming message from operator's subscription_url.

    Operator forwards all messages (text + image) to this endpoint.
    Image messages include base64-encoded image data.
    """

    event: str = Field("new_message", description="事件类型")
    timestamp: int = Field(0, description="Unix 时间戳")
    session: str = Field(..., description="会话名 (群名)")
    sender: str = Field(..., description="发送人昵称")
    sender_remark: str | None = Field("", description="发送人备注名")
    source_type: str = Field("friend", description="消息来源类型")
    content: str = Field("", description="文本内容 / 图片路径")
    message_type: str = Field("text", description="text | image")
    image_name: str = Field("", description="图片文件名")
    image_path: str = Field("", description="图片本地路径")
    image_base64: str | None = Field(None, description="图片 base64 编码")
