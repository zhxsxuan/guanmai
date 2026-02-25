"""Test: multi-date Vision LLM parsing with the new MULTI_GROUP_PROMPT.

Usage:
    python -m tests.test_multi_date_vision [image_path]

If no image_path is provided, uses the default test image.
"""
import asyncio
import base64
import json
import os
import sys

from dotenv import load_dotenv

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

from app.services.ai_service import SYSTEM_PROMPT, MULTI_GROUP_PROMPT, _parse_llm_json
from app.config import settings


async def test_multi_date_image(img_path: str) -> None:
    import httpx

    if not os.path.exists(img_path):
        print(f"ERROR: Image not found: {img_path}")
        return

    with open(img_path, "rb") as f:
        img_bytes = f.read()

    ext = os.path.splitext(img_path)[1].lower()
    media_type = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                  ".webp": "image/webp"}.get(ext, "image/jpeg")

    b64_data = base64.b64encode(img_bytes).decode()
    data_uri = f"data:{media_type};base64,{b64_data}"

    api_key = settings.llm_api_key
    api_base = settings.llm_api_base_url
    model = settings.ocr_model or settings.llm_model

    print(f"Image: {img_path} ({len(img_bytes)} bytes)")
    print(f"Model: {model}")
    print(f"API Base: {api_base}")
    print(f"System prompt includes MULTI_GROUP_PROMPT: {'date_groups' in MULTI_GROUP_PROMPT}")
    print()
    print("Calling Vision LLM...")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT + "\n\n" + MULTI_GROUP_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请从这张图片中提取所有订购商品信息。注意：如果图片包含多个日期的数据，请按日期分组输出 date_groups。"},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ],
        "temperature": 0.1,
        "max_tokens": 8000,
    }

    async with httpx.AsyncClient(timeout=180.0) as client:
        response = await client.post(
            f"{api_base}/chat/completions",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        result = response.json()

    raw_content = result["choices"][0]["message"]["content"]
    print(f"\n{'='*60}")
    print("RAW LLM RESPONSE:")
    print(f"{'='*60}")
    print(raw_content[:3000])

    parsed = _parse_llm_json(raw_content)
    print(f"\n{'='*60}")
    print("PARSED JSON:")
    print(f"{'='*60}")
    print(json.dumps(parsed, ensure_ascii=False, indent=2)[:3000])

    # Analyze result
    print(f"\n{'='*60}")
    print("ANALYSIS:")
    print(f"{'='*60}")

    date_groups = parsed.get("date_groups", [])
    stores = parsed.get("stores", [])
    items = parsed.get("items", [])

    if date_groups:
        print(f"✅ date_groups found: {len(date_groups)} groups")
        for i, g in enumerate(date_groups):
            print(f"  Group {i}: date={g.get('receive_date')}, store={g.get('store_name')}, items={len(g.get('items', []))}")
            for item in g.get("items", [])[:3]:
                print(f"    - {item.get('raw_name')}: {item.get('quantity')} {item.get('unit', '')}")
            if len(g.get("items", [])) > 3:
                print(f"    ... and {len(g['items']) - 3} more")
    elif stores:
        print(f"⚠️ Legacy stores found (no date_groups): {len(stores)} stores")
    elif items:
        print(f"⚠️ Legacy flat items (no grouping): {len(items)} items")
    else:
        print("❌ No items parsed")

    print(f"\nreceive_date (global): {parsed.get('receive_date')}")
    print(f"receive_time (global): {parsed.get('receive_time')}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        image_path = sys.argv[1]
    else:
        # Default: use a sample image from operator saved files
        image_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "backend", "tests", "test_images", "food_order.png"
        )
    asyncio.run(test_multi_date_image(image_path))
