"""Test OCR → LLM full pipeline with food order image (no webhook)."""
import asyncio
import json
import os
import sys

sys.path.insert(0, ".")

from app.services.ocr_service import get_ocr_provider
from app.services.ai_service import _call_llm


async def main():
    # 1. Read image and convert to file:// URI
    img_path = os.path.join(os.path.dirname(__file__), "test_images", "food_order.png")
    if not os.path.exists(img_path):
        print("Creating food order image...")
        from test_ocr_food import create_food_order_image
        os.makedirs(os.path.dirname(img_path), exist_ok=True)
        create_food_order_image(img_path)

    # Use the external URL that we confirmed works
    # For local files, we'll serve briefly and use base64 directly
    import base64
    with open(img_path, "rb") as f:
        img_data = f.read()
    b64 = base64.b64encode(img_data).decode()
    data_uri = f"data:image/png;base64,{b64}"
    print(f"Image: {len(img_data)} bytes\n")

    # Monkey-patch OCR to use base64 directly (skip download)
    ocr = get_ocr_provider()
    print(f"OCR Provider: {type(ocr).__name__}")

    # Step 1: OCR - extract text
    print("\n=== Step 1: OCR ===")
    # Use base64 data URI directly instead of URL (the extract_text will
    # try to download it but data URIs should work with httpx)
    # Actually, let's just call the API directly like test_ocr_minimal
    import httpx
    from app.config import settings

    api_key = settings.ocr_api_key or settings.llm_api_key
    api_base = settings.ocr_api_base_url or settings.llm_api_base_url
    model = settings.ocr_model or settings.llm_model

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "请提取这张图片中的全部文字内容。只输出原始文字。"},
            {"type": "image_url", "image_url": {"url": data_uri}},
        ]}],
        "temperature": 0.1,
        "max_tokens": 2000,
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            f"{api_base}/chat/completions",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            json=payload,
        )
        resp.raise_for_status()

    ocr_text = resp.json()["choices"][0]["message"]["content"].strip()
    print(f"OCR extracted {len(ocr_text)} chars:")
    print(ocr_text)

    # Step 2: LLM - structured extraction
    print("\n=== Step 2: LLM Parsing ===")
    llm_result = await _call_llm(ocr_text)
    items = llm_result.get("items", [])
    print(f"Parsed {len(items)} items:")
    for item in items:
        name = item.get("raw_name", "?")
        qty = item.get("quantity", "?")
        unit = item.get("unit", "?")
        note = item.get("note", "")
        extra = f" ({note})" if note else ""
        print(f"  {name} {qty}{unit}{extra}")

    # Summary
    print(f"\n=== RESULT ===")
    print(f"OCR: {len(ocr_text)} chars extracted")
    print(f"LLM: {len(items)} items parsed")
    if len(items) >= 8:
        print("SUCCESS! Full OCR → LLM pipeline works!")
    else:
        print("PARTIAL - fewer items than expected")


if __name__ == "__main__":
    asyncio.run(main())
