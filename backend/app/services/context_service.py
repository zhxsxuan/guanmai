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
) -> None:
    """Save a chat message (user or assistant) to history."""
    msg = ChatMessage(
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
) -> list[dict]:
    """Get recent chat messages for a user in a group.

    Returns list of {"role": "user"|"assistant", "content": "..."}.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    result = await db.execute(
        select(ChatMessage)
        .where(
            and_(
                ChatMessage.group_id == group_id,
                ChatMessage.user_id == user_id,
                ChatMessage.created_at >= cutoff,
            )
        )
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
                    TaskStatus.SUBMITTED,
                    TaskStatus.REVIEWING,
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


async def build_context(
    db: AsyncSession,
    group_id: str,
    user_id: str,
) -> tuple[str | None, str | None]:
    """Build full context for LLM injection.

    Returns (chat_context_str, order_habits_str).
    Either may be None if no data is available.
    """
    chat_history = await get_recent_chat(db, group_id, user_id)
    chat_str = format_chat_history(chat_history) or None

    habits = await get_order_habits(db, group_id)
    habits_str = format_order_habits(habits) or None

    if chat_str:
        logger.info("Built context: %d chat messages for %s/%s", len(chat_history), group_id, user_id)
    if habits_str:
        logger.info("Built context: %d order habits for group %s", len(habits), group_id)

    return chat_str, habits_str
