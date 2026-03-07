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
from datetime import datetime, timezone
from uuid import UUID

import httpx
from sqlalchemy import and_, select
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
  "date_groups": [
    {
      "receive_date": "YYYY-MM-DD（如有）",
      "store_name": "门店名称（如有）",
      "items": [ /* 同上格式的商品列表 */ ]
    }
  ],
  "receive_time": "娑堟伅涓彁鍒扮殑鏀惰揣/閫佽揪鏃堕棿鐨勫師濮嬭〃杩板锛堝鏈夛級",
  "receive_date": "推算出的具体收货日期，格式 YYYY-MM-DD（如有）",
  "store_name": "门店名称（如图片或消息中提到的客户名、送货地址、店名等，如有）"
}

# 澶勭悊瑙勫垯
1. 姣忎釜鍟嗗搧涓€鏉¤褰曪紝鍗充娇鍐欏湪涓€琛岄噷涔熻鎷嗗紑
2. 鏁伴噺蹇呴珮鏄暟瀛楋紝涓嶈鍖呭惈鍗曚綅
3. 娉ㄦ剰鍖哄垎涓枃鏁板瓧锛堜袱鏂も啋2锛夊拰闃挎媺浼暟瀛?
4. "澶х櫧鑿?棰? 鈫?raw_name:"澶х櫧鑿?, quantity:2, unit:"棰?
5. 濡傛灉娑堟伅涓嶆槸璁㈣喘鍐呭锛堟瘮濡傝亰澶┿€佽〃鎯呭寘锛夛紝杩斿洖 {"items": []}
6. 閬囧埌 "脳" "x" "*" 閮藉簲瑙ｈ涓轰箻鍙凤紝琛ㄧず鏁伴噺
7. 淇濈暀鍘熷鍚嶇О锛屼笉瑕佷慨鏀规垨鏍囧噯鍖栧晢鍝佸悕

# 鏀惰揣鏃堕棿鎻愬彇瑙勫垯
1. 濡傛灉娑堟伅鎻愬埌鏀惰揣/閫佽揪鏃堕棿锛屾彁鍙栧師濮嬭〃杩板埌 receive_time
2. 蹇呴』鏍规嵁绯荤粺鎻愪緵鐨勩€愬綋鍓嶇幇瀹炴椂闂淬€戞帹绠楀叿浣撴棩鏈熷～鍏?receive_date锛屾牸寮?YYYY-MM-DD
3. "鏄庡ぉ" 鈫?浠婂ぉ+1澶? "鍚庡ぉ" 鈫?浠婂ぉ+2澶?
4. "鍛ㄤ簲" / "鏄熸湡浜?" 鈫?浠庡ぉ鍚戝悗鎺ㄧ畻鐨勬渶杩戜竴涓懆浜旂殑鏃ユ湡
5. 渚嬶細浠婂ぉ濡傛灉鏄?2026-02-27(鍛ヤ簲)锛岀敤鎴疯"鍛ㄦ棩瑕?"锛屽垯鎺ㄧ畻涓?2026-03-01
6. 濡傛灉娌℃湁鎻愬埌鏃堕棿锛宺eceive_time 鍜?receive_date 閮藉～ null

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

如果只有一个日期、一个客户/门店，不要用 date_groups，直接用顶层 items[] + receive_date + store_name。
store_name 默认值为"默认"。
日期格式统一为 YYYY-MM-DD。

## store_name 判断规则（非常重要）

store_name 指的是**实际的门店/客户/收货地点名称**，例如："杭州店"、"海上世界"、"风华9号饭堂"。

**以下内容绝对不是 store_name，不能作为 store_name 使用：**
- 商品分类/区域标题：主菜区、配菜、蔬菜类、鲜肉类、水果类、调料类、干货类、冻品类、水产类、豆制品、酒水饮料
- 部门/岗位名称：厨房、前厅、仓库、后勤
- 用途描述：员工下单、自用、堂食、外卖
- 任何描述"这些商品属于哪个品类"的标签

如果订单中出现了分类标题（如"蔬菜类："后面跟一系列蔬菜），这些分类标题应：
- **不要**设置为 store_name
- 可以放入对应商品的 note 字段中，或直接忽略
- 该组商品的 store_name 使用真正的门店名（如果消息中提到了），否则使用"默认"
"""

IMAGE_TABLE_PROMPT = """
# 表格图片特殊处理规则（非常重要）

当图片是一个**矩阵型表格**（行是商品，列是门店/客户/配送点）时，必须严格按以下步骤处理：

## 第一步：识别表头
- 表格第一行或前几行通常是列标题
- 第一列通常是"序号"，第二列通常是"品名/商品名"，第三列可能是"单位"
- 从第四列开始，每一列的标题就是一个**门店名称/客户名称**
- 如果列标题有多行合并，取最完整的那一行作为门店名

## 第二步：逐列提取数据
- 对**每个门店列**，从上到下扫描：
  - 如果单元格中有**数字**（包括小数如 0.4、0.5），说明该门店要订这个商品
  - 如果单元格为**空白**，说明该门店**不需要**这个商品，**跳过**不要输出
  - quantity 就是单元格中的数字
  - raw_name 就是同一行的"品名"列的文字
  - unit 就是同一行的"单位"列的文字

## 第三步：输出为 date_groups
- 每个门店列生成一个 date_group，store_name = 列标题
- 只包含有数字的行（非空单元格），空白行不要输出
- 示例：如果"海上世界"列中，"菜心"行填了3，"菜心苗"行是空的，那么"海上世界"的 items 里只有菜心

## 关键注意事项
- **绝对不要**把空白单元格当作数量0输出
- **绝对不要**把所有商品都放在一个 date_group 里
- **绝对不要**把不同列的数字混淆（每列数字只属于该列的门店）
- 数字可能很小（0.4、0.5），也是有效数量
- 如果表格标题包含日期信息，提取到 receive_date
- 仔细对齐每个数字和它所在的列，不要错位
- 对于列数很多的宽表格，需要特别注意列对齐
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
            item["sale_unit"] = best.get("sale_unit")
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
                    sale_unit = None
                    for c in items[orig_idx].get("candidates", []):
                        if c["gm_sku_id"] == sku_id:
                            price = c.get("sale_price")
                            sale_unit = c.get("sale_unit")
                            break
                    items[orig_idx]["suggest_sku_id"] = sku_id
                    items[orig_idx]["suggest_sku_name"] = sel.get("sku_name")
                    items[orig_idx]["confidence"] = float(sel.get("confidence", 0.85))
                    items[orig_idx]["unit_price"] = price
                    items[orig_idx]["sale_unit"] = sale_unit
                else:
                    # LLM can occasionally reject all candidates for generic names
                    # (e.g. "猪肉" vs "猪肉末"), even when traditional matching is strong.
                    # In that case, trust a reliable top candidate as fallback.
                    candidates = items[orig_idx].get("candidates", [])
                    if _is_reliable_top_candidate(candidates, threshold=fallback_threshold):
                        best = candidates[0]
                        items[orig_idx]["suggest_sku_id"] = best["gm_sku_id"]
                        items[orig_idx]["suggest_sku_name"] = best["sku_name"]
                        items[orig_idx]["confidence"] = best["confidence"]
                        items[orig_idx]["unit_price"] = best.get("sale_price")
                        items[orig_idx]["sale_unit"] = best.get("sale_unit")
                        logger.info(
                            "LLM rejected item idx=%d, fallback to top candidate %s (%.2f)",
                            orig_idx,
                            best.get("sku_name"),
                            float(best.get("confidence", 0.0)),
                        )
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

    # Retry unmatched items that have parenthesized content in raw_name:
    # Strip parentheses, re-match base name, move parenthesized part to note
    import re
    _PAREN_RE = re.compile(r'[(\uff08](.+?)[)\uff09]')

    retry_indices = [
        i for i, item in enumerate(items)
        if _PAREN_RE.search(item.get("raw_name", ""))
        and float(item.get("confidence", 0)) < fallback_threshold
    ]
    if retry_indices:
        from app.services.sku_service import load_sku_catalog, SKUMatcher
        retry_skus = await load_sku_catalog(
            db, customer_id=customer_id, salemenu_ids=salemenu_ids,
        )
        if retry_skus:
            retry_matcher = SKUMatcher(retry_skus)
            for idx in retry_indices:
                raw = items[idx].get("raw_name", "")
                base_name = _PAREN_RE.sub("", raw).strip()
                if not base_name:
                    continue
                paren_parts = _PAREN_RE.findall(raw)
                paren_text = "、".join(paren_parts)

                result = retry_matcher.match(base_name)
                new_conf = float(result.get("confidence", 0))
                old_conf = float(items[idx].get("confidence", 0))

                if new_conf > old_conf and result.get("gm_sku_id"):
                    items[idx]["suggest_sku_id"] = result["gm_sku_id"]
                    items[idx]["suggest_sku_name"] = result["sku_name"]
                    items[idx]["confidence"] = new_conf
                    items[idx]["unit_price"] = result.get("sale_price")
                    items[idx]["sale_unit"] = result.get("sale_unit")
                    # Append parenthesized content to note
                    existing_note = items[idx].get("note") or ""
                    items[idx]["note"] = (
                        f"{existing_note}; {paren_text}" if existing_note
                        else paren_text
                    )
                    logger.info(
                        "Parenthesis retry: '%s' -> base='%s' matched %s (%.2f), note='%s'",
                        raw, base_name, result["sku_name"], new_conf, paren_text,
                    )

    # Detect unit mismatch: compare user unit vs SKU sale_unit
    for item in items:
        user_unit = (item.get("unit") or "").strip()
        sku_unit = (item.get("sale_unit") or "").strip()
        if user_unit and sku_unit and user_unit != sku_unit:
            item["unit_warning"] = True
            logger.debug(
                "Unit mismatch for '%s': user='%s', sku='%s'",
                item.get("raw_name", ""), user_unit, sku_unit,
            )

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
            items[idx]["sale_unit"] = best.get("sale_unit")
        else:
            items[idx]["suggest_sku_id"] = None
            items[idx]["suggest_sku_name"] = None
            items[idx]["confidence"] = 0.0
            items[idx]["unit_price"] = None
            items[idx]["sale_unit"] = None


def _is_reliable_top_candidate(
    candidates: list[dict] | None,
    threshold: float,
) -> bool:
    """Whether the top traditional candidate is reliable enough to trust.

    Heuristics:
    - top confidence must pass threshold
    - and one of:
      1) only one candidate
      2) top-2 have the same sku_name (duplicate from multiple salemenus)
      3) confidence gap to second candidate is meaningful
    """
    if not candidates:
        return False

    top = candidates[0]
    top_conf = float(top.get("confidence", 0.0))
    if top_conf < threshold:
        return False

    if len(candidates) == 1:
        return True

    second = candidates[1]
    top_name = str(top.get("sku_name") or "")
    second_name = str(second.get("sku_name") or "")
    if top_name and top_name == second_name:
        return True

    second_conf = float(second.get("confidence", 0.0))
    return (top_conf - second_conf) >= 0.08


async def _call_llm(
    text: str,
    chat_context: str | None = None,
    order_habits: str | None = None,
    gm_order_history: str | None = None,
    custom_prompt: str | None = None,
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

    # Use custom_prompt if provided (e.g. from prompt template test),
    # otherwise build the default system prompt
    if custom_prompt:
        sys_prompt = custom_prompt
    else:
        sys_prompt = SYSTEM_PROMPT + "\n\n" + MULTI_GROUP_PROMPT

    from datetime import timedelta, timezone
    now_cn = datetime.now(timezone(timedelta(hours=8)))
    weekday_map = {0:"一", 1:"二", 2:"三", 3:"四", 4:"五", 5:"六", 6:"日"}
    today_str = f"{now_cn.strftime('%Y-%m-%d')} (星期{weekday_map[now_cn.weekday()]})"

    sys_prompt = f"# 当前现实时间（用于日期推算）：{today_str}\n\n" + sys_prompt

    if order_habits:
        sys_prompt += f"\n\n# 该客户的历史下单习惯（用于辅助理解商品名）\n{order_habits}"
    if gm_order_history:
        sys_prompt += f"\n\n# 该客户的观麦历史订单记录（参考用）\n{gm_order_history}"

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
    gm_order_history: str | None = None,
    custom_prompt: str | None = None,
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

    # Build user content with image — detailed Chinese instructions
    user_text = """请仔细识别这张图片中的所有订购/采购商品信息。

注意事项：
1. 如果图片是表格形式，请严格按照行列对齐提取数据，不要错位
2. 如果表格有多列数字（每列代表一个门店/客户），请分别提取每列的数据
3. 空白单元格表示不需要该商品，不要输出
4. 仔细阅读表头，列标题通常是门店名称
5. 输出严格JSON格式"""
    if chat_context:
        user_text = f"# 近期聊天记录（参考上下文）\n{chat_context}\n\n{user_text}"

    user_content = [
        {"type": "text", "text": user_text},
        {"type": "image_url", "image_url": {"url": data_uri, "detail": "high"}},
    ]

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    from datetime import timedelta, timezone
    now_cn = datetime.now(timezone(timedelta(hours=8)))
    weekday_map = {0:"一", 1:"二", 2:"三", 3:"四", 4:"五", 5:"六", 6:"日"}
    today_str = f"{now_cn.strftime('%Y-%m-%d')} (星期{weekday_map[now_cn.weekday()]})"

    if custom_prompt:
        sys_prompt = f"# 当前现实时间（用于日期推算）：{today_str}\n\n" + custom_prompt
    else:
        sys_prompt = f"# 当前现实时间（用于日期推算）：{today_str}\n\n" + SYSTEM_PROMPT + "\n\n" + MULTI_GROUP_PROMPT + "\n\n" + IMAGE_TABLE_PROMPT
    if order_habits:
        sys_prompt += f"\n\n# 该客户的历史下单习惯\n{order_habits}"
    if gm_order_history:
        sys_prompt += f"\n\n# 该客户的观麦历史订单记录（参考用）\n{gm_order_history}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.1,
        "max_tokens": 16000,
    }

    logger.info("Calling vision LLM (%s) for direct image parsing", model)

    async with httpx.AsyncClient(timeout=120.0) as client:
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

            # ── Fetch chat context + order habits + GM history (once for all paths) ────
            from app.services.context_service import build_context, save_message
            chat_ctx_str, habits_str, gm_history_str = await build_context(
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

                import os
                import mimetypes

                # Check if the image is already a local file (e.g. from test agent upload)
                # to avoid self-requesting the server which deadlocks on single-worker
                _is_local = (
                    media_url.startswith("http://127.0.0.1")
                    or media_url.startswith("http://localhost")
                    or media_url.startswith("/static/")
                )

                if _is_local:
                    # Extract the relative path from the URL
                    if media_url.startswith(("http://127.0.0.1", "http://localhost")):
                        from urllib.parse import urlparse
                        path = urlparse(media_url).path  # e.g. /static/images/xxx.jpg
                    else:
                        path = media_url  # already /static/images/xxx.jpg

                    local_path = os.path.join(
                        os.path.dirname(__file__), "..", "..", path.lstrip("/")
                    )
                    local_path = os.path.normpath(local_path)

                    if os.path.isfile(local_path):
                        with open(local_path, "rb") as f:
                            img_bytes = f.read()
                        mime, _ = mimetypes.guess_type(local_path)
                        media_type = mime or "image/jpeg"
                        logger.info(
                            "Read local image: %d bytes, %s from %s",
                            len(img_bytes), media_type, local_path,
                        )
                        # Keep the relative URL for frontend display
                        if not media_url.startswith("/"):
                            task.raw_media_url = path
                    else:
                        logger.error("Local image not found at %s", local_path)
                        await db.delete(task)
                        await db.commit()
                        return
                else:
                    # Remote URL — download and save a local copy for frontend display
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

                # ── Image processing: Vision LLM classification + extraction ─────
                # PaddleOCR is temporarily disabled due to environment issues on Windows.
                ocr_text = ""
                use_vision_fallback = True

            # ── 3. Call AI for structured extraction ──────────────────────
            if task.message_type == "image" and img_bytes and use_vision_fallback:
                # Fallback: Vision LLM (classify + extract)
                is_order, classify_reason = await _classify_image(
                    img_bytes, media_type, chat_context=chat_ctx_str
                )
                if not is_order:
                    logger.info(
                        "Image is NOT an order for task %s: %s",
                        task_id, classify_reason,
                    )
                    await db.delete(task)
                    await db.commit()
                    return

                logger.info("Using Vision LLM fallback for image task %s", task_id)
                llm_result = await _call_llm_with_image(
                    img_bytes, media_type,
                    chat_context=chat_ctx_str,
                    order_habits=habits_str,
                    gm_order_history=gm_history_str,
                )
            elif task.message_type == "text" or (task.message_type == "image" and not use_vision_fallback):
                if task.message_type == "text":
                    # Text path (unchanged)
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
                        gm_order_history=gm_history_str,
                    )
                # else: image + PaddleOCR path already set llm_result above
            
            logger.info("Task %s: LLM result: %s", task_id, json.dumps(llm_result, ensure_ascii=False)[:1000])

            # 4. Build normalized item payload
            def _normalize_items(raw_items: list[dict]) -> list[dict]:
                normalized: list[dict] = []
                for item in raw_items:
                    # Skip items with zero or null quantity (empty rows from OCR/LLM)
                    qty = item.get("quantity")
                    if qty is None or qty == 0:
                        logger.debug("Skipping item with zero/null quantity: %s", item.get("raw_name", ""))
                        continue
                    normalized.append({
                        "raw_name": item.get("raw_name", ""),
                        "quantity": qty,
                        "unit": item.get("unit"),
                        "store_name": item.get("store_name"),
                        "receive_date": item.get("receive_date"),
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
                    and_(
                        GroupBinding.wx_group_id == task.group_id,
                        GroupBinding.merchant_id == task.merchant_id,
                    )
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
            
            # Fetch valid store mappings to validate extracted store names
            store_mappings: dict[str, str] = {}
            if binding and binding.store_mappings:
                store_mappings = binding.store_mappings
                logger.info("Task %s: Valid store mappings found: %s", task_id, set(store_mappings.keys()))
            raw_date_groups = llm_result.get("date_groups") or []
            raw_stores = llm_result.get("stores") or []
            global_date = llm_result.get("receive_date")
            global_store = llm_result.get("store_name") or "默认"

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
                group_meta.append((0, len(all_raw_items), "global", {
                    "receive_date": global_date,
                    "store_name": global_store,
                }))

            if all_raw_items:
                all_raw_items = await match_and_rerank_items(
                    db, all_raw_items,
                    customer_id=customer_id,
                    salemenu_ids=salemenu_ids,
                )

            if group_meta:
                for start, count, gtype, info in group_meta:
                    chunk = all_raw_items[start:start + count]
                    store_name = info["store_name"]
                    
                    # Validate store name against binding (fuzzy match)
                    is_unmatched = False
                    if store_mappings and store_name != "默认" and store_name != "unknown_store":
                        if store_name not in store_mappings:
                            from app.services.fuzzy_store_match import fuzzy_match_store
                            _cid, matched_alias, _conf = fuzzy_match_store(store_name, store_mappings)
                            if matched_alias:
                                logger.info("Task %s: Fuzzy matched store '%s' → '%s'", task_id, store_name, matched_alias)
                                store_name = matched_alias
                            else:
                                is_unmatched = True
                                logger.warning("Task %s: Unmatched store name: %s", task_id, store_name)
                    
                    if gtype == "date_group":
                        date_groups_result.append({
                            "receive_date": info["receive_date"],
                            "store_name": store_name,
                            "items": chunk,
                            "unmatched_store": is_unmatched,
                        })
                    elif gtype == "store":
                        stores_result.append({
                            "store_name": store_name,
                            "items": chunk,
                            "unmatched_store": is_unmatched,
                        })
                        date_groups_result.append({
                            "receive_date": global_date,
                            "store_name": store_name,
                            "items": chunk,
                            "unmatched_store": is_unmatched,
                        })
                    else: # global
                        date_groups_result.append({
                            "receive_date": global_date,
                            "store_name": store_name,
                            "items": chunk,
                            "unmatched_store": is_unmatched,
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

            # 7. Categorize items and groups for status decision
            has_issues = False
            
            # Check for unmatched stores first
            if date_groups_result:
                for dg in date_groups_result:
                    if dg.get("unmatched_store"):
                        has_issues = True
                        break
                        
            CONFIRM_THRESHOLD = 0.9  # Must be >= this to auto-confirm
            if matched_items and not has_issues:
                threshold = settings.sku_match_threshold
                for item in matched_items:
                    sku_id = item.get("suggest_sku_id")
                    conf = item.get("confidence", 0)
                    qty = item.get("quantity")
                    if qty is None or not sku_id or conf < CONFIRM_THRESHOLD:
                        has_issues = True
                        break

            # 8. Build grouped feedback reply
            from app.api.webhook import notify_wechat_group
            threshold = settings.sku_match_threshold

            store_parts: list[str] = []
            
            # Group items by (receive_date, store_name) using date_groups_result
            if not date_groups_result and matched_items:
                # Fallback if no groups: create a dummy group
                date_groups_result = [{"receive_date": global_date, "store_name": "默认", "items": matched_items}]

            for dg in date_groups_result:
                dg_store = dg.get("store_name", "默认")
                dg_date = dg.get("receive_date")
                dg_unmatched = dg.get("unmatched_store", False)
                dg_items = dg.get("items", [])
                
                if not dg_items: continue
                
                header = ""
                if dg_store != "默认" or dg_date or dg_unmatched:
                    header_parts = []
                    if dg_date: header_parts.append(f"📅 {dg_date}")
                    if dg_store != "默认": 
                        s_name = f"🏪 {dg_store}"
                        if dg_unmatched:
                            s_name = f"<font color=\"warning\">{s_name} (⚠️ 未匹配门店)</font>"
                        header_parts.append(s_name)
                    if header_parts:
                        header = "【" + " | ".join(header_parts) + "】\n"

                dg_ok: list[str] = []
                dg_fuzzy: list[str] = []
                dg_warn: list[str] = []
                dg_q: list[str] = []
                
                for item in dg_items:
                    raw = item.get("raw_name", "?")
                    qty = item.get("quantity")
                    unit = item.get("unit") or ""
                    sku_name = item.get("suggest_sku_name")
                    sku_id = item.get("suggest_sku_id")
                    conf = item.get("confidence", 0)
                    qty_str = f" {qty}{unit}" if qty is not None else ""

                    if qty is None:
                        dg_q.append(f"  {raw} → 请补充数量")
                    elif sku_id and conf >= CONFIRM_THRESHOLD:
                        dg_ok.append(f"  {raw}{qty_str} → {sku_name}")
                    elif sku_id and conf >= threshold:
                        dg_fuzzy.append(f"  {raw}{qty_str} → {sku_name}？(不确定)")
                    else:
                        dg_warn.append(f"  {raw}{qty_str} → 未匹配到商品")
                
                group_text = header
                if dg_ok: group_text += "已匹配：\n" + "\n".join(dg_ok) + "\n"
                if dg_fuzzy: group_text += "需确认：\n" + "\n".join(dg_fuzzy) + "\n"
                if dg_warn: group_text += "未匹配：\n" + "\n".join(dg_warn) + "\n"
                if dg_q: group_text += "缺少数量：\n" + "\n".join(dg_q) + "\n"
                
                store_parts.append(group_text.strip())

            total = len(matched_items)
            n_ok = sum(1 for item in matched_items if item.get("suggest_sku_id") and item.get("confidence", 0) >= CONFIRM_THRESHOLD)
            n_fuzzy = sum(1 for item in matched_items if item.get("suggest_sku_id") and CONFIRM_THRESHOLD > item.get("confidence", 0) >= threshold)
            n_warn = sum(1 for item in matched_items if not item.get("suggest_sku_id") or item.get("confidence", 0) < threshold)
            n_q = sum(1 for item in matched_items if item.get("quantity") is None)
            
            # n_ok etc below used for summary


            if matched_items:
                from app.services.agent_service import (
                    _draft_orders, _draft_key, DraftOrderSession, _schedule_draft_finalize,
                    _pre_draft_messages, _touch_draft
                )
                import uuid
                
                key = _draft_key(task.group_id, task.user_id)
                draft = _draft_orders.get(key)
                
                if draft is None:
                    prior_messages = _pre_draft_messages.pop(key, [])
                    all_messages = prior_messages + ["[图片订单]"]
                    # Use binding.merchant_id or a fallback
                    m_id = binding.merchant_id if binding else uuid.UUID(int=0)
                    draft = DraftOrderSession(
                        merchant_id=m_id,
                        group_id=task.group_id,
                        user_id=task.user_id,
                        raw_messages=all_messages,
                        ai_result=ai_result,
                        rounds=1,
                        version=1,
                        has_issues=has_issues,
                        origin_task_id=task.id,
                    )
                    _draft_orders[key] = draft
                else:
                    draft.origin_task_id = task.id
                    draft.ai_result = ai_result
                    draft.has_issues = has_issues
                    if binding:
                        draft.merchant_id = binding.merchant_id
                    _touch_draft(draft, increase_round=True, raw_text="[图片订单附加]")

                _schedule_draft_finalize(task.group_id, task.user_id)

                reply_body = "\n\n".join(store_parts)


                if has_issues:
                    summary = f"共 {total} 项，已匹配 {n_ok} 项"
                    if n_fuzzy: summary += f"，待确认 {n_fuzzy} 项"
                    if n_warn: summary += f"，未匹配 {n_warn} 项"
                    if n_q: summary += f"，缺数量 {n_q} 项"
                    reply = reply_body + f"\n---\n{summary}\n发现商品未匹配或信息不全，请继续修改。若需强制提交这些商品，请直接回复「确认」。"
                else:
                    summary_ok = f"共 {total} 项，全部匹配成功"
                    reply = reply_body + f"\n---\n{summary_ok}\n订单已创建，回复\"确认\"提交或继续修改。"

                try:
                    await save_message(db, task.group_id, task.user_id, "assistant", reply)
                    await notify_wechat_group(
                        session=task.group_id,
                        content=reply,
                        at=[task.user_id] if task.user_id else None,
                    )
                except Exception:
                    logger.warning("Failed to send reply to WeChat for task %s", task_id)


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
                        error_msg = "图片解析遇到问题，请重新发送。"
                        
                        # Save bot reply to chat history FIRST for the test agent
                        from app.services.context_service import save_message
                        await save_message(db, group_id_copy, user_id_copy, "assistant", error_msg)

                        await notify_wechat_group(
                            session=group_id_copy,
                            content=error_msg,
                            at=[user_id_copy] if user_id_copy else None,
                        )
                    except Exception:
                        pass


                        pass


