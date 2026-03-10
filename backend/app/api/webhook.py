"""Webhook API endpoints for receiving WeChat messages.

Two entry points:
    1. POST /webhook/message       — original direct webhook (event_id based)
    2. POST /webhook/subscription  — operator subscription_url (text + image)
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
    SubscriptionPayload,
    WebhookMessage,
    WebhookResponse,
)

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
    merchant_id: str | None = None,
) -> bool:
    """Send a message to a WeChat group via Youjiyun WebSocket.

    Args:
        session: Group wxid (e.g. 123456@chatroom) or Friend wxid
        content: Message text to send
        at: Optional list of user wxids to @
        merchant_id: Merchant UUID string to find the correct YJY client

    Returns:
        True if message was sent successfully via WebSocket.
    """
    from app.services.yjy_client import yjy_manager

    client = yjy_manager.get_client()
    if not client:
        logger.warning("Global YJY client not configured.")
        return False

    robot_key = None
    if merchant_id:
        robot_key = yjy_manager.get_robot_key_for_merchant(merchant_id)

    if not robot_key:
        # Try to find merchant via group binding
        try:
            from app.database import async_session_factory
            from sqlalchemy import select
            from app.models.merchant import GroupBinding
            async with async_session_factory() as db:
                result = await db.execute(
                    select(GroupBinding.merchant_id).where(GroupBinding.wx_group_id == session)
                )
                row = result.scalar_one_or_none()
                if row:
                    robot_key = yjy_manager.get_robot_key_for_merchant(str(row))
        except Exception as e:
            logger.error("Error looking up merchant for session %s: %s", session, e)

    if not robot_key:
        logger.warning("No YJY robot_key found for session=%s merchant=%s", session, merchant_id)
        return False

    return await client.send_text(
        robot_key=robot_key,
        friends=[session],
        content=content,
        at_user_list=at,
    )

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
    binding = binding_result.scalars().first()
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
    from app.services.ai_service import parse_order_task
    asyncio.create_task(parse_order_task(task_id_str))

    return WebhookResponse(
        status="accepted",
        task_id=task_id_str,
        message="消息已接收，正在处理",
    )


# ── 2. Operator subscription_url webhook ─────────────────────────────

@router.post("/subscription", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def receive_subscription_message(
    data: SubscriptionPayload,
    db: AsyncSession = Depends(get_db),
) -> WebhookResponse:
    """Receive a message from operator's subscription_url.

    Handles both text and image messages.
    Text messages go through intent classification first.
    Image messages include base64-encoded data — we decode and save locally,
    then trigger OCR → AI parsing.
    """

    # ── 0. Skip bot's own messages ────────────────────────────────────
    sender = (data.sender or "").strip()
    if sender.lower() in ("self", ""):
        return WebhookResponse(status="skipped", task_id="", message="忽略自己发送的消息")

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

    # ── 1.5. Save user message + route through agent for text ─────────
    if data.message_type == "text":
        content = _normalize_text(data.content)
        if not content:
            return WebhookResponse(status="skipped", task_id="", message="空消息")

        # Save user message to chat history
        from app.services.context_service import save_message
        await save_message(db, group_id, user_id, "user", content)

        # Route through agent (function calling)
        from app.services.agent_service import agent_handle_message
        reply = await agent_handle_message(db, group_id, user_id, content, merchant_id=binding.merchant_id)

        if reply:
            asyncio.create_task(
                notify_wechat_group(
                    session=group_id,
                    content=reply,
                    at=[user_id] if user_id and user_id != "unknown" else None,
                )
            )

        return WebhookResponse(
            status="accepted",
            task_id="",
            message="消息已通过 Agent 处理",
        )

    elif data.message_type == "image":
        # Save image receipt to chat history
        from app.services.context_service import save_message
        await save_message(db, group_id, user_id, "user", "[图片消息]")

    # ── Below: image message flow ─────────────────────────────────────

    if data.message_type != "image":
        return WebhookResponse(status="skipped", task_id="", message="未知消息类型")

    # ── 2. Decode image ───────────────────────────────────────────────
    if not data.image_base64:
        logger.warning("Image message without base64 data, skipping")
        return WebhookResponse(status="skipped", task_id="", message="图片消息缺少 base64 数据")

    try:
        img_bytes = base64.b64decode(data.image_base64)
    except Exception as e:
        logger.error("Failed to decode image: %s", e)
        return WebhookResponse(status="error", task_id="", message=f"图片解码失败: {e}")

    # ── 3. Group binding check ────────────────────────────────────────
    binding_result = await db.execute(
        select(GroupBinding).where(GroupBinding.wx_group_id == group_id)
    )
    binding = binding_result.scalars().first()
    if binding is None:
        logger.warning("Subscription message from unbound group '%s', skipping", group_id)
        return WebhookResponse(
            status="skipped",
            task_id="",
            message=f"该群未绑定商户 (group: {group_id})",
        )

    # ── 4. Classify image → is it an order? ───────────────────────────
    async def _process_image_order() -> None:
        """Background task: OCR → classify → agent pipeline."""
        try:
            from app.services.ai_service import _classify_image, _call_llm_with_image
            from app.services.context_service import get_recent_chat

            # Get chat context for better classification
            chat_history = await get_recent_chat(db, group_id, user_id, limit=5)
            chat_context = None
            if chat_history:
                chat_context = "\n".join(
                    f"{m['role']}: {m['content']}" for m in chat_history[-5:]
                )

            # Classify: is this image an order?
            is_order, reason = await _classify_image(img_bytes, "image/jpeg", chat_context)
            logger.info("Image classification: is_order=%s reason=%s", is_order, reason)

            if not is_order:
                logger.info("Image is not an order, ignoring (group=%s user=%s)", group_id, user_id)
                return

            # Extract order text from image via vision LLM
            from app.services.context_service import get_order_habits, format_order_habits
            habits = await get_order_habits(db, group_id)
            habits_str = format_order_habits(habits)

            llm_result = await _call_llm_with_image(
                img_bytes,
                "image/jpeg",
                chat_context=chat_context,
                order_habits=habits_str if habits_str else None,
            )

            if not llm_result:
                logger.info("No result from image LLM, ignoring")
                return

            # Flatten date_groups into top-level items if needed
            all_items = list(llm_result.get("items") or [])
            date_groups = llm_result.get("date_groups") or []
            if not all_items and isinstance(date_groups, list):
                for g in date_groups:
                    store = g.get("store_name", "默认") or "默认"
                    for item in (g.get("items") or []):
                        item.setdefault("store_name", store)
                        all_items.append(item)

            if not all_items:
                logger.info("No items extracted from image, ignoring")
                return

            # Feed the parsed result through agent's create_order handler
            from app.services.agent_service import _handle_create_order
            from app.database import async_session_factory

            async with async_session_factory() as fresh_db:
                # Build args similar to what LLM function calling would produce
                items_for_agent = []
                for item in all_items:
                    items_for_agent.append({
                        "raw_name": item.get("raw_name", ""),
                        "quantity": item.get("quantity"),
                        "unit": item.get("unit"),
                        "note": item.get("note"),
                        "store_name": item.get("store_name", "默认") or "默认",
                    })

                agent_args = {
                    "items": items_for_agent,
                    "receive_date": llm_result.get("receive_date"),
                    "remark": llm_result.get("remark"),
                }

                reply = await _handle_create_order(
                    fresh_db, group_id, user_id, agent_args, content="[图片订单]"
                )

                # Save assistant message and notify WeChat
                from app.services.context_service import save_message as save_msg
                await save_msg(fresh_db, group_id, user_id, "assistant", reply)

                await notify_wechat_group(
                    session=group_id,
                    content=reply,
                    at=[user_id] if user_id and user_id != "unknown" else None,
                )

        except Exception:
            logger.exception("Failed to process image order for %s/%s", group_id, user_id)

    asyncio.create_task(_process_image_order())

    return WebhookResponse(
        status="accepted",
        task_id="",
        message="图片已接收，正在处理",
    )

