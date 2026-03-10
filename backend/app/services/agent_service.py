"""Agent service: simplified LLM function calling for order management.

Flow:
1. Build chat + order context.
2. Let LLM choose a tool call (create / modify / delete / add).
3. Execute tool handlers.
4. create_order → directly creates REVIEWING task.
5. modify/delete/add → operate on existing REVIEWING tasks.

No draft sessions, no confirm/cancel/query tools, no debounce.
"""

import copy
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.merchant import GroupBinding
from app.models.order_task import OrderTask, TaskStatus

logger = logging.getLogger(__name__)


# ── Utility functions ─────────────────────────────────────────────────


def _is_likely_order_text(content: str) -> bool:
    """Check if the raw text has basic order characteristics."""
    if not content: return False
    
    # If it's just a number or very short gibberish without keywords, ignore it
    s = content.strip()
    if s.isdigit() and len(s) < 4:
        return False
        
    keywords = ["买", "来", "订", "加", "斤", "个", "箱", "件", "份", "把", "把", "只", "包", "克", "两", "吨", "车", "菜", "肉", "单"]
    if any(kw in s for kw in keywords): 
        return True
        
    # If it has digits AND is long enough to be an item name like "土豆 1"
    if any(c.isdigit() for c in s) and len(s) > 2: 
        return True
        
    return False


def _rebuild_date_groups(ai_result: dict[str, Any]) -> None:
    """Keep date_groups in sync after item edits."""
    items = ai_result.get("items", [])
    if not isinstance(items, list):
        ai_result["date_groups"] = []
        return

    existing_groups = ai_result.get("date_groups", [])
    date_by_store: dict[str, str | None] = {}
    if isinstance(existing_groups, list):
        for g in existing_groups:
            if not isinstance(g, dict):
                continue
            store = (g.get("store_name") or "默认").strip() or "默认"
            date_by_store[store] = g.get("receive_date")

    default_date = ai_result.get("receive_date")
    groups: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        store = (item.get("store_name") or "默认").strip() or "默认"
        item_date = item.get("receive_date") or date_by_store.get(store) or default_date

        group_key = f"{item_date}_{store}"
        if group_key not in groups:
            groups[group_key] = {
                "receive_date": item_date,
                "store_name": store,
                "items": [],
            }
        groups[group_key]["items"].append(item)

    ai_result["date_groups"] = list(groups.values())


def _format_items(items_data: dict[str, Any] | None) -> str:
    """Format item list for display."""
    if not items_data:
        return "(空)"
    items = items_data.get("items", [])
    if not isinstance(items, list) or not items:
        return "(空)"

    date_groups = items_data.get("date_groups", [])
    if isinstance(date_groups, list) and date_groups:
        parts: list[str] = []
        for group in date_groups:
            if not isinstance(group, dict):
                continue
            store = group.get("store_name", "默认")
            date = group.get("receive_date") or "未指定"
            group_items = group.get("items", [])
            header = f"📦 {store}"
            if date != "未指定":
                header += f" 📅 {date}"
            lines = [header]
            for item in group_items:
                raw = item.get("raw_name", "?")
                qty = item.get("quantity", "?")
                unit = item.get("unit", "")
                sku = item.get("suggest_sku_name")
                note = item.get("note", "")
                line = f"  {raw} {qty}{unit}"
                if sku:
                    line += f" → {sku}"
                if note:
                    line += f" ({note})"
                lines.append(line)
            parts.append("\n".join(lines))
        return "\n".join(parts)

    # Flat item list (no date groups)
    lines: list[str] = []
    for item in items:
        raw = item.get("raw_name", "?")
        qty = item.get("quantity", "?")
        unit = item.get("unit", "")
        sku = item.get("suggest_sku_name")
        note = item.get("note", "")
        line = f"  {raw} {qty}{unit}"
        if sku:
            line += f" → {sku}"
        if note:
            line += f" ({note})"
        lines.append(line)
    return "\n".join(lines)


def _find_item_index(items: list[dict[str, Any]], item_name: str) -> int | None:
    """Find item by name (case-insensitive, partial match)."""
    name = item_name.strip().lower()
    if not name:
        return None
    for i, item in enumerate(items):
        raw = (item.get("raw_name") or "").strip().lower()
        sku = (item.get("suggest_sku_name") or "").strip().lower()
        if raw == name or sku == name:
            return i
    for i, item in enumerate(items):
        raw = (item.get("raw_name") or "").strip().lower()
        sku = (item.get("suggest_sku_name") or "").strip().lower()
        if name in raw or name in sku or raw in name or sku in name:
            return i
    return None


def _extract_modify_changes(args: dict[str, Any]) -> list[dict[str, Any]]:
    """Accept both single-change and batch-change payloads."""
    changes = args.get("changes")
    if isinstance(changes, list) and changes:
        return changes
    item_name = args.get("item_name")
    if item_name:
        return [args]
    return []


def _extract_delete_targets(args: dict[str, Any]) -> list[str]:
    """Accept both single-target and batch-target payloads."""
    names = args.get("item_names")
    if isinstance(names, list) and names:
        return [str(n).strip() for n in names if str(n).strip()]
    single = args.get("item_name")
    if single and str(single).strip():
        return [str(single).strip()]
    return []


def _apply_modifications(
    items: list[dict[str, Any]],
    changes: list[dict[str, Any]],
) -> tuple[list[str], list[str], list[str]]:
    """Apply quantity/unit changes in-place.

    Returns: (applied summaries, missing names, skipped names)
    """
    applied: list[str] = []
    missing: list[str] = []
    skipped: list[str] = []

    for change in changes:
        name = str(change.get("item_name") or "").strip()
        if not name:
            continue

        idx = _find_item_index(items, name)
        if idx is None:
            missing.append(name)
            continue

        has_new_qty = change.get("new_quantity") is not None
        has_new_unit = bool(change.get("new_unit"))
        has_new_date = bool(change.get("receive_date"))
        has_new_store = bool(change.get("store_name"))
        if not has_new_qty and not has_new_unit and not has_new_date and not has_new_store:
            skipped.append(name)
            continue

        old_item = items[idx]
        old_qty = old_item.get("quantity", "?")
        old_unit = old_item.get("unit", "")

        if has_new_qty:
            items[idx]["quantity"] = change.get("new_quantity")
        if has_new_unit:
            items[idx]["unit"] = change.get("new_unit")
        if has_new_date:
            items[idx]["receive_date"] = change.get("receive_date")
        if has_new_store:
            items[idx]["store_name"] = change.get("store_name")

        new_qty = items[idx].get("quantity", "?")
        new_unit = items[idx].get("unit", "")
        new_date = change.get("receive_date", "") if has_new_date else ""
        new_store = items[idx].get("store_name", "默认")

        date_str = f" 📅{new_date}" if new_date else ""
        store_str = f" 📦{new_store}" if has_new_store else ""

        applied.append(
            f"{old_item.get('raw_name', name)}: {old_qty}{old_unit} -> {new_qty}{new_unit}{store_str}{date_str}"
        )

    return applied, missing, skipped


def _apply_deletions(
    items: list[dict[str, Any]],
    targets: list[str],
) -> tuple[list[str], list[str]]:
    """Delete target items in-place.

    Returns: (removed summaries, missing names)
    """
    removed: list[str] = []
    missing: list[str] = []

    for name in targets:
        idx = _find_item_index(items, name)
        if idx is None:
            missing.append(name)
            continue

        row = items.pop(idx)
        raw = row.get("raw_name", name)
        qty = row.get("quantity", "?")
        unit = row.get("unit", "")
        removed.append(f"{raw} {qty}{unit}")

    return removed, missing


def _validate_tool_call(func_name: str, content: str) -> bool:
    """Hard safety gate: reject tool calls that don't match the user's words."""
    s = (content or "").strip().lower()

    if func_name == "cancel_order":
        cancel_words = ("取消", "不要了", "算了", "不下了", "撤销", "不订了", "全部取消")
        return any(w in s for w in cancel_words)

    if func_name in ("create_order", "add_order_items"):
        # Reject if message is clearly just a greeting/irrelevant
        # (very short, no product-like content)
        greetings = (
            "你好", "hello", "hi", "嗨", "早上好", "下午好", "晚上好",
            "在吗", "在不在", "谢谢", "好的", "嗯", "ok", "哦",
            "收到", "知道了", "明白", "了解",
        )
        if s in greetings:
            return False
        # Must contain at least some substance (more than 2 chars)
        # to be considered a real order
        if len(s) <= 2 and not any(c.isdigit() for c in s):
            return False

    return True


# ── Tool definitions ─────────────────────────────────────────────────

AGENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "create_order",
            "description": "用户发送新订单（商品名+数量）时使用。直接创建待审核订单。",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "raw_name": {"type": "string"},
                                "quantity": {"type": "number"},
                                "unit": {"type": "string"},
                                "note": {"type": "string"},
                                "store_name": {"type": "string"},
                            },
                            "required": ["raw_name"],
                        },
                    },
                    "receive_date": {
                        "type": "string",
                        "description": "期望的收货日期，必须严格输出为 YYYY-MM-DD 格式。请必须根据系统提示的【当前现实时间】进行相对日期向后推算，例如遇到'周五'或'明天'，需要计算出具体的年月日。如果没有提到具体日期，填 null。",
                    },
                    "remark": {"type": "string"},
                },
                "required": ["items"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "modify_order_item",
            "description": "修改已有订单中商品的数量/单位/日期/门店。支持单条或批量修改。",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string"},
                    "new_quantity": {"type": "number"},
                    "new_unit": {"type": "string"},
                    "changes": {
                        "type": "array",
                        "description": "批量修改；每项包含 item_name + 变化项。",
                        "items": {
                            "type": "object",
                            "properties": {
                                "item_name": {"type": "string"},
                                "new_quantity": {"type": "number"},
                                "new_unit": {"type": "string"},
                                "store_name": {"type": "string"},
                                "receive_date": {
                                    "type": "string",
                                    "description": "YYYY-MM-DD 格式。",
                                },
                            },
                            "required": ["item_name"],
                        },
                    },
                    "receive_date": {
                        "type": "string",
                        "description": "修改指定商品的收货日期，YYYY-MM-DD 格式。",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_order_item",
            "description": "从已有订单中删除商品。支持单个或批量删除。",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_name": {"type": "string"},
                    "item_names": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_order_items",
            "description": "向已有订单追加商品。",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "raw_name": {"type": "string"},
                                "quantity": {"type": "number"},
                                "unit": {"type": "string"},
                                "note": {"type": "string"},
                                "store_name": {"type": "string"},
                            },
                            "required": ["raw_name"],
                        },
                    },
                    "receive_date": {
                        "type": "string",
                        "description": "追加商品的收货日期，YYYY-MM-DD 格式。",
                    },
                },
                "required": ["items"],
            },
        },
    },
]

AGENT_SYSTEM_PROMPT = """你是餐饮供应链下单助手。

你可以调用以下工具：
- create_order：用户发送新订单时使用
- modify_order_item：修改已有订单中的商品
- delete_order_item：从已有订单中删除商品
- add_order_items：向已有订单追加商品

## 最重要的规则（优先级最高）：

**你必须且只能处理【最后一条 user 消息】中的内容。**

- 只从最后一条 user 消息中提取商品、门店、日期等信息。
- 聊天历史中出现的商品列表、订单信息，**即使非常详细**，也绝对不能被提取到 tool_calls 中。
- 聊天历史**仅用于理解指代关系**（如"和上次一样"、"那个改成5斤"中"那个"指什么）。

### 已处理订单识别规则：
如果聊天历史中某条 user 消息后面跟着 bot 的"已收到"/"已处理"/"识别完成"等回复，说明**该订单已经被处理过了**。你绝对不能重复处理。

### 举例说明（错误 vs 正确）：
❌ 错误：历史中有"菜心6斤、洋葱8斤"的订单（bot已回复"已收到"），新消息是"大米4斤"，但你输出了菜心+洋葱+大米 → 这是错的！
✅ 正确：只输出"大米4斤" → 因为这才是当前消息的内容。

以下类型的消息，无论聊天历史中有什么内容，都绝对不要调用任何工具，也不要回复任何文字，直接返回空内容：
- 问候/打招呼：你好、hi、早上好、在吗
- 闲聊：今天天气很好、周末去哪玩
- 确认/回复：好的、收到、嗯、ok、确认、明白
- 问题/知识：什么是XXX、帮我算一下
- 与采购/订货/商品完全无关的一切消息

## 工具使用规则：

1. 用户**在当前消息中**发送了具体的商品名称+数量时，使用 create_order。
2. 用户明确说"改成/修改/改为"并提到具体商品时，使用 modify_order_item。
3. 用户明确说"不要了/删掉"并指出具体商品时，使用 delete_order_item。
4. 用户明确说"再加/追加"并指出具体商品时，使用 add_order_items。
5. 已有订单时，根据当前消息判断是新建（create_order）还是追加/修改已有订单。
6. 同一条消息包含多步操作时，输出多个 tool_calls。
7. 日期推算：根据前方【当前现实时间】推算收货日期（YYYY-MM-DD）。不确定则填 null。

## 门店名（store_name）判断原则：

- 只有当用户**在当前消息的下单语境中**提到了一个门店/分店/收货地点时，才提取 store_name。
- 判断标准：这个词是否是作为"给哪个门店下单"或"送到哪里"的意图在使用？
  - ✅ "给杭州店下2斤土豆" → store_name = "杭州店"
  - ✅ "总店要3斤白菜" → store_name = "总店"
  - ❌ 历史中有人随口说了"杭州"，后来下单"买1斤栗子" → store_name = "默认"（"杭州"不是在下单语境中提到的）
  - ❌ 历史中已处理订单的门店名 → 不要沿用到新订单
- 如果当前消息没提到门店，但用户之前在**当前这轮下单对话中**指定过门店（如"给A店下单：白菜2斤"），后续追加商品可以沿用该门店。
- 如果无法确定，填 "默认"。

## 聊天历史使用原则：

聊天历史用于**理解上下文**，但要区分三种情况：
1. **当前下单对话的上下文**（可以参考）：理解"和上次一样"、"那个改成5斤"中"那个"指什么。
2. **已处理完成的历史订单**（不应参考其商品内容）：bot已回复"已收到"的订单，其中的商品列表绝不能被重新提取。
3. **无关闲聊的内容**（不应参考）：与下单无关的消息中出现的地名、数字、人名等，不要用于构建订单参数。

关键判断：这条历史消息**是否属于一个正在进行的下单对话**？如果是已处理完毕的订单或闲聊/无关消息，其中的任何词汇都不应影响订单参数。
"""


# ── Main entry point ─────────────────────────────────────────────────


async def agent_handle_message(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    content: str,
    merchant_id=None,
) -> str | None:
    """Handle one user message via LLM function calling.

    Returns a reply string, or None if the message is irrelevant.
    """
    from app.services.ai_service import classify_intent, IntentResult
    
    # 1. Fast rejection using intent classifier
    intent, reason = await classify_intent(content=content)
    if intent == IntentResult.NOT_ORDER:
        logger.info("Message classified as NOT_ORDER (%s), ignoring: %s", reason, content[:60])
        return None

    from app.services.context_service import (
        format_active_order,
        format_order_habits,
        get_active_order,
        get_order_habits,
        get_recent_chat,
        save_message,
    )

    chat_history = await get_recent_chat(db, group_id, user_id, limit=15, merchant_id=merchant_id)
    prior_msgs = chat_history[:-1] if chat_history else []

    habits = await get_order_habits(db, group_id)
    habits_str = format_order_habits(habits)

    active_order = await get_active_order(db, group_id, user_id)

    # Build calendar for date reasoning
    now_cn = datetime.now(timezone(timedelta(hours=8)))
    weekday_map = {0: "一", 1: "二", 2: "三", 3: "四", 4: "五", 5: "六", 6: "日"}

    calendar_lines = []
    for i in range(8):
        future_date = now_cn + timedelta(days=i)
        wday = weekday_map[future_date.weekday()]
        label = ""
        if i == 0:
            label = " (今天)"
        elif i == 1:
            label = " (明天)"
        elif i == 2:
            label = " (后天)"
        calendar_lines.append(f"{future_date.strftime('%Y-%m-%d')} 星期{wday}{label}")
    calendar_str = "\n".join(calendar_lines)

    sys_prompt = f"# 当前现实时间与未来一周日历（用于严格日期推算）：\n{calendar_str}\n\n" + AGENT_SYSTEM_PROMPT
    if active_order:
        sys_prompt += f"\n\n# 当前待审核订单\n{format_active_order(active_order)}"
    else:
        sys_prompt += "\n\n# 当前没有待审核订单"

    if habits_str:
        sys_prompt += f"\n\n# 历史下单习惯\n{habits_str}"

    # Inject custom prompt from PromptTemplate if one exists for this group
    try:
        from app.models.prompt_template import PromptTemplate, PromptType
        binding_result = await db.execute(
            select(GroupBinding).where(
                and_(GroupBinding.wx_group_id == group_id,
                     GroupBinding.merchant_id == merchant_id) if merchant_id
                else GroupBinding.wx_group_id == group_id
            )
        )
        binding = binding_result.scalar_one_or_none()
        if binding:
            tpl_result = await db.execute(
                select(PromptTemplate).where(
                    PromptTemplate.group_binding_id == binding.id,
                    PromptTemplate.prompt_type == PromptType.AGENT,
                    PromptTemplate.is_active.is_(True),
                )
            )
            tpl = tpl_result.scalar_one_or_none()
            if tpl and tpl.content.strip():
                sys_prompt += f"\n\n# 客户专属补充规则\n{tpl.content}"
    except Exception:
        try:
            await db.rollback()
        except Exception:
            pass

    messages = [{"role": "system", "content": sys_prompt}]
    for msg in prior_msgs:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": content})

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "tools": AGENT_TOOLS,
        "tool_choice": "auto",
        "temperature": 0.1,
        "max_tokens": 2000,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.llm_api_base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            result = resp.json()

        # DEBUG: dump full response to file for inspection
        import json as _json
        import tempfile, os
        _debug_path = os.path.join(tempfile.gettempdir(), "agent_debug.json")
        with open(_debug_path, "w") as _f:
            _json.dump(result, _f, indent=2, ensure_ascii=False)

        choice = result["choices"][0]["message"]
        tool_calls = choice.get("tool_calls")
        logger.info("Agent LLM response for %s/%s: tool_calls=%s, content=%s",
                    group_id, user_id,
                    [tc.get('function', {}).get('name') for tc in tool_calls] if tool_calls else None,
                    (choice.get('content') or '')[:100])

        if not tool_calls:
            # No tool called → message is not order-related, ignore it
            logger.info("Ignoring non-order message from %s/%s: %s", group_id, user_id, content[:60])
            return None

        # Safety gate: validate tool calls
        validated_calls = []
        for tc in tool_calls:
            func_name = tc["function"]["name"]
            if not _validate_tool_call(func_name, content):
                logger.warning(
                    "Rejected tool call %s for message '%s' (safety gate)",
                    func_name, content[:60],
                )
                continue
            validated_calls.append(tc)

        if not validated_calls:
            logger.info("All tool calls rejected by safety gate for %s/%s: %s", group_id, user_id, content[:60])
            return None

        replies: list[str] = []
        for tc in validated_calls:
            func_name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}

            logger.info("Agent tool call: %s(%s) for %s/%s", func_name, args, group_id, user_id)
            handler = TOOL_HANDLERS.get(func_name)
            if handler:
                result_text = await handler(db, group_id, user_id, args, content=content, merchant_id=merchant_id)
                replies.append(result_text)
            else:
                replies.append(f"未知操作: {func_name}")

        replies = [r for r in replies if r.strip()]
        reply = "\n".join(replies)
        if reply:
            await save_message(db, group_id, user_id, "assistant", reply, merchant_id=merchant_id)
        return reply or None
    except Exception:
        logger.exception("Agent LLM call failed for %s/%s", group_id, user_id)
        return "系统处理消息时出错，请稍后重试。"


# ── Tool handlers ────────────────────────────────────────────────────


async def _handle_create_order(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    args: dict[str, Any],
    content: str = "",
    merchant_id=None,
) -> str:
    """Parse items, match SKUs, and directly create a REVIEWING task."""
    from app.services.ai_service import match_and_rerank_items

    items_raw = args.get("items", [])
    if not items_raw:
        if not _is_likely_order_text(content):
            return ""
        return "未检测到商品信息，请发送商品名称和数量。"

    # Normalize items (skip zero/null quantity — empty rows from OCR/LLM)
    normalized: list[dict[str, Any]] = []
    for item in items_raw:
        qty = item.get("quantity")
        if qty is None or qty == 0:
            continue
        normalized.append(
            {
                "raw_name": item.get("raw_name", ""),
                "quantity": qty,
                "unit": item.get("unit"),
                "suggest_sku_id": None,
                "suggest_sku_name": None,
                "confidence": 0.0,
                "note": item.get("note"),
                "store_name": item.get("store_name", "默认") or "默认",
            }
        )

    if not normalized:
        if not _is_likely_order_text(content):
            return ""
        return "未检测到有效商品（所有商品数量为空），请重新发送。"

    # Get group binding
    filters = [GroupBinding.wx_group_id == group_id]
    if merchant_id:
        filters.append(GroupBinding.merchant_id == merchant_id)
    binding_result = await db.execute(
        select(GroupBinding).where(and_(*filters))
    )
    binding = binding_result.scalar_one_or_none()
    if not binding:
        return "该群未绑定商户，无法创建订单。"

    # SKU matching
    customer_id = binding.gm_customer_id
    matched = await match_and_rerank_items(
        db,
        normalized,
        customer_id=customer_id,
    )

    # Build date groups and validate store names
    from app.services.fuzzy_store_match import fuzzy_match_store

    default_date = args.get("receive_date")
    groups_map: dict[str, dict[str, Any]] = {}
    store_mapping = binding.store_mappings if binding and binding.store_mappings else {}
    unknown_stores: list[str] = []

    for item in matched:
        store = item.get("store_name", "默认") or "默认"
        if store not in groups_map:
            groups_map[store] = {
                "receive_date": default_date,
                "store_name": store,
                "items": [],
            }
            # Check if store exists via fuzzy match
            if store != "默认":
                if not store_mapping:
                    unknown_stores.append(store)
                    item["store_warning"] = True
                    groups_map[store]["unmatched_store"] = True
                else:
                    cid, matched_alias, _conf = fuzzy_match_store(store, store_mapping)
                    if not cid:
                        unknown_stores.append(store)
                        item["store_warning"] = True
                        groups_map[store]["unmatched_store"] = True
                    elif matched_alias and matched_alias != store:
                        # Correct the store name to the canonical alias
                        groups_map[store]["store_name"] = matched_alias
        groups_map[store]["items"].append(item)

    date_groups = list(groups_map.values())

    ai_result = {
        "items": matched,
        "date_groups": date_groups,
        "receive_date": default_date,
        "remark": args.get("remark"),
    }

    # Directly create REVIEWING task
    task = OrderTask(
        source_event_id=uuid.uuid4(),
        merchant_id=binding.merchant_id,
        group_id=group_id,
        user_id=user_id,
        message_type="text",
        raw_text=content,
        ai_result_json=ai_result,
        status=TaskStatus.PENDING,
    )
    task.updated_at = datetime.now(timezone.utc)
    db.add(task)
    await db.commit()
    logger.info("Created REVIEWING task %s for %s/%s", task.id, group_id, user_id)

    reply = "已收到您的订单，正在处理"
    if unknown_stores:
        reply += "\n⚠️ 以下门店未在系统中找到：" + "、".join(unknown_stores) + "，请确认门店名称是否正确"
    return reply


async def _handle_modify_item(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    args: dict[str, Any],
    content: str = "",
    merchant_id=None,
) -> str:
    from app.services.context_service import format_active_order, get_active_order

    changes = _extract_modify_changes(args)
    if not changes:
        return "请指定要修改的商品和新数量/单位。"

    active = await get_active_order(db, group_id, user_id)
    if not active:
        return "当前没有可修改订单，请先发送订单内容。"

    items_data = active.ai_result_json or {}
    items = items_data.get("items", [])
    if not isinstance(items, list):
        items = []

    applied, missing, skipped = _apply_modifications(items, changes)
    if not applied:
        notes: list[str] = []
        if missing:
            notes.append("未找到: " + ", ".join(missing))
        if skipped:
            notes.append("未提供新值: " + ", ".join(skipped))
        note_text = "\n" + "\n".join(notes) if notes else ""
        return f"没有成功修改任何商品。{note_text}\n当前订单：\n{format_active_order(active)}"

    new_items_data = copy.deepcopy(items_data)
    new_items_data["items"] = items
    _rebuild_date_groups(new_items_data)

    active.ai_result_json = new_items_data
    active.raw_text = (active.raw_text or "") + "\n" + content if content else active.raw_text
    active.updated_at = datetime.now(timezone.utc)
    await db.commit()

    lines = ["已修改："]
    lines.extend(f"  {line}" for line in applied)
    if missing:
        lines.append("未找到: " + ", ".join(missing))
    if skipped:
        lines.append("未提供新值: " + ", ".join(skipped))
    lines.append(f"当前订单：\n{format_active_order(active)}")
    return "\n".join(lines)


async def _handle_delete_item(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    args: dict[str, Any],
    content: str = "",
    merchant_id=None,
) -> str:
    from app.services.context_service import format_active_order, get_active_order

    targets = _extract_delete_targets(args)
    if not targets:
        return "请指定要删除的商品名称。"

    active = await get_active_order(db, group_id, user_id)
    if not active:
        return "当前没有可修改订单，请先发送订单内容。"

    items_data = active.ai_result_json or {}
    items = items_data.get("items", [])
    if not isinstance(items, list):
        items = []

    removed, missing = _apply_deletions(items, targets)
    if not removed:
        msg = "没有删除成功。"
        if missing:
            msg += " 未找到: " + ", ".join(missing)
        return f"{msg}\n当前订单：\n{format_active_order(active)}"

    if not items:
        await db.delete(active)
        await db.commit()
        lines = ["已删除："]
        lines.extend(f"  {line}" for line in removed)
        if missing:
            lines.append("未找到: " + ", ".join(missing))
        lines.append("订单已清空并取消。")
        return "\n".join(lines)

    new_items_data = copy.deepcopy(items_data)
    new_items_data["items"] = items
    _rebuild_date_groups(new_items_data)

    active.ai_result_json = new_items_data
    active.raw_text = (active.raw_text or "") + "\n" + content if content else active.raw_text
    active.updated_at = datetime.now(timezone.utc)
    await db.commit()

    lines = ["已删除："]
    lines.extend(f"  {line}" for line in removed)
    if missing:
        lines.append("未找到: " + ", ".join(missing))
    lines.append(f"当前订单：\n{format_active_order(active)}")
    return "\n".join(lines)


async def _handle_add_items(
    db: AsyncSession,
    group_id: str,
    user_id: str,
    args: dict[str, Any],
    content: str = "",
    merchant_id=None,
) -> str:
    from app.services.ai_service import match_and_rerank_items
    from app.services.context_service import format_active_order, get_active_order

    new_items_raw = args.get("items", [])
    if not new_items_raw:
        if not _is_likely_order_text(content):
            return ""
        return "请指定要追加的商品。"

    active = await get_active_order(db, group_id, user_id)
    if not active:
        return "当前没有可追加的订单，请先发送订单内容。"

    receive_date = args.get("receive_date")

    normalized: list[dict[str, Any]] = []
    for item in new_items_raw:
        qty = item.get("quantity")
        if qty is None or qty == 0:
            continue
        normalized.append(
            {
                "raw_name": item.get("raw_name", ""),
                "quantity": qty,
                "unit": item.get("unit"),
                "suggest_sku_id": None,
                "suggest_sku_name": None,
                "confidence": 0.0,
                "note": item.get("note"),
                "store_name": item.get("store_name", "默认") or "默认",
                "receive_date": receive_date,
            }
        )

    if not normalized:
        if not _is_likely_order_text(content):
            return ""
        return "未检测到有效商品（所有商品数量为空），请指定商品和数量。"

    filters2 = [GroupBinding.wx_group_id == group_id]
    if merchant_id:
        filters2.append(GroupBinding.merchant_id == merchant_id)
    binding_result = await db.execute(
        select(GroupBinding).where(and_(*filters2))
    )
    binding = binding_result.scalar_one_or_none()
    customer_id = binding.gm_customer_id if binding else None

    matched_new = await match_and_rerank_items(
        db,
        normalized,
        customer_id=customer_id,
    )

    # Add to existing task
    items_data = active.ai_result_json or {}
    existing_items = items_data.get("items", [])
    if not isinstance(existing_items, list):
        existing_items = []
    existing_items.extend(matched_new)

    new_items_data = copy.deepcopy(items_data)
    new_items_data["items"] = existing_items
    _rebuild_date_groups(new_items_data)

    active.ai_result_json = new_items_data
    active.raw_text = (active.raw_text or "") + "\n" + content if content else active.raw_text
    active.updated_at = datetime.now(timezone.utc)
    await db.commit()

    # Check for unknown stores
    from app.services.fuzzy_store_match import fuzzy_match_store
    store_mapping = binding.store_mappings if binding and binding.store_mappings else {}
    unknown_stores: list[str] = []
    for item in matched_new:
        store = item.get("store_name", "默认") or "默认"
        if store != "默认" and store not in unknown_stores:
            if not store_mapping:
                unknown_stores.append(store)
            else:
                cid, _, _ = fuzzy_match_store(store, store_mapping)
                if not cid:
                    unknown_stores.append(store)

    added_lines: list[str] = []
    if receive_date:
        added_lines.append(f"📅 期望日期: {receive_date}")
    for item in matched_new:
        raw = item.get("raw_name", "?")
        qty = item.get("quantity", "?")
        unit = item.get("unit", "")
        sku = item.get("suggest_sku_name") or "未匹配"
        added_lines.append(f"  {raw} {qty}{unit} -> {sku}")

    reply = (
        "已追加：\n" + "\n".join(added_lines) + "\n"
        f"当前订单：\n{format_active_order(active)}"
    )
    if unknown_stores:
        reply += "\n⚠️ 以下门店未在系统中找到：" + "、".join(unknown_stores) + "，请确认门店名称是否正确"
    return reply


TOOL_HANDLERS = {
    "create_order": _handle_create_order,
    "modify_order_item": _handle_modify_item,
    "delete_order_item": _handle_delete_item,
    "add_order_items": _handle_add_items,
}
