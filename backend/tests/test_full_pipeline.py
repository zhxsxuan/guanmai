"""Full pipeline E2E test:
    Webhook → Image save → OCR → LLM parsing → SKU matching → verify results

Sends both a text message and an image message, then checks the full flow.
"""
import asyncio
import json
import time
import sys
import os
from http.server import HTTPServer, SimpleHTTPRequestHandler
import threading

sys.path.insert(0, ".")

import httpx

BACKEND = "http://localhost:8000"
MERCHANT_ID = None  # will be fetched

# ── 1. Setup: get a merchant_id ──────────────────────────────────────

async def get_test_group_id() -> str:
    """Get a bound group_id from DB for testing."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from app.config import settings

    engine = create_async_engine(settings.database_url)
    S = async_sessionmaker(engine, expire_on_commit=False)
    async with S() as db:
        result = await db.execute(text("SELECT wx_group_id FROM group_bindings LIMIT 1"))
        row = result.fetchone()
        await engine.dispose()
        if row:
            return str(row[0])
    raise RuntimeError("No group bindings found — create one first")


# ── 2. Serve a test image ────────────────────────────────────────────

def start_image_server(port=9876):
    """Start a simple HTTP server to serve test images."""
    static_dir = os.path.join(os.path.dirname(__file__), "test_data")
    os.makedirs(static_dir, exist_ok=True)

    # Create a test image with Chinese text (food order)
    try:
        from PIL import Image, ImageDraw, ImageFont

        # Use Windows system Chinese font
        font = None
        for font_name in ["msyh.ttc", "simsun.ttc", "simhei.ttf"]:
            font_path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", font_name)
            if os.path.exists(font_path):
                font = ImageFont.truetype(font_path, 24)
                break
        if font is None:
            font = ImageFont.load_default()

        img = Image.new("RGB", (400, 380), "white")
        draw = ImageDraw.Draw(img)

        items = [
            "今日订单",
            "白菜 30斤",
            "土豆 50斤",
            "牛柳 10斤",
            "豆腐 20斤",
            "西红柿 15斤",
            "青椒 8斤",
            "鸡蛋 5斤",
        ]

        y = 15
        for item in items:
            draw.text((30, y), item, fill="black", font=font)
            y += 42

        img_path = os.path.join(static_dir, "pipeline_test.png")
        img.save(img_path)
        print(f"  Created test image: {img_path}")
    except ImportError:
        print("  WARNING: Pillow not installed, using existing image if available")

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=static_dir, **kwargs)
        def log_message(self, format, *args):
            pass  # quiet

    server = HTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


# ── 3. Send webhook messages ─────────────────────────────────────────

async def send_text_webhook(group_id: str) -> dict:
    """Send a text order via webhook."""
    import uuid
    from datetime import datetime, timezone
    async with httpx.AsyncClient(trust_env=False, timeout=10) as c:
        payload = {
            "event_id": str(uuid.uuid4()),
            "group_id": group_id,
            "user_id": "test_user_pipeline",
            "message_type": "text",
            "content": "白菜 30斤\n土豆 50斤\n牛柳 10斤\n豆腐 20斤",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        r = await c.post(f"{BACKEND}/api/v1/webhook/message", json=payload)
        r.raise_for_status()
        return r.json()


async def send_image_webhook(group_id: str) -> dict:
    """Send an image order via webhook."""
    import uuid
    from datetime import datetime, timezone
    async with httpx.AsyncClient(trust_env=False, timeout=10) as c:
        payload = {
            "event_id": str(uuid.uuid4()),
            "group_id": group_id,
            "user_id": "test_user_pipeline",
            "message_type": "image",
            "media_url": "http://127.0.0.1:9876/pipeline_test.png",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        r = await c.post(f"{BACKEND}/api/v1/webhook/message", json=payload)
        r.raise_for_status()
        return r.json()


# ── 4. Poll for task completion ──────────────────────────────────────

async def wait_for_task(task_id: str, timeout: int = 60) -> dict:
    """Wait for a task to be parsed by polling."""
    from sqlalchemy import text as sql_text
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from app.config import settings

    engine = create_async_engine(settings.database_url)
    S = async_sessionmaker(engine, expire_on_commit=False)

    start = time.time()
    while time.time() - start < timeout:
        async with S() as db:
            result = await db.execute(
                sql_text("SELECT status, ai_result_json, raw_media_url, raw_text FROM order_tasks WHERE id = :id"),
                {"id": task_id},
            )
            row = result.fetchone()
            if row and row[1] is not None:  # ai_result_json is populated
                await engine.dispose()
                return {
                    "status": row[0],
                    "ai_result_json": row[1],
                    "raw_media_url": row[2],
                    "raw_text": row[3],
                }
        await asyncio.sleep(2)

    await engine.dispose()
    raise TimeoutError(f"Task {task_id} not completed within {timeout}s")


# ── 5. Main test flow ────────────────────────────────────────────────

async def main():
    print("=" * 60)
    print("  FULL PIPELINE E2E TEST")
    print("=" * 60)

    # Setup
    group_id = await get_test_group_id()
    print(f"\n[0] Using group_id: {group_id}")

    server = start_image_server(9876)
    print("[0] Image server started on :9876")

    # ── Test 1: Text message ──────────────────────────────────────
    print("\n" + "─" * 60)
    print("TEST 1: Text → AI Parse → SKU Match")
    print("─" * 60)

    text_result = await send_text_webhook(group_id)
    task_id_text = text_result["task_id"]
    print(f"  [1.1] Webhook accepted: task_id={task_id_text}")

    print("  [1.2] Waiting for AI parsing + SKU matching...")
    task_data = await wait_for_task(task_id_text, timeout=60)
    items = task_data["ai_result_json"].get("items", [])
    print(f"  [1.3] Parsed {len(items)} items:")

    for item in items:
        name = item.get("raw_name", "?")
        qty = item.get("quantity", "?")
        unit = item.get("unit", "?")
        sku_id = item.get("suggest_sku_id", "-")
        sku_name = item.get("suggest_sku_name", "-")
        conf = item.get("confidence", 0)
        print(f"        {name:8s} {qty:>5} {unit:3s} → {sku_name or '-':12s} [{sku_id or '-':12s}] conf={conf:.2f}")

    text_matched = sum(1 for i in items if i.get("suggest_sku_id"))
    print(f"  [1.4] Matched: {text_matched}/{len(items)}")

    # ── Test 2: Image message ─────────────────────────────────────
    print("\n" + "─" * 60)
    print("TEST 2: Image → Save → OCR → AI Parse → SKU Match")
    print("─" * 60)

    img_result = await send_image_webhook(group_id)
    task_id_img = img_result["task_id"]
    print(f"  [2.1] Webhook accepted: task_id={task_id_img}")

    print("  [2.2] Waiting for image save + OCR + AI parsing + SKU matching...")
    task_data_img = await wait_for_task(task_id_img, timeout=90)

    # Check image saved locally
    media_url = task_data_img.get("raw_media_url", "")
    img_saved = media_url.startswith("/static/images/")
    print(f"  [2.3] Image saved locally: {'YES' if img_saved else 'NO'} ({media_url})")

    if img_saved:
        img_file = os.path.join(os.path.dirname(__file__), "..", media_url.lstrip("/"))
        img_exists = os.path.exists(img_file)
        print(f"  [2.4] Image file exists on disk: {'YES' if img_exists else 'NO'}")

    items_img = task_data_img["ai_result_json"].get("items", [])
    print(f"  [2.5] OCR + AI parsed {len(items_img)} items:")

    for item in items_img:
        name = item.get("raw_name", "?")
        qty = item.get("quantity", "?")
        unit = item.get("unit", "?")
        sku_id = item.get("suggest_sku_id", "-")
        sku_name = item.get("suggest_sku_name", "-")
        conf = item.get("confidence", 0)
        print(f"        {name:8s} {qty:>5} {unit:3s} → {sku_name or '-':12s} [{sku_id or '-':12s}] conf={conf:.2f}")

    img_matched = sum(1 for i in items_img if i.get("suggest_sku_id"))
    print(f"  [2.6] Matched: {img_matched}/{len(items_img)}")

    # ── Test 3: Frontend display check ────────────────────────────
    print("\n" + "─" * 60)
    print("TEST 3: Frontend Image URL")
    print("─" * 60)

    if img_saved:
        full_url = f"http://localhost:8000{media_url}"
        async with httpx.AsyncClient(trust_env=False, timeout=5) as c:
            r = await c.get(full_url)
            print(f"  [3.1] GET {full_url} → {r.status_code}")
            print(f"  [3.2] Content-Type: {r.headers.get('content-type', '?')}")
            print(f"  [3.3] Size: {len(r.content)} bytes")
    else:
        print("  SKIP: image not saved locally")

    # ── Summary ───────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    print(f"  Text pipeline:  {len(items)} items parsed, {text_matched} matched")
    print(f"  Image pipeline: {len(items_img)} items parsed, {img_matched} matched")
    print(f"  Image saved:    {'YES' if img_saved else 'NO'}")
    print(f"  Frontend URL:   {'OK' if img_saved else 'FAIL'}")

    all_ok = len(items) >= 3 and text_matched >= 2 and img_saved
    print(f"\n  RESULT: {'SUCCESS' if all_ok else 'NEEDS REVIEW'}")
    print("=" * 60)

    # Frontend link
    print(f"\n  View text task:  http://localhost:3000/tasks/{task_id_text}")
    print(f"  View image task: http://localhost:3000/tasks/{task_id_img}")

    server.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
