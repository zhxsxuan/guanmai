"""Webhook API endpoints for receiving WeChat messages.

Three entry points:
    1. POST /webhook/message       — original direct webhook (event_id based)
    2. POST /webhook/dify          — Dify Chatflow HTTP node (message_id based)
    3. POST /webhook/subscription  — operator subscription_url (text + image)
"""

import asyncio
import base64
import hashlib
import logging
import os
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.merchant import GroupBinding
from app.models.order_task import OrderTask, TaskStatus
from app.schemas.webhook import (
    DifyValidatePayload,
    DifyValidateResponse,
    DifyWebhookPayload,
    SubscriptionPayload,
    WebhookMessage,
    WebhookResponse,
)
from app.services.ai_service import parse_order_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook", tags=["Webhook"])


# ── Helper: parse operator user string ────────────────────────────────

def _parse_operator_user(user: str) -> tuple[str, str]:
    """Parse operator's user format 'wxbot:{session}::{sender}' into (group_id, user_id).

    Examples:
        "wxbot:海底捞订单群::张三"  → ("海底捞订单群", "张三")
        "wxbot:测试群::李四-采购"   → ("测试群", "李四-采购")
        "海底捞订单群::张三"        → ("海底捞订单群", "张三")  (no prefix)
    """
    raw = user
    if raw.startswith("wxbot:"):
        raw = raw[6:]  # strip "wxbot:" prefix

    if "::" in raw:
        parts = raw.split("::", 1)
        return parts[0].strip(), parts[1].strip()

    # Fallback: entire string is session, sender unknown
    return raw.strip(), "unknown"


def _deterministic_uuid(value: str) -> uuid.UUID:
    """Create a deterministic UUID from a string (for idempotency)."""
    h = hashlib.sha256(value.encode("utf-8")).digest()
    return uuid.UUID(bytes=h[:16], version=4)


def _normalize_text(text: str) -> str:
    """Best-effort normalization for incoming text."""
    s = (text or "").strip()
    if not s:
        return s

    if "\\u" in s:
        try:
            unescaped = s.encode("utf-8").decode("unicode_escape")
            if unescaped and unescaped != s:
                s = unescaped
        except Exception:
            pass

    for src in ("latin1", "cp1252"):
        try:
            repaired = s.encode(src).decode("utf-8")
            if repaired and repaired != s:
                s = repaired
                break
        except Exception:
            continue

    return s

# ── Helper: send reply to WeChat group via operator ───────────────────

async def notify_wechat_group(
    session: str,
    content: str,
    at: list[str] | None = None,
) -> bool:
    """Send a message to a WeChat group via operator's /webhook/send API.

    Args:
        session: Group name (session name in operator)
        content: Message text to send
        at: Optional list of user names to @

    Returns:
        True if message was queued successfully.
    """
    if not settings.operator_url:
        logger.warning("operator_url not configured, cannot send reply")
        return False

    url = f"{settings.operator_url.rstrip('/')}/webhook/send"
    payload = {"session": session, "content": content}
    if at:
        payload["at"] = at  # type: ignore[assignment]

    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            # Retry up to 3 times with delay (operator may be busy)
            for attempt in range(3):
                resp = await client.post(url, json=payload)
                if resp.status_code in (200, 202):
                    logger.info("Reply sent to group '%s': %s", session, content[:60])
                    return True
                if resp.status_code >= 500 and attempt < 2:
                    import asyncio
                    await asyncio.sleep(1.0 * (attempt + 1))
                    logger.info("Retrying operator send (attempt %d, status=%d)", attempt + 2, resp.status_code)
                    continue
                logger.warning("operator reply failed: status=%d url=%s body=%s",
                               resp.status_code, url, resp.text[:200])
                return False
    except Exception as e:
        logger.warning("Failed to send reply to operator: %s", e)
        return False


# ── 1. Original direct webhook ────────────────────────────────────────

@router.post("/message", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def receive_message(
    data: WebhookMessage,
    db: AsyncSession = Depends(get_db),
) -> WebhookResponse:
    """Receive a WeChat message via direct webhook.

    Features:
    - event_id idempotency: duplicate messages return the existing task
    - Immediate storage: saves to DB and returns instantly
    - Async processing: AI parsing runs in background
    - Group binding check: rejects messages from unbound groups
    """

    # ── 1. Idempotency: check if event_id already processed ──────────
    try:
        event_uuid = uuid.UUID(data.event_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="event_id 必须是有效的 UUID",
        )

    existing = await db.execute(
        select(OrderTask).where(OrderTask.source_event_id == event_uuid)
    )
    existing_task = existing.scalar_one_or_none()
    if existing_task is not None:
        logger.info("Duplicate event_id %s, returning existing task", data.event_id)
        return WebhookResponse(
            status="duplicate",
            task_id=str(existing_task.id),
            message="消息已处理过（幂等返回）",
        )

    # ── 2. Group binding check: find merchant ─────────────────────────
    binding_result = await db.execute(
        select(GroupBinding).where(GroupBinding.wx_group_id == data.group_id)
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"该群未绑定商户 (group_id: {data.group_id})",
        )

    # ── 3. Create order task (入库即返回) ──────────────────────────────
    task = OrderTask(
        source_event_id=event_uuid,
        merchant_id=binding.merchant_id,
        group_id=data.group_id,
        user_id=data.user_id,
        message_type=data.message_type,
        raw_text=_normalize_text(data.content) if data.message_type == "text" else "",
        raw_media_url=data.media_url if data.message_type == "image" else "",
        status=TaskStatus.PENDING,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    task_id_str = str(task.id)
    logger.info("Created task %s for group %s (merchant %s)",
                task_id_str, data.group_id, binding.merchant_id)

    # ── 4. Immediate acknowledgment for images ────────────────────────
    if data.message_type == "image":
        asyncio.create_task(
            notify_wechat_group(
                session=data.group_id,
                content="已收到图片，正在识别中，请稍候...",
                at=[data.user_id] if data.user_id else None,
            )
        )

    # ── 5. Fire-and-forget async AI parsing ───────────────────────────
    asyncio.create_task(parse_order_task(task_id_str))

    return WebhookResponse(
        status="accepted",
        task_id=task_id_str,
        message="消息已接收，正在处理",
    )


# ── 2. Dify Chatflow webhook ─────────────────────────────────────────

@router.post("/dify", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def receive_dify_message(
    data: DifyWebhookPayload,
    db: AsyncSession = Depends(get_db),
) -> WebhookResponse:
    """Receive an order message forwarded by Dify Chatflow.

    Dify sends this when it classifies a message as '下单'.
    The user field is formatted as 'wxbot:{session}::{sender}'.
    """

    # ── 1. Parse user → group_id + user_id ────────────────────────────
    group_id, user_id = _parse_operator_user(data.user)
    if not group_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无法从 user 字段解析群名: {data.user}",
        )

    logger.info("Dify webhook: group='%s' user='%s' query='%s'",
                group_id, user_id, data.query[:60])

    # ── 2. Idempotency via message_id ─────────────────────────────────
    event_uuid = _deterministic_uuid(f"dify:{data.message_id}")

    existing = await db.execute(
        select(OrderTask).where(OrderTask.source_event_id == event_uuid)
    )
    existing_task = existing.scalar_one_or_none()
    if existing_task is not None:
        logger.info("Duplicate Dify message_id %s, returning existing task", data.message_id)
        return WebhookResponse(
            status="duplicate",
            task_id=str(existing_task.id),
            message="消息已处理过（幂等返回）",
        )

    # ── 3. Group binding check ────────────────────────────────────────
    binding_result = await db.execute(
        select(GroupBinding).where(GroupBinding.wx_group_id == group_id)
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        logger.warning("Dify message from unbound group '%s', skipping", group_id)
        return WebhookResponse(
            status="skipped",
            task_id="",
            message=f"该群未绑定商户 (group: {group_id})",
        )

    # ── 4. Create order task ──────────────────────────────────────────
    task = OrderTask(
        source_event_id=event_uuid,
        merchant_id=binding.merchant_id,
        group_id=group_id,
        user_id=user_id,
        message_type="text",
        raw_text=_normalize_text(data.query),
        status=TaskStatus.PENDING_MANUAL_SKU if data.force_manual else TaskStatus.PENDING,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    task_id_str = str(task.id)
    logger.info("Created task %s from Dify for group '%s' (merchant %s)",
                task_id_str, group_id, binding.merchant_id)

    # ── 5. Async AI parsing or Manual Hang ────────────────────────────
    if data.force_manual:
        logger.info("Task %s is paused waiting for manual SKU addition", task_id_str)
        return WebhookResponse(
            status="accepted",
            task_id=task_id_str,
            message="多次识别失败，订单已转交人工核对补充",
        )
    else:
        asyncio.create_task(parse_order_task(task_id_str))
        return WebhookResponse(
            status="accepted",
            task_id=task_id_str,
            message="订单消息已接收，正在处理",
        )


@router.post("/dify/validate", response_model=DifyValidateResponse)
async def validate_dify_message(
    data: DifyValidatePayload,
    db: AsyncSession = Depends(get_db),
) -> DifyValidateResponse:
    """Validate an order message from Dify before submitting.
    
    Used by Dify HTTP node to check if the order is clear enough
    (has quantities, SKUs exist) before confirming.
    """
    from app.schemas.webhook import DifyValidateResponse
    from app.services.ai_service import validate_order_text

    # 1. Parse user → group_id
    group_id, _ = _parse_operator_user(data.user)
    if not group_id:
        return DifyValidateResponse(
            is_valid=False,
            reply_suggest="系统错误：无法识别群名。",
        )

    # 2. Group binding check to get customer_id and salemenu_ids
    binding_result = await db.execute(
        select(GroupBinding)
        .where(GroupBinding.wx_group_id == group_id)
    )
    binding = binding_result.scalar_one_or_none()
    customer_id = binding.gm_customer_id if binding else None
    salemenu_ids = binding.salemenu_ids if binding else None

    # 3. Stateless validation
    result = await validate_order_text(_normalize_text(data.query), customer_id, salemenu_ids=salemenu_ids)
    
    return DifyValidateResponse(
        is_valid=result["is_valid"],
        reply_suggest=result["reply_suggest"],
        parsed_items=result["parsed_items"],
    )


# ── 3. Operator subscription_url webhook ─────────────────────────────

@router.post("/subscription", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def receive_subscription_message(
    data: SubscriptionPayload,
    db: AsyncSession = Depends(get_db),
) -> WebhookResponse:
    """Receive a message from operator's subscription_url.

    Handles both text and image messages.
    Image messages include base64-encoded data — we decode and save locally,
    then trigger OCR → AI parsing.
    """

    # ── 1. Parse group & user ─────────────────────────────────────────
    group_id = data.session.strip()
    user_id = (data.sender_remark or data.sender).strip()
    if not group_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="session (群名) 不能为空",
        )

    logger.info("Subscription webhook: group='%s' user='%s' type='%s'",
                group_id, user_id, data.message_type)

    # ── Cooperative routing: text handled by Dify, images here ────
    if data.message_type == "text" and settings.use_dify:
        logger.info(
            "Skipping text in subscription (Dify handles text): '%s'",
            data.content[:60],
        )
        return WebhookResponse(
            status="skipped",
            task_id="",
            message="文字消息由 Dify 路径处理",
        )

    # ── 2. Idempotency ────────────────────────────────────────────────
    # Use timestamp + session + sender as unique key
    idempotency_key = f"sub:{data.timestamp}:{data.session}:{data.sender}:{data.content[:50]}"
    event_uuid = _deterministic_uuid(idempotency_key)

    existing = await db.execute(
        select(OrderTask).where(OrderTask.source_event_id == event_uuid)
    )
    existing_task = existing.scalar_one_or_none()
    if existing_task is not None:
        return WebhookResponse(
            status="duplicate",
            task_id=str(existing_task.id),
            message="消息已处理过（幂等返回）",
        )

    # ── 3. Group binding check ────────────────────────────────────────
    binding_result = await db.execute(
        select(GroupBinding).where(GroupBinding.wx_group_id == group_id)
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        logger.warning("Subscription message from unbound group '%s', skipping", group_id)
        return WebhookResponse(
            status="skipped",
            task_id="",
            message=f"该群未绑定商户 (group: {group_id})",
        )

    # ── 4. Handle image: decode base64 → save file ────────────────────
    media_url = ""
    message_type = data.message_type

    if message_type == "image" and data.image_base64:
        try:
            img_bytes = base64.b64decode(data.image_base64)
            img_dir = os.path.join(os.path.dirname(__file__), "..", "..", "static", "images")
            os.makedirs(img_dir, exist_ok=True)

            # Use event_uuid as filename
            ext = os.path.splitext(data.image_name)[1] if data.image_name else ".jpg"
            if not ext:
                ext = ".jpg"
            img_filename = f"{event_uuid}{ext}"
            img_path = os.path.join(img_dir, img_filename)

            with open(img_path, "wb") as f:
                f.write(img_bytes)

            media_url = f"http://127.0.0.1:8000/static/images/{img_filename}"
            logger.info("Saved subscription image to %s (%d bytes)", img_path, len(img_bytes))
        except Exception as e:
            logger.error("Failed to decode/save image: %s", e)
            return WebhookResponse(
                status="error",
                task_id="",
                message=f"图片解码失败: {e}",
            )
    elif message_type == "image" and not data.image_base64:
        logger.warning("Image message without base64 data, skipping")
        return WebhookResponse(
            status="skipped",
            task_id="",
            message="图片消息缺少 base64 数据",
        )

    # ── 5. Create order task ──────────────────────────────────────────
    task = OrderTask(
        source_event_id=event_uuid,
        merchant_id=binding.merchant_id,
        group_id=group_id,
        user_id=user_id,
        message_type=message_type,
        raw_text=_normalize_text(data.content) if message_type == "text" else "",
        raw_media_url=media_url if message_type == "image" else "",
        status=TaskStatus.PENDING,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    task_id_str = str(task.id)
    logger.info("Created task %s from subscription for group '%s'",
                task_id_str, group_id)

    # ── 6. Immediate acknowledgment for images ────────────────────────
    if message_type == "image":
        asyncio.create_task(
            notify_wechat_group(
                session=group_id,
                content="已收到图片，正在识别中，请稍候...",
                at=[user_id] if user_id and user_id != "unknown" else None,
            )
        )

    # ── 7. Async AI parsing ───────────────────────────────────────────
    asyncio.create_task(parse_order_task(task_id_str))

    return WebhookResponse(
        status="accepted",
        task_id=task_id_str,
        message="消息已接收，正在处理",
    )
