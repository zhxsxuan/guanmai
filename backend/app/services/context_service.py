"""Context service: chat history + order habit mining for LLM context injection."""

import logging
from datetime import datetime, timedelta, timezone
from collections import Counter

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_message import ChatMessage
from app.models.order_task import OrderTask, TaskStatus

logger = logging.getLogger(__name__)


# ── Save messages ─────────────────────────────────────────────────────

async def save_message(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    role: str,
    content: str,
    merchant_id=None,
) -> None:
    """Save a chat message (user or assistant) to history."""
    msg = ChatMessage(
        merchant_id=merchant_id,
        group_id=group_id,
        user_id=user_id,
        role=role,
        content=content,
    )
    db.add(msg)
    await db.commit()


# ── Build LLM context ────────────────────────────────────────────────

async def get_recent_chat(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    limit: int = 20,
    merchant_id=None,
) -> list[dict]:
    """Get recent chat messages for a user in a group.

    Returns list of {"role": "user"|"assistant", "content": "..."}.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    filters = [
        ChatMessage.group_id == group_id,
        ChatMessage.user_id == user_id,
        ChatMessage.created_at >= cutoff,
    ]
    if merchant_id is not None:
        filters.append(ChatMessage.merchant_id == merchant_id)
    result = await db.execute(
        select(ChatMessage)
        .where(and_(*filters))
        .order_by(ChatMessage.created_at.desc())
        .limit(limit)
    )
    rows = result.scalars().all()
    # Reverse to chronological order
    return [{"role": r.role, "content": r.content} for r in reversed(rows)]


async def get_order_habits(
    db: AsyncSession,
    group_id: str,
    days: int = 30,
    top_n: int = 50,
) -> list[dict]:
    """Mine historical orders to build raw_name → sku_name preference mappings.

    Returns list of {"raw_name": "蚝油", "sku_name": "海天蚝油", "count": 5}
    sorted by count descending.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        select(OrderTask)
        .where(
            and_(
                OrderTask.group_id == group_id,
                OrderTask.status.in_([
                    TaskStatus.DONE,
                    TaskStatus.PENDING,
                ]),
                OrderTask.created_at >= cutoff,
            )
        )
        .order_by(OrderTask.created_at.desc())
        .limit(200)
    )
    tasks = result.scalars().all()

    # Count raw_name → sku_name mappings
    mapping_counter: Counter[tuple[str, str]] = Counter()
    for task in tasks:
        # Prefer human-corrected results over AI results
        items_source = task.human_result_json or task.ai_result_json
        if not items_source or not isinstance(items_source, dict):
            continue
        items = items_source.get("items", [])
        if not isinstance(items, list):
            continue
        for item in items:
            raw_name = (item.get("raw_name") or "").strip()
            sku_name = (item.get("suggest_sku_name") or "").strip()
            if raw_name and sku_name and raw_name != sku_name:
                mapping_counter[(raw_name, sku_name)] += 1

    # Sort by frequency and return top N
    habits = []
    for (raw_name, sku_name), count in mapping_counter.most_common(top_n):
        habits.append({
            "raw_name": raw_name,
            "sku_name": sku_name,
            "count": count,
        })
    return habits


def format_chat_history(messages: list[dict]) -> str:
    """Format chat history into readable text for the LLM."""
    if not messages:
        return ""
    lines = []
    for msg in messages:
        role = "用户" if msg["role"] == "user" else "助手"
        lines.append(f"{role}: {msg['content']}")
    return "\n".join(lines)


def format_order_habits(habits: list[dict]) -> str:
    """Format order habits into text for the LLM."""
    if not habits:
        return ""
    lines = []
    for h in habits:
        lines.append(f"  {h['raw_name']} → {h['sku_name']} (下过{h['count']}次)")
    return "\n".join(lines)


# ── Guanmai order history (on-demand + Redis cache) ──────────────────

async def get_gm_order_history(
    gm_client,
    customer_id: str | None = None,
    days: int = 30,
) -> list[dict]:
    """Fetch recent orders from Guanmai API with Redis caching.

    Cache key: gm_orders:{customer_id or 'all'}
    Cache TTL: 2 hours
    """
    import json as _json

    cache_key = f"gm_orders:{customer_id or 'all'}"

    # Try Redis cache first
    try:
        import redis.asyncio as aioredis
        from app.config import settings

        r = aioredis.from_url(settings.redis_url, decode_responses=True)
        cached = await r.get(cache_key)
        if cached:
            logger.info("Cache hit for %s", cache_key)
            await r.aclose()
            return _json.loads(cached)
        await r.aclose()
    except Exception as e:
        logger.warning("Redis cache read failed: %s", e)

    # Fetch from Guanmai API
    orders = await gm_client.get_customer_recent_orders(
        customer_id=customer_id,
        days=days,
    )

    # Store in Redis cache
    if orders:
        try:
            import redis.asyncio as aioredis
            from app.config import settings

            r = aioredis.from_url(settings.redis_url, decode_responses=True)
            await r.setex(cache_key, 7200, _json.dumps(orders, ensure_ascii=False))
            await r.aclose()
            logger.info("Cached %d orders for %s", len(orders), cache_key)
        except Exception as e:
            logger.warning("Redis cache write failed: %s", e)

    return orders


def format_gm_order_history(orders: list[dict]) -> str:
    """Format Guanmai order history into LLM-readable text."""
    if not orders:
        return ""
    lines = []
    for order in orders[:30]:  # Limit to 30 most recent
        date = order.get("receive_date", "")
        customer = order.get("customer_name", "")
        total = order.get("total_price")
        remark = order.get("remark", "")

        parts = []
        if date:
            parts.append(date)
        if customer:
            parts.append(customer)
        if total:
            try:
                parts.append(f"¥{float(total):.0f}")
            except (ValueError, TypeError):
                pass
        header = " | ".join(parts)
        if remark:
            lines.append(f"  [{header}] 备注: {remark[:50]}")
        else:
            lines.append(f"  [{header}]")
    return "\n".join(lines)


# ── Build full context ───────────────────────────────────────────────

async def build_context(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    gm_client=None,
    customer_id: str | None = None,
    merchant_id=None,
) -> tuple[str | None, str | None, str | None]:
    """Build full context for LLM injection.

    Returns (chat_context_str, order_habits_str, gm_history_str).
    Any may be None if no data is available.
    """
    chat_history = await get_recent_chat(db, group_id, user_id, merchant_id=merchant_id)
    chat_str = format_chat_history(chat_history) or None

    habits = await get_order_habits(db, group_id)
    habits_str = format_order_habits(habits) or None

    # Fetch Guanmai order history (on-demand)
    gm_history_str = None
    if gm_client:
        try:
            gm_orders = await get_gm_order_history(
                gm_client, customer_id=customer_id, days=30,
            )
            gm_history_str = format_gm_order_history(gm_orders) or None
        except Exception as e:
            logger.warning("Failed to fetch GM order history: %s", e)

    if chat_str:
        logger.info("Built context: %d chat messages for %s/%s", len(chat_history), group_id, user_id)
    if habits_str:
        logger.info("Built context: %d order habits for group %s", len(habits), group_id)
    if gm_history_str:
        logger.info("Built context: GM order history for customer %s", customer_id or "all")

    return chat_str, habits_str, gm_history_str


# ── Active order queries ──────────────────────────────────────────────

async def get_active_order(
    db: AsyncSession,
    group_id: str,
    user_id: str,
) -> OrderTask | None:
    """Get the most recent REVIEWING order for a user in a group.

    Only REVIEWING orders are considered "active" (modifiable).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    result = await db.execute(
        select(OrderTask)
        .where(
            and_(
                OrderTask.group_id == group_id,
                OrderTask.user_id == user_id,
                OrderTask.status == TaskStatus.PENDING,
                OrderTask.created_at >= cutoff,
            )
        )
        .order_by(OrderTask.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def format_active_order(task: OrderTask) -> str:
    """Format an active order's items into readable text for the LLM system prompt."""
    items_source = task.human_result_json or task.ai_result_json
    if not items_source or not isinstance(items_source, dict):
        return "（订单内容为空）"
    items = items_source.get("items", [])
    if not items:
        return "（订单内容为空）"
    lines = []
    
    date_groups = items_source.get("date_groups", [])
    if date_groups and isinstance(date_groups, list) and len(date_groups) > 0:
        for g in date_groups:
            if not isinstance(g, dict): continue
            rd = g.get("receive_date") or "未定日期"
            sn = g.get("store_name") or "默认门店"
            unmatched = g.get("unmatched_store", False)

            if sn != "默认门店":
                s_name = f"🏪 {sn}"
                if unmatched:
                    s_name = f"<font color=\"warning\">{s_name} (⚠️ 未匹配门店)</font>"
            else:
                s_name = sn
                
            lines.append(f"📦 [{rd} | {s_name}]")
            for item in g.get("items", []):
                raw = item.get("raw_name", "?")
                qty = item.get("quantity", "?")
                unit = item.get("unit") or ""
                sku_name = item.get("suggest_sku_name") or "未匹配"
                lines.append(f"  {raw} {qty}{unit} → {sku_name}")
        return "\n".join(lines).strip()

    # Fallback to loose items
    for item in items:
        raw = item.get("raw_name", "?")
        qty = item.get("quantity", "?")
        unit = item.get("unit") or ""
        sku_name = item.get("suggest_sku_name") or "未匹配"
        lines.append(f"  {raw} {qty}{unit} → {sku_name}")
    return "\n".join(lines)
