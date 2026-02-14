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
  ]
}

# 处理规则
1. 每个商品一条记录，即使写在一行里也要拆开
2. 数量必须是数字，不要包含单位
3. 注意区分中文数字（两斤→2）和阿拉伯数字
4. "大白菜2颗" → raw_name:"大白菜", quantity:2, unit:"颗"
5. 如果消息不是订购内容（比如聊天、表情包），返回 {"items": []}
6. 遇到 "×" "x" "*" 都应解读为乘号，表示数量
7. 保留原始名称，不要修改或标准化商品名
"""

USER_PROMPT_TEMPLATE = """请从以下消息中提取订购商品信息：

{text}"""

# ── LLM Client ───────────────────────────────────────────────────────


async def _call_llm(text: str) -> dict:
    """Call LLM API to parse order text into structured items.

    Uses OpenAI-compatible chat completions API.
    Compatible with: OpenAI, DeepSeek, Moonshot, xAI, etc.
    """
    if not settings.llm_api_key:
        logger.warning("LLM API key not configured, returning empty result")
        return {"items": []}

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }

    payload = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_PROMPT_TEMPLATE.format(text=text)},
        ],
        "temperature": 0.1,  # Low temperature for consistent structured output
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

    content = result["choices"][0]["message"]["content"]

    # Strip markdown code fences if present (some models wrap JSON in ```)
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1] if "\n" in content else content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()

    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        logger.error("LLM returned invalid JSON: %s", content[:200])
        return {"items": []}

    return parsed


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

                # Call pluggable OCR provider (pass raw bytes to avoid re-download)
                ocr = get_ocr_provider()
                logger.info("Using OCR provider: %s for task %s",
                            type(ocr).__name__, task_id)
                text_to_parse = await ocr.extract_text_from_bytes(img_bytes, media_type)

                # Save OCR text back to raw_text for reference
                if text_to_parse:
                    task.raw_text = f"[OCR]\n{text_to_parse}"

            if not text_to_parse.strip():
                logger.info("No text to parse for task %s", task_id)
                return

            # 3. Call LLM for structured extraction
            logger.info("Starting AI parsing for task %s: '%s'",
                        task_id, text_to_parse[:100])
            llm_result = await _call_llm(text_to_parse)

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
            from app.services.sku_service import match_items as sku_match
            items = await sku_match(db, items)

            ai_result = {
                "items": items,
                "raw_text": text_to_parse,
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
