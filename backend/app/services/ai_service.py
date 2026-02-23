"""AI parsing service: LLM-based structured extraction of order items.

Flow:
    Text message  → LLM structured extraction → Pre-order JSON
    Image message → OCR (pluggable) → text → LLM structured extraction → Pre-order JSON

Output format matches tech spec:
    {
        "items": [
            {
                "raw_name": "青菜",
                "quantity": 50,
                "unit": "斤",
                "suggest_sku_id": null,
                "confidence": 0.85
            }
        ]
    }
"""

import json
import logging
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.models.order_task import OrderTask, TaskStatus
from app.services.ocr_service import get_ocr_provider

logger = logging.getLogger(__name__)

# ── LLM System Prompt ────────────────────────────────────────────────

SYSTEM_PROMPT = """你是一个专业的订单解析助手。你的任务是从用户发来的微信消息中，提取出订购商品的结构化信息。

# 输出格式
请严格输出 JSON 格式，不要输出任何其他内容（不要 markdown、不要解释）：
{
  "items": [
    {
      "raw_name": "商品原始名称",
      "quantity": 数量（数字，无法判断时填 null）,
      "unit": "单位（斤/公斤/个/箱/份等，无法判断时填 null）",
      "note": "备注信息（如有）"
    }
  ],
  "receive_time": "消息中提到的收货/送达时间的原始表述（如有）",
  "receive_date": "推算出的具体收货日期，格式 YYYY-MM-DD（如有）"
}

# 处理规则
1. 每个商品一条记录，即使写在一行里也要拆开
2. 数量必须是数字，不要包含单位
3. 注意区分中文数字（两斤→2）和阿拉伯数字
4. "大白菜2颗" → raw_name:"大白菜", quantity:2, unit:"颗"
5. 如果消息不是订购内容（比如聊天、表情包），返回 {"items": []}
6. 遇到 "×" "x" "*" 都应解读为乘号，表示数量
7. 保留原始名称，不要修改或标准化商品名

# 收货时间提取规则
1. 如果消息提到收货/送达时间，提取原始表述到 receive_time
2. 根据今天日期推算具体日期填入 receive_date
3. "明天" → 今天+1天; "后天" → 今天+2天; "周五" → 最近的周五
4. 如果没有提到时间，receive_time 和 receive_date 都填 null
5. 例："明天要 白菜50斤" → receive_time: "明天", receive_date: "2026-02-20"

# 上下文感知（非常重要）
当提供了用户的近期聊天记录时，你**必须**结合上下文来理解当前消息：
- 如果当前消息只有数量没有商品名（如"再来3斤"、"再加5个"），**必须**从聊天记录中找到最近提到的商品名来补全
  - 例：上文"买5斤土豆"，当前"再来3斤" → raw_name:"土豆", quantity:3, unit:"斤"
- 如果用户说"和上次一样"或"再来一次"，参考最近的订单内容
- 如果用户说"改成X斤"或"那个不要了"，结合上文理解修改
- 如果上下文中有多种商品，选择最近一次提到的商品
- 只有当上下文完全无法帮助理解时，才将 raw_name 标记为当前消息原文
"""

CONTEXT_TEMPLATE = """# 该用户近期的聊天记录（仅供参考）
{context}

# 当前需要解析的订单消息
{text}"""

NO_CONTEXT_TEMPLATE = """请从以下消息中提取订购商品信息：

{text}"""

# ── LLM Client ───────────────────────────────────────────────────────


def _format_context(chat_history: list[dict]) -> str:
    """Format Dify chat history into readable text for the LLM."""
    lines = []
    for msg in chat_history:
        role = "用户" if msg["role"] == "user" else "机器人"
        lines.append(f"{role}: {msg['content']}")
    return "\n".join(lines)


def _parse_llm_json(content: str) -> dict:
    """Strip markdown fences and parse JSON from LLM response."""
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1] if "\n" in content else content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        logger.error("LLM returned invalid JSON: %s", content[:200])
        return {"items": []}


async def _call_llm(
    text: str, chat_context: list[dict] | None = None
) -> dict:
    """Call LLM API to parse order text into structured items."""
    if not settings.llm_api_key:
        logger.warning("LLM API key not configured, returning empty result")
        return {"items": []}

    if chat_context:
        context_str = _format_context(chat_context)
        user_content = CONTEXT_TEMPLATE.format(context=context_str, text=text)
        logger.info("LLM call with %d context messages", len(chat_context))
    else:
        user_content = NO_CONTEXT_TEMPLATE.format(text=text)

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }

    payload = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.1,
        "max_tokens": 2000,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{settings.llm_api_base_url}/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        result = response.json()

    return _parse_llm_json(result["choices"][0]["message"]["content"])


async def _call_llm_with_image(
    img_bytes: bytes, media_type: str,
    chat_context: list[dict] | None = None,
) -> dict:
    """Call a vision LLM to directly extract order items from an image.

    Skips OCR entirely — sends the image + order extraction prompt
    to a multimodal model and gets structured JSON back.
    """
    import base64

    api_key = settings.llm_api_key
    api_base = settings.llm_api_base_url
    # Prefer dedicated OCR/vision model if configured, else use main LLM
    model = settings.ocr_model or settings.llm_model

    if not api_key:
        logger.warning("LLM API key not configured, returning empty result")
        return {"items": []}

    b64_data = base64.b64encode(img_bytes).decode()
    data_uri = f"data:{media_type};base64,{b64_data}"

    # Build user content with image
    user_text = "请从这张图片中提取所有订购商品信息。"
    if chat_context:
        context_str = _format_context(chat_context)
        user_text = f"# 该用户近期的聊天记录（仅供参考）\n{context_str}\n\n# 请从这张图片中提取所有订购商品信息。"

    user_content = [
        {"type": "text", "text": user_text},
        {"type": "image_url", "image_url": {"url": data_uri}},
    ]

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.1,
        "max_tokens": 4000,
    }

    logger.info("Calling vision LLM (%s) for direct image parsing", model)

    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(
            f"{api_base}/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        result = response.json()

    return _parse_llm_json(result["choices"][0]["message"]["content"])


# ── AI Parse Service ─────────────────────────────────────────────────

_bg_engine = create_async_engine(settings.database_url, echo=False)
_bg_session_factory = async_sessionmaker(_bg_engine, expire_on_commit=False)


async def parse_order_task(task_id: str) -> None:
    """Parse an order task using AI.

    This runs as a background task after webhook message reception.

    Flow:
        1. Load task from DB
        2. If image → OCR extract text; if text → use raw_text directly
        3. Call LLM for structured extraction
        4. Save ai_result_json to the task
    """
    logger.info(">>> parse_order_task started for %s", task_id)
    task = None
    async with _bg_session_factory() as db:
        try:
            task_uuid = UUID(task_id)

            # 1. Load task
            task = await db.get(OrderTask, task_uuid)
            if task is None:
                logger.error("Task %s not found for AI parsing", task_id)
                return

            # 2. Get text to parse
            text_to_parse = ""
            img_bytes = None
            media_type = ""

            if task.message_type == "text":
                text_to_parse = task.raw_text or ""

            elif task.message_type == "image":
                media_url = task.raw_media_url or ""
                if not media_url:
                    logger.info("No media_url for image task %s", task_id)
                    return

                # Download and save a local copy for frontend display
                import os
                from app.services.ocr_service import _download_image_bytes
                img_bytes, media_type = await _download_image_bytes(media_url)
                ext = {"image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}.get(media_type, ".jpg")
                img_dir = os.path.join(os.path.dirname(__file__), "..", "..", "static", "images")
                os.makedirs(img_dir, exist_ok=True)
                img_filename = f"{task_id}{ext}"
                img_path = os.path.join(img_dir, img_filename)
                with open(img_path, "wb") as f:
                    f.write(img_bytes)
                task.raw_media_url = f"/static/images/{img_filename}"
                logger.info("Saved image to %s", img_path)

            # ── Fetch Dify chat context if enabled ────────────────────
            chat_context = None
            if settings.use_dify and settings.dify_api_key:
                try:
                    from app.services.dify_client import get_dify_client
                    dify = get_dify_client()
                    chat_context = await dify.get_user_context(
                        user_id=task.user_id,
                        group_id=task.group_id,
                        max_messages=20,
                    )
                    if chat_context:
                        logger.info(
                            "Got %d Dify context messages for task %s (user=%s, group=%s)",
                            len(chat_context), task_id, task.user_id, task.group_id,
                        )
                    else:
                        logger.warning(
                            "No Dify context found for task %s (user=%s, group=%s)",
                            task_id, task.user_id, task.group_id,
                        )
                except Exception:
                    logger.exception(
                        "Failed to fetch Dify context for task %s", task_id
                    )

            # ── 3. Call AI for structured extraction ──────────────────
            if task.message_type == "image" and img_bytes:
                # Direct vision: send image to multimodal LLM
                logger.info("Using direct vision LLM for image task %s", task_id)
                llm_result = await _call_llm_with_image(
                    img_bytes, media_type, chat_context
                )
            else:
                # Text path
                text_to_parse = text_to_parse or ""
                if not text_to_parse.strip():
                    logger.info("No text to parse for task %s", task_id)
                    return
                logger.info("Starting AI parsing for task %s: '%s'",
                            task_id, text_to_parse[:100])
                llm_result = await _call_llm(text_to_parse, chat_context)

            # 4. Build ai_result_json matching ParsedItem schema
            items = []
            for item in llm_result.get("items", []):
                items.append({
                    "raw_name": item.get("raw_name", ""),
                    "quantity": item.get("quantity"),
                    "unit": item.get("unit"),
                    "suggest_sku_id": None,
                    "suggest_sku_name": None,
                    "confidence": 0.0,
                    "note": item.get("note"),
                })

            # 5. SKU matching — fill in suggest_sku_id / name / confidence
            #    Resolve customer_id from group binding for scoped matching
            from app.models.merchant import GroupBinding
            from app.services.sku_service import match_items as sku_match

            customer_id = None
            binding_result = await db.execute(
                select(GroupBinding).where(
                    GroupBinding.wx_group_id == task.group_id
                )
            )
            binding = binding_result.scalar_one_or_none()
            if binding and binding.gm_customer_id:
                customer_id = binding.gm_customer_id
                logger.info("Task %s: matching SKUs for customer %s",
                            task_id, customer_id)

            items = await sku_match(db, items, customer_id=customer_id)

            ai_result = {
                "items": items,
                "raw_text": text_to_parse,
                "receive_time": llm_result.get("receive_time"),
                "receive_date": llm_result.get("receive_date"),
            }

            # 6. Update task
            task.ai_result_json = ai_result
            await db.commit()

            logger.info(
                "AI parsing complete for task %s: %d items extracted",
                task_id,
                len(items),
            )

        except Exception:
            logger.exception("AI parsing failed for task %s", task_id)
            try:
                if task is not None:
                    task.error_message = "AI 解析失败"
                    await db.commit()
            except Exception:
                logger.exception("Failed to update error_message for task %s", task_id)
