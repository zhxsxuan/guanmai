"""Test endpoints for simulating WeChat text & image conversations locally."""

import asyncio
import logging
import mimetypes
import os
import uuid as uuid_mod
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user
from app.config import settings
from app.database import get_db
from app.models.merchant import GroupBinding, User
from app.models.order_task import OrderTask, TaskStatus
from app.services.agent_service import agent_handle_message
from app.services.context_service import get_recent_chat, save_message

router = APIRouter(prefix="/test-agent", tags=["Test Agent"])
logger = logging.getLogger(__name__)


class TestGroupOption(BaseModel):
    wx_group_id: str
    wx_group_name: str
    gm_customer_id: str | None = None
    gm_customer_name: str | None = None


class TestSendMessageRequest(BaseModel):
    group_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1, max_length=4000)


class TestSendMessageResponse(BaseModel):
    reply: str | None
    created_at: datetime


class TestSendImageResponse(BaseModel):
    task_id: str
    status: str
    message: str
    created_at: datetime


class TestChatMessage(BaseModel):
    role: str
    content: str


class TestTaskItem(BaseModel):
    id: str
    status: str
    created_at: datetime
    updated_at: datetime
    raw_text: str | None


@router.get("/groups", response_model=list[TestGroupOption])
async def list_groups(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TestGroupOption]:
    result = await db.execute(
        select(GroupBinding)
        .where(GroupBinding.merchant_id == current_user.merchant_id)
        .order_by(GroupBinding.created_at.desc())
    )
    bindings = result.scalars().all()
    return [
        TestGroupOption(
            wx_group_id=b.wx_group_id,
            wx_group_name=b.wx_group_name,
            gm_customer_id=b.gm_customer_id,
            gm_customer_name=b.gm_customer_name,
        )
        for b in bindings
    ]


@router.get("/chat", response_model=list[TestChatMessage])
async def get_chat(
    group_id: str = Query(..., min_length=1),
    user_id: str = Query(..., min_length=1),
    limit: int = Query(30, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TestChatMessage]:
    binding_result = await db.execute(
        select(GroupBinding).where(
            and_(
                GroupBinding.merchant_id == current_user.merchant_id,
                GroupBinding.wx_group_id == group_id,
            )
        )
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group is not bound for current merchant.",
        )

    history = await get_recent_chat(db, group_id, user_id, limit=limit, merchant_id=current_user.merchant_id)
    return [TestChatMessage(role=m["role"], content=m["content"]) for m in history]


@router.get("/tasks", response_model=list[TestTaskItem])
async def get_tasks(
    group_id: str = Query(..., min_length=1),
    user_id: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TestTaskItem]:
    binding_result = await db.execute(
        select(GroupBinding).where(
            and_(
                GroupBinding.merchant_id == current_user.merchant_id,
                GroupBinding.wx_group_id == group_id,
            )
        )
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group is not bound for current merchant.",
        )

    result = await db.execute(
        select(OrderTask)
        .where(
            and_(
                OrderTask.merchant_id == current_user.merchant_id,
                OrderTask.group_id == group_id,
                OrderTask.user_id == user_id,
            )
        )
        .order_by(OrderTask.created_at.desc())
        .limit(limit)
    )
    rows = result.scalars().all()
    return [
        TestTaskItem(
            id=str(t.id),
            status=t.status.value,
            created_at=t.created_at,
            updated_at=t.updated_at,
            raw_text=t.raw_text,
        )
        for t in rows
    ]


@router.post("/send", response_model=TestSendMessageResponse)
async def send_message(
    data: TestSendMessageRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TestSendMessageResponse:
    group_id = data.group_id.strip()
    user_id = data.user_id.strip()
    content = data.content.strip()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty.",
        )

    binding_result = await db.execute(
        select(GroupBinding).where(
            and_(
                GroupBinding.merchant_id == current_user.merchant_id,
                GroupBinding.wx_group_id == group_id,
            )
        )
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group is not bound for current merchant.",
        )

    await save_message(db, group_id, user_id, "user", content, merchant_id=binding.merchant_id)
    reply = await agent_handle_message(db, group_id, user_id, content, merchant_id=binding.merchant_id)
    return TestSendMessageResponse(reply=reply, created_at=datetime.now(timezone.utc))


@router.post("/send-image", response_model=TestSendImageResponse)
async def send_image(
    image: UploadFile = File(...),
    group_id: str = Form(...),
    user_id: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TestSendImageResponse:
    """Upload image for order parsing. Returns immediately, processes in background."""
    group_id = group_id.strip()
    user_id = user_id.strip()
    if not group_id or not user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="group_id and user_id are required.",
        )

    # Validate group binding
    binding_result = await db.execute(
        select(GroupBinding).where(
            and_(
                GroupBinding.merchant_id == current_user.merchant_id,
                GroupBinding.wx_group_id == group_id,
            )
        )
    )
    binding = binding_result.scalar_one_or_none()
    if binding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group is not bound for current merchant.",
        )

    # Read and save the image
    img_bytes = await image.read()
    if not img_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty image file.",
        )

    img_dir = os.path.join(os.path.dirname(__file__), "..", "..", "static", "images")
    os.makedirs(img_dir, exist_ok=True)

    ext = os.path.splitext(image.filename or "image.jpg")[1] or ".jpg"
    event_uuid = uuid_mod.uuid4()
    img_filename = f"{event_uuid}{ext}"
    img_path = os.path.join(img_dir, img_filename)

    with open(img_path, "wb") as f:
        f.write(img_bytes)

    media_url = f"/static/images/{img_filename}"

    # Create PENDING task for instant feedback
    task = OrderTask(
        source_event_id=event_uuid,
        merchant_id=binding.merchant_id,
        group_id=group_id,
        user_id=user_id,
        message_type="image",
        raw_text="",
        raw_media_url=media_url,
        status=TaskStatus.PENDING,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    task_id_str = str(task.id)

    # Save immediate feedback
    await save_message(db, group_id, user_id, "user", "[图片消息]", merchant_id=binding.merchant_id)
    await save_message(db, group_id, user_id, "assistant", "已收到图片，正在识别中...", merchant_id=binding.merchant_id)

    # Fire background processing
    asyncio.create_task(
        _process_image_task(
            task_id_str, img_bytes, media_url,
            group_id, user_id, binding.merchant_id,
            binding.gm_customer_id, binding.salemenu_ids, binding.store_mappings,
        )
    )

    return TestSendImageResponse(
        task_id=task_id_str,
        status="processing",
        message="已收到图片，正在识别中...",
        created_at=datetime.now(timezone.utc),
    )


async def _process_image_task(
    task_id: str,
    img_bytes: bytes,
    media_url: str,
    group_id: str,
    user_id: str,
    merchant_id: uuid_mod.UUID,
    customer_id: str | None,
    salemenu_ids: list[str] | None,
    store_mappings: dict[str, str] | None,
) -> None:
    """Background: classify → Vision LLM extract → SKU match → update task to REVIEWING."""
    from app.services.ai_service import _classify_image, _call_llm_with_image, match_and_rerank_items
    from app.services.context_service import build_context, save_message as _save

    _engine = create_async_engine(settings.database_url, echo=False)
    _sf = async_sessionmaker(_engine, expire_on_commit=False)

    mime, _ = mimetypes.guess_type(media_url)
    media_type = mime or "image/jpeg"

    async with _sf() as db:
        try:
            task = await db.get(OrderTask, uuid_mod.UUID(task_id))
            if task is None:
                return

            chat_ctx, habits, _gm_history = await build_context(db, group_id, user_id, merchant_id=merchant_id)

            # 1. Classify
            is_order, reason = await _classify_image(img_bytes, media_type, chat_context=chat_ctx)
            if not is_order:
                await db.delete(task)
                await db.commit()
                await _save(db, group_id, user_id, "assistant", "图片不是订单内容，已忽略。", merchant_id=merchant_id)
                return

            # 2. Vision LLM extract (preserves table structure)
            llm_result = await _call_llm_with_image(
                img_bytes, media_type, chat_context=chat_ctx, order_habits=habits,
            )

            # 3. Normalize
            raw_dg = llm_result.get("date_groups") or []
            raw_st = llm_result.get("stores") or []
            raw_items = llm_result.get("items", [])
            g_date = llm_result.get("receive_date")

            all_items: list[dict] = []
            g_meta: list[tuple[int, int, dict]] = []

            def _norm(raw: list[dict]) -> list[dict]:
                return [{
                    "raw_name": i.get("raw_name", ""), "quantity": i.get("quantity"),
                    "unit": i.get("unit"), "store_name": i.get("store_name", "默认") or "默认",
                    "receive_date": i.get("receive_date"), "suggest_sku_id": None,
                    "suggest_sku_name": None, "confidence": 0.0, "note": i.get("note"),
                } for i in raw]

            if isinstance(raw_dg, list) and raw_dg:
                for g in raw_dg:
                    items = _norm(g.get("items", []))
                    start = len(all_items)
                    all_items.extend(items)
                    g_meta.append((start, len(items), {
                        "receive_date": str(g.get("receive_date", "")).strip() or g_date,
                        "store_name": str(g.get("store_name", "默认")).strip() or "默认",
                    }))
            elif isinstance(raw_st, list) and raw_st:
                for s in raw_st:
                    items = _norm(s.get("items", []))
                    start = len(all_items)
                    all_items.extend(items)
                    g_meta.append((start, len(items), {
                        "receive_date": g_date,
                        "store_name": str(s.get("store_name", "默认")).strip() or "默认",
                    }))
            else:
                all_items = _norm(raw_items)
                g_meta.append((0, len(all_items), {"receive_date": g_date, "store_name": "默认"}))

            if not all_items:
                await db.delete(task)
                await db.commit()
                await _save(db, group_id, user_id, "assistant", "未能从图片中识别到商品信息。", merchant_id=merchant_id)
                return

            # 4. SKU matching
            all_items = await match_and_rerank_items(
                db, all_items, customer_id=customer_id, salemenu_ids=salemenu_ids,
            )

            # 5. Build date_groups with store validation
            valid_stores = set(store_mappings.keys()) if store_mappings else set()
            unknown_stores: list[str] = []
            date_groups: list[dict] = []

            for start, count, info in g_meta:
                chunk = all_items[start:start + count]
                sn = info["store_name"]
                unmatched = False
                if sn != "默认":
                    if not valid_stores or sn not in valid_stores:
                        unmatched = True
                        if sn not in unknown_stores:
                            unknown_stores.append(sn)
                date_groups.append({
                    "receive_date": info["receive_date"], "store_name": sn,
                    "items": chunk, "unmatched_store": unmatched or None,
                })

            # 6. Update task to REVIEWING
            task.ai_result_json = {
                "items": all_items, "date_groups": date_groups, "receive_date": g_date,
            }
            task.status = TaskStatus.PENDING
            await db.commit()

            reply = "图片订单识别完成，请在审核平台查看"
            if unknown_stores:
                reply += "\n⚠️ 以下门店未在系统中找到：" + "、".join(unknown_stores)
            await _save(db, group_id, user_id, "assistant", reply, merchant_id=merchant_id)
            logger.info("Image task %s done: %d items, %d groups", task_id, len(all_items), len(date_groups))

        except Exception:
            logger.exception("Image processing failed for task %s", task_id)
            try:
                task = await db.get(OrderTask, uuid_mod.UUID(task_id))
                if task:
                    task.status = TaskStatus.FAILED
                    task.error_message = "图片解析失败"
                    await db.commit()
                await _save(db, group_id, user_id, "assistant", "图片解析遇到问题，请重新发送。", merchant_id=merchant_id)
            except Exception:
                pass
