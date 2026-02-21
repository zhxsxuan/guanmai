"""Quick test: call vision LLM directly with a food order image."""
import base64
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

IMG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "static", "images",
    "b9eaec11-f9c3-4ec5-b8a3-22ccc123c771.jpg",
)

SYSTEM_PROMPT = (
    "你是一个专业的订单解析助手。你的任务是从用户发来的微信消息中，提取出订购商品的结构化信息。\n"
    '请严格输出JSON格式：{"items":[{"raw_name":"商品名","quantity":数量,"unit":"单位","note":"备注"}]}\n'
    "保留原始名称，不要修改或标准化商品名。"
)

API_KEY = os.environ["LLM_API_KEY"]
API_BASE = os.environ.get("LLM_API_BASE_URL", "https://api.x.ai/v1")
MODEL = os.environ.get("OCR_MODEL", os.environ.get("LLM_MODEL", "grok-4-0709"))

with open(IMG_PATH, "rb") as f:
    b64 = base64.b64encode(f.read()).decode()

print(f"Image size: {len(b64)} base64 chars")
print(f"Model: {MODEL}")
print("Calling vision LLM...")

resp = httpx.post(
    f"{API_BASE}/chat/completions",
    headers={
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    },
    json={
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请从这张图片中提取所有订购商品信息。"},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
        "temperature": 0.1,
        "max_tokens": 4000,
    },
    timeout=180,
)

print(f"Status: {resp.status_code}")
result = resp.json()
content = result["choices"][0]["message"]["content"]
print(f"\n--- Vision LLM Response ---\n{content[:2000]}")
