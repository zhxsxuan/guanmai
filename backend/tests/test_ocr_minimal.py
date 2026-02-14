"""Minimal OCR test: base64 image → xAI vision API."""
import asyncio
import base64
import json
import os
import sys

sys.path.insert(0, ".")

import httpx
from app.config import settings


async def main():
    # Read image
    img_path = os.path.join(os.path.dirname(__file__), "test_images", "food_order.png")
    if not os.path.exists(img_path):
        print("Run test_ocr_food.py first to create the image")
        return

    with open(img_path, "rb") as f:
        img_data = f.read()

    b64 = base64.b64encode(img_data).decode()
    data_uri = f"data:image/png;base64,{b64}"
    print(f"Image: {len(img_data)} bytes, base64: {len(b64)} chars")

    api_key = settings.ocr_api_key or settings.llm_api_key
    api_base = settings.ocr_api_base_url or settings.llm_api_base_url
    model = settings.ocr_model or settings.llm_model
    print(f"Model: {model}")
    print(f"API: {api_base}")

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请提取这张图片中的全部文字内容。只输出原始文字。"},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            }
        ],
        "temperature": 0.1,
        "max_tokens": 2000,
    }

    print("Calling API...")
    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            resp = await client.post(
                f"{api_base}/chat/completions",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                json=payload,
            )
            print(f"Status: {resp.status_code}")
            if resp.status_code >= 400:
                print(f"Error body: {resp.text[:500]}")
            else:
                result = resp.json()
                text = result["choices"][0]["message"]["content"]
                print(f"\nOCR Result:\n{text}")
        except Exception as e:
            print(f"Exception: {type(e).__name__}: {e}")


asyncio.run(main())
