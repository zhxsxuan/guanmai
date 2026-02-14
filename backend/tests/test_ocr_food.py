"""Create a test image that simulates a Chinese food order, then test OCR E2E."""
import json
import time
import urllib.request
import urllib.error
import uuid
import os
import http.server
import threading

# ── Step 1: Create a food order image with PIL ───────────────────────
from PIL import Image, ImageDraw, ImageFont

def create_food_order_image(output_path):
    """Create a realistic-looking food order list image."""
    width, height = 600, 500
    img = Image.new("RGB", (width, height), "#FFFDF0")  # cream background
    draw = ImageDraw.Draw(img)

    # Try to use a Chinese font
    font_paths = [
        "C:/Windows/Fonts/msyh.ttc",      # 微软雅黑
        "C:/Windows/Fonts/simsun.ttc",     # 宋体
        "C:/Windows/Fonts/simhei.ttf",     # 黑体
        "C:/Windows/Fonts/msyhbd.ttc",     # 微软雅黑 Bold
    ]
    font = None
    font_large = None
    for fp in font_paths:
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 24)
                font_large = ImageFont.truetype(fp, 32)
                break
            except Exception:
                continue

    if font is None:
        font = ImageFont.load_default()
        font_large = font

    # Title
    draw.text((180, 20), "今日订菜单", fill="#333", font=font_large)
    draw.line([(40, 65), (560, 65)], fill="#999", width=2)

    # Order items
    items = [
        "白菜       30斤",
        "土豆       50斤",
        "西红柿     20斤",
        "青椒       15斤",
        "豆腐       10盒",
        "猪肉(五花)  8斤",
        "鸡蛋       3箱",
        "大蒜       5斤",
        "生姜       3斤",
        "香菜       2把",
    ]

    y = 85
    for i, item in enumerate(items):
        color = "#222"
        draw.text((60, y), f"{i+1}. {item}", fill=color, font=font)
        y += 38

    # Footer
    draw.line([(40, y + 5), (560, y + 5)], fill="#999", width=2)
    draw.text((60, y + 15), "张经理 2026-02-14", fill="#666", font=font)

    img.save(output_path)
    print(f"Image saved: {output_path}")


# ── Step 2: Serve image locally ──────────────────────────────────────

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # suppress logs

def start_file_server(directory, port=9999):
    os.chdir(directory)
    server = http.server.HTTPServer(("0.0.0.0", port), QuietHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


# ── Step 3: End-to-end test ──────────────────────────────────────────

BASE = "http://localhost:8000/api/v1"

def main():
    print("=== Food Order OCR E2E Test ===\n")

    # 1. Create image
    img_dir = os.path.join(os.path.dirname(__file__), "test_images")
    os.makedirs(img_dir, exist_ok=True)
    img_path = os.path.join(img_dir, "food_order.png")
    create_food_order_image(img_path)

    # 2. Serve via local HTTP
    server = start_file_server(img_dir, port=9999)
    image_url = "http://127.0.0.1:9999/food_order.png"
    print(f"Serving at: {image_url}")

    # Verify accessible
    resp = urllib.request.urlopen(image_url)
    print(f"Image accessible: {resp.status}, {len(resp.read())} bytes\n")

    # 3. Login
    token = json.loads(urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/auth/login",
        data=json.dumps({"username": "admin1", "password": "test123"}).encode(),
        headers={"Content-Type": "application/json"}
    )).read().decode())["access_token"]

    try:
        urllib.request.urlopen(urllib.request.Request(
            f"{BASE}/merchant/group-bindings",
            data=json.dumps({"wx_group_id": "test_group_001", "group_name": "test"}).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
        ))
    except urllib.error.HTTPError:
        pass

    # 4. Send image webhook
    event_id = str(uuid.uuid4())
    resp = urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/webhook/message",
        data=json.dumps({
            "event_id": event_id,
            "group_id": "test_group_001",
            "user_id": "zhang_manager",
            "message_type": "image",
            "content": "",
            "media_url": image_url,
            "timestamp": "2026-02-14T08:30:00+08:00",
        }).encode(),
        headers={"Content-Type": "application/json"}
    ))
    result = json.loads(resp.read().decode())
    task_id = result["task_id"]
    print(f"Task created: {task_id}")
    print("Waiting 30s for OCR + LLM...\n")
    time.sleep(30)

    # 5. Check result
    resp = urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/tasks/{task_id}",
        headers={"Authorization": f"Bearer {token}"}
    ))
    task = json.loads(resp.read().decode())
    print(f"Status: {task['status']}")

    if task.get("raw_text"):
        print(f"\n--- OCR Text ---")
        print(task["raw_text"][:500])

    ai = task.get("ai_result_json")
    if ai and ai.get("items"):
        print(f"\n--- AI Parsed {len(ai['items'])} items ---")
        for item in ai["items"]:
            name = item.get("raw_name", "?")
            qty = item.get("quantity", "?")
            unit = item.get("unit", "?")
            note = item.get("note", "")
            extra = f" ({note})" if note else ""
            print(f"  {name} {qty}{unit}{extra}")
        print("\nSUCCESS!")
    else:
        print("\nAI Result: (empty - check server logs)")

    if task.get("error_message"):
        print(f"\nError: {task['error_message']}")

    server.shutdown()


if __name__ == "__main__":
    main()
