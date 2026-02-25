"""AI parsing service: LLM-based structured extraction of order items.

Flow:
    Text message  鈫?LLM structured extraction 鈫?Pre-order JSON
    Image message 鈫?OCR (pluggable) 鈫?text 鈫?LLM structured extraction 鈫?Pre-order JSON

Output format matches tech spec:
    {
        "items": [
            {
                "raw_name": "闈掕彍",
                "quantity": 50,
                "unit": "鏂?,
                "suggest_sku_id": null,
                "confidence": 0.85
            }
        ]
    }
"""

import enum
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


# ── Intent Classification ───────────────────────────────────────────────

class IntentResult(str, enum.Enum):
    """Three-way intent classification result."""
    ORDER = "order"
    NOT_ORDER = "not_order"
    UNCERTAIN = "uncertain"


INTENT_CLASSIFY_PROMPT = """你是一个餐饮供应链群聊消息分类助手。
判断以下消息是否是"下单/订货/点菜"类消息。

这是一个食品/食材采购场景。系统后续会对订单内容做详细校验和反馈，所以分类时应偏向宽松。

判定规则：
- ORDER: 消息中包含商品名（或疑似商品名）+数量，或明确表示要下单、订货、要货。即使部分内容可能有错别字，只要整体看起来像是在下单就判ORDER。
- NOT_ORDER: 明显是闲聊、问候、表情、感谢、与采购完全无关的消息。
- UNCERTAIN: 仅在以下情况使用：消息只提到了商品但完全没有数量，且无法判断是下单还是询价。

重要：偏向宽松判定。有疑问时优先判ORDER，系统会通过后续反馈让用户确认。

严格输出JSON：{"intent": "ORDER或NOT_ORDER或UNCERTAIN", "reason": "简要理由"}
"""


async def classify_intent(
    content: str | None = None,
    img_bytes: bytes | None = None,
    media_type: str = "image/jpeg",
    chat_context: str | None = None,
) -> tuple[IntentResult, str]:
    """Three-way intent classification for incoming messages.

    Returns (intent, reason).
    """
    if not settings.llm_api_key:
        logger.warning("LLM API key not configured, defaulting to ORDER")
        return IntentResult.ORDER, "LLM not configured, assuming order"

    if content:
        # Text classification — include chat context if available
        user_msg = content
        if chat_context:
            user_msg = f"# 近期聊天记录（参考上下文）\n{chat_context}\n\n# 当前消息\n{content}"
        messages = [
            {"role": "system", "content": INTENT_CLASSIFY_PROMPT},
            {"role": "user", "content": user_msg},
        ]
    elif img_bytes:
        # Image classification (reuse existing _classify_image logic)
        is_order, reason = await _classify_image(img_bytes, media_type)
        if is_order:
            return IntentResult.ORDER, reason
        return IntentResult.NOT_ORDER, reason
    else:
        return IntentResult.NOT_ORDER, "empty message"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": 200,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{settings.llm_api_base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            result_text = resp.json()["choices"][0]["message"]["content"]

        parsed = json.loads(_strip_llm_fences(result_text))
        intent_str = str(parsed.get("intent", "")).upper()
        reason = str(parsed.get("reason", ""))

        if intent_str == "ORDER":
            return IntentResult.ORDER, reason
        elif intent_str == "NOT_ORDER":
            return IntentResult.NOT_ORDER, reason
        elif intent_str == "UNCERTAIN":
            return IntentResult.UNCERTAIN, reason
        else:
            logger.warning("Unknown intent '%s', defaulting to UNCERTAIN", intent_str)
            return IntentResult.UNCERTAIN, f"unknown intent: {intent_str}"

    except Exception:
        logger.exception("Intent classification failed, defaulting to ORDER")
        return IntentResult.ORDER, "classification failed, assuming order"

# 鈹€鈹€ LLM System Prompt 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

SYSTEM_PROMPT = """浣犳槸涓€涓笓涓氱殑璁㈠崟瑙ｆ瀽鍔╂墜銆備綘鐨勪换鍔℃槸浠庣敤鎴峰彂鏉ョ殑寰俊娑堟伅涓紝鎻愬彇鍑鸿璐晢鍝佺殑缁撴瀯鍖栦俊鎭€?

# 杈撳嚭鏍煎紡
璇蜂弗鏍艰緭鍑?JSON 鏍煎紡锛屼笉瑕佽緭鍑轰换浣曞叾浠栧唴瀹癸紙涓嶈 markdown銆佷笉瑕佽В閲婏級锛?
{
  "items": [
    {
      "raw_name": "鍟嗗搧鍘熷鍚嶇О",
      "quantity": 鏁伴噺锛堟暟瀛楋紝鏃犳硶鍒ゆ柇鏃跺～ null锛?
      "unit": "鍗曚綅锛堟枻/鍏枻/涓?绠?浠界瓑锛屾棤娉曞垽鏂椂濉?null锛?,
      "note": "澶囨敞淇℃伅锛堝鏈夛級"
    }
  ],
  "receive_time": "娑堟伅涓彁鍒扮殑鏀惰揣/閫佽揪鏃堕棿鐨勫師濮嬭〃杩帮紙濡傛湁锛?,
  "receive_date": "鎺ㄧ畻鍑虹殑鍏蜂綋鏀惰揣鏃ユ湡锛屾牸寮?YYYY-MM-DD锛堝鏈夛級"
}

# 澶勭悊瑙勫垯
1. 姣忎釜鍟嗗搧涓€鏉¤褰曪紝鍗充娇鍐欏湪涓€琛岄噷涔熻鎷嗗紑
2. 鏁伴噺蹇呴』鏄暟瀛楋紝涓嶈鍖呭惈鍗曚綅
3. 娉ㄦ剰鍖哄垎涓枃鏁板瓧锛堜袱鏂も啋2锛夊拰闃挎媺浼暟瀛?
4. "澶х櫧鑿?棰? 鈫?raw_name:"澶х櫧鑿?, quantity:2, unit:"棰?
5. 濡傛灉娑堟伅涓嶆槸璁㈣喘鍐呭锛堟瘮濡傝亰澶┿€佽〃鎯呭寘锛夛紝杩斿洖 {"items": []}
6. 閬囧埌 "脳" "x" "*" 閮藉簲瑙ｈ涓轰箻鍙凤紝琛ㄧず鏁伴噺
7. 淇濈暀鍘熷鍚嶇О锛屼笉瑕佷慨鏀规垨鏍囧噯鍖栧晢鍝佸悕

# 鏀惰揣鏃堕棿鎻愬彇瑙勫垯
1. 濡傛灉娑堟伅鎻愬埌鏀惰揣/閫佽揪鏃堕棿锛屾彁鍙栧師濮嬭〃杩板埌 receive_time
2. 鏍规嵁浠婂ぉ鏃ユ湡鎺ㄧ畻鍏蜂綋鏃ユ湡濉叆 receive_date
3. "鏄庡ぉ" 鈫?浠婂ぉ+1澶? "鍚庡ぉ" 鈫?浠婂ぉ+2澶? "鍛ㄤ簲" 鈫?鏈€杩戠殑鍛ㄤ簲
4. 濡傛灉娌℃湁鎻愬埌鏃堕棿锛宺eceive_time 鍜?receive_date 閮藉～ null
5. 渚嬶細"鏄庡ぉ瑕?鐧借彍50鏂? 鈫?receive_time: "鏄庡ぉ", receive_date: "2026-02-20"

# 涓婁笅鏂囨劅鐭ワ紙闈炲父閲嶈锛?
褰撴彁渚涗簡鐢ㄦ埛鐨勮繎鏈熻亰澶╄褰曟椂锛屼綘**蹇呴』**缁撳悎涓婁笅鏂囨潵鐞嗚В褰撳墠娑堟伅锛?
- 濡傛灉褰撳墠娑堟伅鍙湁鏁伴噺娌℃湁鍟嗗搧鍚嶏紙濡?鍐嶆潵3鏂?銆?鍐嶅姞5涓?锛夛紝**蹇呴』**浠庤亰澶╄褰曚腑鎵惧埌鏈€杩戞彁鍒扮殑鍟嗗搧鍚嶆潵琛ュ叏
  - 渚嬶細涓婃枃"涔?鏂ゅ湡璞?锛屽綋鍓?鍐嶆潵3鏂? 鈫?raw_name:"鍦熻眴", quantity:3, unit:"鏂?
- 濡傛灉鐢ㄦ埛璇?鍜屼笂娆′竴鏍?鎴?鍐嶆潵涓€娆?锛屽弬鑰冩渶杩戠殑璁㈠崟鍐呭
- 濡傛灉鐢ㄦ埛璇?鏀规垚X鏂?鎴?閭ｄ釜涓嶈浜?锛岀粨鍚堜笂鏂囩悊瑙ｄ慨鏀?
- 濡傛灉涓婁笅鏂囦腑鏈夊绉嶅晢鍝侊紝閫夋嫨鏈€杩戜竴娆℃彁鍒扮殑鍟嗗搧
- 鍙湁褰撲笂涓嬫枃瀹屽叏鏃犳硶甯姪鐞嗚В鏃讹紝鎵嶅皢 raw_name 鏍囪涓哄綋鍓嶆秷鎭師鏂?
"""

MULTI_GROUP_PROMPT = """
# 多日期/多门店输出规则

当输入包含 **多个日期** 和/或 **多个门店** 时，按 (日期, 门店) 组合拆分为 date_groups：
{
  "date_groups": [
    {"receive_date": "2026-01-19", "store_name": "默认", "items": [{"raw_name": "...", "quantity": 1, "unit": "斤", "note": null}]},
    {"receive_date": "2026-01-20", "store_name": "默认", "items": [{"raw_name": "...", "quantity": 2, "unit": "斤", "note": null}]}
  ],
  "items": [],
  "receive_time": null,
  "receive_date": null
}

使用 date_groups 的场景：
1. 表格中有"日期""月""日"列，不同行属于不同日期 → 按日期分组
2. 表格中有多个门店列（矩阵表）→ 按门店分组（store_name=列名，receive_date 相同）
3. 同时有多日期+多门店 → 按 (日期, 门店) 组合分组

如果只有一个日期、一个客户，不要用 date_groups，直接用顶层 items[] + receive_date。
store_name 默认值为"默认"。
日期格式统一为 YYYY-MM-DD。
"""

CONTEXT_TEMPLATE = """# 璇ョ敤鎴疯繎鏈熺殑鑱婂ぉ璁板綍锛堜粎渚涘弬鑰冿級
{context}

# 褰撳墠闇€瑕佽В鏋愮殑璁㈠崟娑堟伅
{text}"""

NO_CONTEXT_TEMPLATE = """璇蜂粠浠ヤ笅娑堟伅涓彁鍙栬璐晢鍝佷俊鎭細

{text}"""

# 鈹€鈹€ LLM Client 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€


def _parse_llm_json(content: str) -> dict:
    """Strip markdown fences and parse JSON from LLM response."""
    try:
        return json.loads(_strip_llm_fences(content))
    except json.JSONDecodeError:
        logger.error("LLM returned invalid JSON: %s", content[:200])
        return {"items": []}


SKU_RERANK_PROMPT = """你是一个商品名称匹配专家。以下是顾客订购的商品和系统从数据库中找到的候选SKU。
请为每个商品选择最准确的SKU匹配，或标记为"无匹配"。

判断规则：
1. 候选SKU必须确实是顾客想要购买的商品
2. 如果原始名称明显不是食品/商品名（如人名、打错字完全无法推断原意等），标记为无匹配
3. 如果所有候选SKU都不符合顾客的需求，标记为无匹配
4. 允许的模糊匹配：简称↔全称（如"白菜"↔"大白菜"）、常见别名、可推断的轻微错别字（如"波菜"→"菠菜"）

请严格输出JSON数组，不要输出任何其他内容（不要markdown、不要解释）：
[
  {"index": 0, "sku_id": "选中的SKU_ID或null", "sku_name": "选中的SKU名或null", "confidence": 0.0到1.0},
  ...
]"""


def _strip_llm_fences(content: str) -> str:
    """Remove markdown code fences from LLM output."""
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1] if "\n" in content else content[3:]
    if content.endswith("```"):
        content = content[:-3]
    return content.strip()


async def _llm_rerank_skus(items_with_candidates: list[dict]) -> list[dict]:
    """Use LLM to select the best SKU from candidates for each item.

    Returns a list of dicts, one per input item, with keys:
        sku_id, sku_name, confidence  (sku_id=None means no match)
    """
    lines: list[str] = []
    for idx, item in enumerate(items_with_candidates):
        raw_name = item.get("raw_name", "")
        qty = item.get("quantity", "?")
        unit = item.get("unit") or ""
        candidates = item.get("candidates", [])

        lines.append(f"\n商品{idx}: \"{raw_name}\" ({qty}{unit})")
        if not candidates:
            lines.append("  无候选SKU")
        else:
            for ci, c in enumerate(candidates):
                letter = chr(65 + ci)
                lines.append(
                    f"  [{letter}] {c['sku_name']} (ID: {c['gm_sku_id']}, 置信度: {c['confidence']})"
                )

    payload = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": SKU_RERANK_PROMPT},
            {"role": "user", "content": "\n".join(lines)},
        ],
        "temperature": 0.0,
        "max_tokens": 1000,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{settings.llm_api_base_url}/chat/completions",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]

    try:
        selections = json.loads(_strip_llm_fences(content))
        if not isinstance(selections, list):
            selections = []
    except json.JSONDecodeError:
        logger.error("LLM SKU reranking returned invalid JSON: %s", content[:300])
        selections = []

    # Validate: ensure returned sku_ids actually exist in candidates
    for sel in selections:
        sku_id = sel.get("sku_id")
        if not sku_id:
            continue
        sel_idx = sel.get("index", -1)
        if 0 <= sel_idx < len(items_with_candidates):
            valid_ids = {c["gm_sku_id"] for c in items_with_candidates[sel_idx].get("candidates", [])}
            if sku_id not in valid_ids:
                logger.warning("LLM selected sku_id %s not in candidates, ignoring", sku_id)
                sel["sku_id"] = None
                sel["sku_name"] = None
                sel["confidence"] = 0.0

    return selections


async def match_and_rerank_items(
    db: "AsyncSession",
    items: list[dict],
    customer_id: str | None = None,
    salemenu_ids: list[str] | None = None,
) -> list[dict]:
    """Match items to SKUs using traditional matching + LLM reranking.

    1. Gather top-N candidates per item via traditional 3-layer matching.
    2. Items with an exact match (confidence >= 0.95) are used directly.
    3. For the rest, one LLM call selects the best candidate or rejects all.
    4. If LLM call fails, falls back to the best traditional candidate above
       the configured threshold.
    """
    from app.services.sku_service import get_candidates_for_items

    items = await get_candidates_for_items(
        db, items, customer_id=customer_id, salemenu_ids=salemenu_ids,
    )

    exact_threshold = 0.95
    fallback_threshold = settings.sku_match_threshold

    needs_rerank_indices: list[int] = []
    for idx, item in enumerate(items):
        candidates = item.get("candidates", [])
        if candidates and candidates[0]["confidence"] >= exact_threshold:
            best = candidates[0]
            item["suggest_sku_id"] = best["gm_sku_id"]
            item["suggest_sku_name"] = best["sku_name"]
            item["confidence"] = best["confidence"]
            item["unit_price"] = best.get("sale_price")
        else:
            needs_rerank_indices.append(idx)

    if needs_rerank_indices and settings.llm_api_key:
        rerank_items = [items[i] for i in needs_rerank_indices]
        try:
            selections = await _llm_rerank_skus(rerank_items)
            sel_map = {s.get("index", -1): s for s in selections}

            for sel_idx, orig_idx in enumerate(needs_rerank_indices):
                sel = sel_map.get(sel_idx, {})
                sku_id = sel.get("sku_id")
                if sku_id:
                    price = None
                    for c in items[orig_idx].get("candidates", []):
                        if c["gm_sku_id"] == sku_id:
                            price = c.get("sale_price")
                            break
                    items[orig_idx]["suggest_sku_id"] = sku_id
                    items[orig_idx]["suggest_sku_name"] = sel.get("sku_name")
                    items[orig_idx]["confidence"] = float(sel.get("confidence", 0.85))
                    items[orig_idx]["unit_price"] = price
                else:
                    items[orig_idx]["suggest_sku_id"] = None
                    items[orig_idx]["suggest_sku_name"] = None
                    items[orig_idx]["confidence"] = 0.0
                    items[orig_idx]["unit_price"] = None
        except Exception:
            logger.exception("LLM SKU reranking failed, falling back to traditional matching")
            _apply_fallback(items, needs_rerank_indices, fallback_threshold)
    else:
        _apply_fallback(items, needs_rerank_indices, fallback_threshold)

    for item in items:
        item.pop("candidates", None)

    matched = sum(1 for item in items if item.get("suggest_sku_id"))
    logger.info("SKU matching+reranking: %d/%d items matched", matched, len(items))
    return items


def _apply_fallback(
    items: list[dict], indices: list[int], threshold: float,
) -> None:
    """Fill in SKU from the best traditional candidate above *threshold*."""
    for idx in indices:
        candidates = items[idx].get("candidates", [])
        if candidates and candidates[0]["confidence"] >= threshold:
            best = candidates[0]
            items[idx]["suggest_sku_id"] = best["gm_sku_id"]
            items[idx]["suggest_sku_name"] = best["sku_name"]
            items[idx]["confidence"] = best["confidence"]
            items[idx]["unit_price"] = best.get("sale_price")
        else:
            items[idx]["suggest_sku_id"] = None
            items[idx]["suggest_sku_name"] = None
            items[idx]["confidence"] = 0.0
            items[idx]["unit_price"] = None


async def _call_llm(
    text: str,
    chat_context: str | None = None,
    order_habits: str | None = None,
) -> dict:
    """Call LLM API to parse order text into structured items."""
    if not settings.llm_api_key:
        logger.warning("LLM API key not configured, returning empty result")
        return {"items": []}

    if chat_context:
        user_content = CONTEXT_TEMPLATE.format(context=chat_context, text=text)
    else:
        user_content = NO_CONTEXT_TEMPLATE.format(text=text)

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }

    # Inject order habits into system prompt if available
    sys_prompt = SYSTEM_PROMPT + "\n\n" + MULTI_GROUP_PROMPT
    if order_habits:
        sys_prompt += f"\n\n# 该客户的历史下单习惯（用于辅助理解商品名）\n{order_habits}"

    payload = {
        "model": settings.llm_model,
        "messages": [
            {"role": "system", "content": sys_prompt},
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
    chat_context: str | None = None,
    order_habits: str | None = None,
) -> dict:
    """Call a vision LLM to directly extract order items from an image.

    Skips OCR entirely 鈥?sends the image + order extraction prompt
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
    user_text = "Please extract all order items from this image."
    if chat_context:
        user_text = f"# 近期聊天记录（参考上下文）\n{chat_context}\n\n# 请从图片中提取所有订购商品信息。"

    user_content = [
        {"type": "text", "text": user_text},
        {"type": "image_url", "image_url": {"url": data_uri}},
    ]

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    sys_prompt = SYSTEM_PROMPT + "\n\n" + MULTI_GROUP_PROMPT
    if order_habits:
        sys_prompt += f"\n\n# 该客户的历史下单习惯\n{order_habits}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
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


# 鈹€鈹€ Image Classification 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

IMAGE_CLASSIFY_PROMPT = """鍒ゆ柇杩欏紶鍥剧墖鏄惁鍖呭惈璁㈣喘/閲囪喘淇℃伅锛堝鍟嗗搧鍚嶇О鍜屾暟閲忕殑鍒楄〃锛夈€?

鍙洖澶嶄竴涓?JSON 瀵硅薄锛屾牸寮忓涓嬶細
{"is_order": true/false, "reason": "绠€鐭鏄?}

- is_order=true: 鍥剧墖鍖呭惈璁㈣喘娓呭崟銆侀噰璐竻鍗曘€佽彍鍗曚笅鍗曠瓑
- is_order=false: 鍥剧墖鏄亰澶╄〃鎯呭寘銆侀鏅収銆佽嚜鎷嶃€佹埅鍥剧瓑闈炶鍗曞唴瀹?
"""


async def _classify_image(
    img_bytes: bytes, media_type: str, chat_context: str | None = None
) -> tuple[bool, str]:
    """Classify whether an image contains order information.

    Returns (is_order, reason).
    """
    import base64

    api_key = settings.llm_api_key
    api_base = settings.llm_api_base_url
    model = settings.ocr_model or settings.llm_model

    if not api_key:
        # If no API key, assume it's an order (safe fallback)
        return True, "no API key configured"

    b64_data = base64.b64encode(img_bytes).decode()
    data_uri = f"data:{media_type};base64,{b64_data}"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    user_content_text = IMAGE_CLASSIFY_PROMPT
    if chat_context:
        user_content_text = f"# 近期聊天记录（参考上下文）\n{chat_context}\n\n{IMAGE_CLASSIFY_PROMPT}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are an image classification assistant."},
            {"role": "user", "content": [
                {"type": "text", "text": user_content_text},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]},
        ],
        "temperature": 0.1,
        "max_tokens": 200,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
            response = await client.post(
                f"{api_base}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            result = response.json()

        content = result["choices"][0]["message"]["content"]
        parsed = _parse_llm_json(content)
        is_order = parsed.get("is_order", True)
        reason = parsed.get("reason", "")
        logger.info("Image classification: is_order=%s, reason=%s", is_order, reason)
        return is_order, reason
    except Exception:
        logger.exception("Image classification failed, assuming order")
        return True, "classification failed"


# 鈹€鈹€ AI Parse Service 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

_bg_engine = create_async_engine(settings.database_url, echo=False)
_bg_session_factory = async_sessionmaker(_bg_engine, expire_on_commit=False)


async def parse_order_task(task_id: str) -> None:
    """Parse an order task using AI.

    This runs as a background task after webhook message reception.

    Flow:
        1. Load task from DB
        2. If image 鈫?OCR extract text; if text 鈫?use raw_text directly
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

            # ── Fetch chat context + order habits (once for all paths) ────
            from app.services.context_service import build_context, save_message
            chat_ctx_str, habits_str = await build_context(
                db, task.group_id, task.user_id
            )

            if task.message_type == "text":
                text_to_parse = task.raw_text or ""

            elif task.message_type == "image":
                media_url = task.raw_media_url or ""
                if not media_url:
                    logger.info("No media_url for image task %s", task_id)
                    group_id_copy = task.group_id
                    user_id_copy = task.user_id
                    await db.delete(task)
                    await db.commit()
                    from app.api.webhook import notify_wechat_group
                    await notify_wechat_group(
                        session=group_id_copy,
                        content="图片数据缺失，请重新发送。",
                        at=[user_id_copy] if user_id_copy else None,
                    )
                    await save_message(db, group_id_copy, user_id_copy, "assistant", "图片数据缺失，请重新发送。")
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

                # ── Image intent classification ──────────────────────────
                is_order, classify_reason = await _classify_image(img_bytes, media_type, chat_context=chat_ctx_str)
                if not is_order:
                    logger.info(
                        "Image is NOT an order for task %s: %s", task_id, classify_reason
                    )
                    # Silently delete the task — no reply for non-order images
                    await db.delete(task)
                    await db.commit()
                    logger.info("Deleted non-order task %s", task_id)
                    return

            # ── 3. Call AI for structured extraction ──────────────────────
            if task.message_type == "image" and img_bytes:
                # Direct vision: send image to multimodal LLM
                logger.info("Using direct vision LLM for image task %s", task_id)
                llm_result = await _call_llm_with_image(
                    img_bytes, media_type,
                    chat_context=chat_ctx_str,
                    order_habits=habits_str,
                )
            else:
                # Text path
                text_to_parse = text_to_parse or ""
                if not text_to_parse.strip():
                    logger.info("No text to parse for task %s", task_id)
                    return
                logger.info("Starting AI parsing for task %s: '%s'",
                            task_id, text_to_parse[:100])
                llm_result = await _call_llm(
                    text_to_parse,
                    chat_context=chat_ctx_str,
                    order_habits=habits_str,
                )

            # 4. Build normalized item payload
            def _normalize_items(raw_items: list[dict]) -> list[dict]:
                normalized: list[dict] = []
                for item in raw_items:
                    normalized.append({
                        "raw_name": item.get("raw_name", ""),
                        "quantity": item.get("quantity"),
                        "unit": item.get("unit"),
                        "suggest_sku_id": None,
                        "suggest_sku_name": None,
                        "confidence": 0.0,
                        "note": item.get("note"),
                    })
                return normalized

            # 5. SKU matching + LLM reranking (one batch for all items)
            from app.models.merchant import GroupBinding

            customer_id = None
            salemenu_ids = None
            binding_result = await db.execute(
                select(GroupBinding).where(
                    GroupBinding.wx_group_id == task.group_id
                )
            )
            binding = binding_result.scalar_one_or_none()
            if binding:
                customer_id = binding.gm_customer_id
                salemenu_ids = binding.salemenu_ids
                logger.info("Task %s: matching SKUs for customer %s, salemenus %s",
                            task_id, customer_id, salemenu_ids)

            stores_result: list[dict] = []
            date_groups_result: list[dict] = []
            matched_items: list[dict] = []
            raw_date_groups = llm_result.get("date_groups") or []
            raw_stores = llm_result.get("stores") or []
            global_date = llm_result.get("receive_date")

            # Collect all items from every group for a single batch call
            all_raw_items: list[dict] = []
            group_meta: list[tuple[int, int, str, dict]] = []

            if isinstance(raw_date_groups, list) and raw_date_groups:
                for g in raw_date_groups:
                    group_items = _normalize_items(g.get("items", []))
                    start = len(all_raw_items)
                    all_raw_items.extend(group_items)
                    group_meta.append((start, len(group_items), "date_group", {
                        "receive_date": str(g.get("receive_date", "")).strip() or None,
                        "store_name": str(g.get("store_name", "默认")).strip() or "默认",
                    }))
            elif isinstance(raw_stores, list) and raw_stores:
                for s in raw_stores:
                    store_items = _normalize_items(s.get("items", []))
                    start = len(all_raw_items)
                    all_raw_items.extend(store_items)
                    group_meta.append((start, len(store_items), "store", {
                        "store_name": str(s.get("store_name", "")).strip() or "unknown_store",
                    }))
            else:
                all_raw_items = _normalize_items(llm_result.get("items", []))

            if all_raw_items:
                all_raw_items = await match_and_rerank_items(
                    db, all_raw_items,
                    customer_id=customer_id,
                    salemenu_ids=salemenu_ids,
                )

            if group_meta:
                for start, count, gtype, info in group_meta:
                    chunk = all_raw_items[start:start + count]
                    if gtype == "date_group":
                        date_groups_result.append({
                            "receive_date": info["receive_date"],
                            "store_name": info["store_name"],
                            "items": chunk,
                        })
                    else:
                        stores_result.append({
                            "store_name": info["store_name"],
                            "items": chunk,
                        })
                        date_groups_result.append({
                            "receive_date": global_date,
                            "store_name": info["store_name"],
                            "items": chunk,
                        })
                    matched_items.extend(chunk)
            else:
                matched_items = all_raw_items

            ai_result = {
                "items": matched_items,
                "stores": stores_result or None,
                "date_groups": date_groups_result or None,
                "raw_text": text_to_parse,
                "receive_time": llm_result.get("receive_time"),
                "receive_date": global_date,
            }
            # 6. Handle image with 0 items: not a real order → delete + reply
            if not matched_items and task.message_type == "image":
                logger.info("Image task %s produced 0 items, deleting", task_id)
                group_id_copy = task.group_id
                user_id_copy = task.user_id
                await db.delete(task)
                await db.commit()
                from app.api.webhook import notify_wechat_group
                try:
                    await notify_wechat_group(
                        session=group_id_copy,
                        content="未能从图片中识别到商品信息。如需下单，请发送包含商品名称和数量的订购清单。",
                        at=[user_id_copy] if user_id_copy else None,
                    )
                except Exception:
                    logger.warning("Failed to send no-items reply for task %s", task_id)
                return

            # 7. Categorize items for status decision
            has_issues = False
            CONFIRM_THRESHOLD = 0.9  # Must be >= this to auto-confirm
            if matched_items:
                threshold = settings.sku_match_threshold
                for item in matched_items:
                    sku_id = item.get("suggest_sku_id")
                    conf = item.get("confidence", 0)
                    qty = item.get("quantity")
                    if qty is None or not sku_id or conf < CONFIRM_THRESHOLD:
                        has_issues = True
                        break

            # 8. Build categorized feedback reply
            from app.api.webhook import notify_wechat_group
            threshold = settings.sku_match_threshold

            ok_lines: list[str] = []
            fuzzy_lines: list[str] = []  # matched but low confidence
            warn_lines: list[str] = []
            q_lines: list[str] = []

            for item in matched_items:
                raw = item.get("raw_name", "?")
                qty = item.get("quantity")
                unit = item.get("unit") or ""
                sku_name = item.get("suggest_sku_name")
                sku_id = item.get("suggest_sku_id")
                conf = item.get("confidence", 0)

                qty_str = f" {qty}{unit}" if qty else ""

                if qty is None:
                    q_lines.append(f"  {raw} → 请补充数量")
                elif sku_id and conf >= CONFIRM_THRESHOLD:
                    ok_lines.append(f"  {raw}{qty_str} → {sku_name}")
                elif sku_id and conf >= threshold:
                    fuzzy_lines.append(f"  {raw}{qty_str} → {sku_name}？(不确定)")
                else:
                    warn_lines.append(f"  {raw}{qty_str} → 未匹配到商品")

            n_ok = len(ok_lines)
            n_fuzzy = len(fuzzy_lines)
            n_warn = len(warn_lines)
            n_q = len(q_lines)
            total = n_ok + n_fuzzy + n_warn + n_q

            if has_issues and matched_items:
                # ── Issues found: send feedback, DELETE task ──────────────
                group_id_copy = task.group_id
                user_id_copy = task.user_id
                await db.delete(task)
                await db.commit()
                logger.info(
                    "Deleted task %s: %d ok, %d fuzzy, %d unmatched, %d missing qty",
                    task_id, n_ok, n_fuzzy, n_warn, n_q,
                )

                parts: list[str] = []
                if ok_lines:
                    parts.append("已匹配：\n" + "\n".join(ok_lines))
                if fuzzy_lines:
                    parts.append("需确认：\n" + "\n".join(fuzzy_lines))
                if warn_lines:
                    parts.append("未匹配：\n" + "\n".join(warn_lines))
                if q_lines:
                    parts.append("缺少数量：\n" + "\n".join(q_lines))

                summary = f"共 {total} 项，{n_ok} 项已匹配"
                if n_fuzzy:
                    summary += f"，{n_fuzzy} 项需确认"
                if n_warn:
                    summary += f"，{n_warn} 项未匹配"
                if n_q:
                    summary += f"，{n_q} 项缺数量"

                reply = "\n".join(parts) + f"\n---\n{summary}\n请修正后重新发送。"
                try:
                    await notify_wechat_group(
                        session=group_id_copy,
                        content=reply,
                        at=[user_id_copy] if user_id_copy else None,
                    )
                    # Save bot reply to chat history
                    await save_message(db, group_id_copy, user_id_copy, "assistant", reply)
                except Exception:
                    logger.warning("Failed to send feedback reply for task %s", task_id)
                return

            # ── All matched: save task with REVIEWING status ─────────────
            task.ai_result_json = ai_result
            task.status = TaskStatus.REVIEWING
            await db.commit()

            logger.info(
                "AI parsing complete for task %s: %d items, all matched",
                task_id, len(matched_items),
            )

            if matched_items:
                parts_ok: list[str] = []
                if ok_lines:
                    parts_ok.append("已匹配：\n" + "\n".join(ok_lines))
                summary_ok = f"共 {total} 项，全部匹配成功"
                reply = "\n".join(parts_ok) + f"\n---\n{summary_ok}\n订单已创建，请到审核后台确认。"
                try:
                    await notify_wechat_group(
                        session=task.group_id,
                        content=reply,
                        at=[task.user_id] if task.user_id else None,
                    )
                    # Save bot reply to chat history
                    await save_message(db, task.group_id, task.user_id, "assistant", reply)
                except Exception:
                    logger.warning("Failed to send reply for task %s", task_id)

        except Exception:
            logger.exception("AI parsing failed for task %s", task_id)
            if task is not None:
                group_id_copy = task.group_id
                user_id_copy = task.user_id
                is_image = task.message_type == "image"
                has_result = task.ai_result_json is not None
                try:
                    if is_image and not has_result:
                        await db.delete(task)
                        await db.commit()
                        logger.info("Deleted failed image task %s (no AI result)", task_id)
                    else:
                        task.status = TaskStatus.FAILED
                        task.error_message = "AI 解析失败"
                        await db.commit()
                except Exception:
                    logger.exception("Failed to clean up task %s", task_id)
                if is_image:
                    try:
                        from app.api.webhook import notify_wechat_group
                        await notify_wechat_group(
                            session=group_id_copy,
                            content="图片解析遇到问题，请重新发送。",
                            at=[user_id_copy] if user_id_copy else None,
                        )
                    except Exception:
                        pass


