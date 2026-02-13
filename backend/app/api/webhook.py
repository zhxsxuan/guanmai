"""Webhook API endpoint for receiving WeChat messages."""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.merchant import GroupBinding
from app.models.order_task import OrderTask, TaskStatus
from app.schemas.webhook import WebhookMessage, WebhookResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook", tags=["Webhook"])


async def _process_message_async(task_id: str) -> None:
    """Placeholder for async AI parsing.

    In Phase 2, this will:
    1. If image → call OCR to extract text
    2. Call LLM to parse structured order items
    3. Update order_task with ai_result_json
    4. Update status to PENDING (ready for human review)
    """
    logger.info("TODO: async processing for task %s", task_id)


@router.post("/message", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def receive_message(
    data: WebhookMessage,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> WebhookResponse:
    """Receive a WeChat message via webhook.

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
        raw_text=data.content if data.message_type == "text" else "",
        raw_media_url=data.media_url if data.message_type == "image" else "",
        status=TaskStatus.PENDING,
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)

    task_id_str = str(task.id)
    logger.info("Created task %s for group %s (merchant %s)",
                task_id_str, data.group_id, binding.merchant_id)

    # ── 4. Async AI parsing (background task) ─────────────────────────
    background_tasks.add_task(_process_message_async, task_id_str)

    return WebhookResponse(
        status="accepted",
        task_id=task_id_str,
        message="消息已接收，正在处理",
    )
