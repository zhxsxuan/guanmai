"""End-to-end test: Webhook image → OCR → LLM → DB.

Uses a subprocess HTTP server to avoid uvicorn deadlock when
the background task downloads the image.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error
import uuid

BASE = "http://localhost:8000/api/v1"
IMG_PORT = 9999


def create_food_order_image(path):
    from PIL import Image, ImageDraw, ImageFont
    w, h = 600, 500
    img = Image.new("RGB", (w, h), "#FFFDF0")
    draw = ImageDraw.Draw(img)

    font = font_lg = None
    for fp in ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc",
               "C:/Windows/Fonts/simhei.ttf"]:
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 24)
                font_lg = ImageFont.truetype(fp, 32)
                break
            except Exception:
                continue
    font = font or ImageFont.load_default()
    font_lg = font_lg or font

    draw.text((180, 20), "今日订菜单", fill="#333", font=font_lg)
    draw.line([(40, 65), (560, 65)], fill="#999", width=2)
    items = [
        "白菜       30斤", "土豆       50斤", "西红柿     20斤",
        "青椒       15斤", "豆腐       10盒", "猪肉(五花)  8斤",
        "鸡蛋       3箱",  "大蒜       5斤",  "生姜       3斤",
        "香菜       2把",
    ]
    y = 85
    for i, item in enumerate(items):
        draw.text((60, y), f"{i+1}. {item}", fill="#222", font=font)
        y += 38
    draw.line([(40, y+5), (560, y+5)], fill="#999", width=2)
    draw.text((60, y+15), "张经理 2026-02-14", fill="#666", font=font)
    img.save(path)


def api(method, path, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(f"{BASE}/{path}", data=body, headers=headers,
                                method=method)
    return json.loads(urllib.request.urlopen(req).read().decode())


def main():
    print("=" * 60)
    print("  Image OCR → LLM End-to-End Test")
    print("=" * 60)

    # 1. Create image
    img_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_images")
    os.makedirs(img_dir, exist_ok=True)
    img_path = os.path.join(img_dir, "food_order.png")
    create_food_order_image(img_path)
    print(f"\n[1] Image: {os.path.getsize(img_path)} bytes")

    # 2. Start a SUBPROCESS HTTP server (separate process, avoids deadlock)
    server_proc = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(IMG_PORT),
         "--directory", img_dir, "--bind", "0.0.0.0"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(1)  # Let server start

    image_url = f"http://127.0.0.1:{IMG_PORT}/food_order.png"
    try:
        resp = urllib.request.urlopen(image_url)
        assert resp.status == 200
        print(f"[2] Serving: {image_url}")
    except Exception as e:
        print(f"[2] FAILED to serve image: {e}")
        server_proc.kill()
        return

    try:
        # 3. Login
        token = api("POST", "auth/login",
                    {"username": "testadmin", "password": "test123456"})["access_token"]
        try:
            api("POST", "merchant/group-bindings",
                {"wx_group_id": "test_group_001", "group_name": "OCR test"},
                token)
        except urllib.error.HTTPError:
            pass
        print(f"[3] Authenticated")

        # 4. Webhook
        result = api("POST", "webhook/message", {
            "event_id": str(uuid.uuid4()),
            "group_id": "test_group_001",
            "user_id": "zhang_manager",
            "message_type": "image",
            "content": "",
            "media_url": image_url,
            "timestamp": "2026-02-14T09:00:00+08:00",
        })
        task_id = result["task_id"]
        print(f"[4] Task: {task_id}")

        # 5. Poll (up to 60s)
        print(f"[5] Waiting", end="", flush=True)
        task = None
        for i in range(12):
            time.sleep(5)
            print(".", end="", flush=True)
            try:
                task = api("GET", f"task/{task_id}", token=token)
                if task.get("ai_result_json") and task["ai_result_json"].get("items"):
                    print(f" done! ({(i+1)*5}s)")
                    break
                if task.get("error_message"):
                    print(f" error! ({(i+1)*5}s)")
                    break
            except Exception:
                pass
        else:
            print(f" timeout!")
            task = api("GET", f"task/{task_id}", token=token)

        # 6. Results
        print(f"\n{'=' * 60}")
        print(f"  Status:  {task.get('status')}")
        print(f"  Error:   {task.get('error_message') or '(none)'}")

        raw_text = task.get("raw_text", "")
        if raw_text:
            print(f"\n  --- OCR Text ---")
            for line in raw_text.split("\n")[:15]:
                print(f"  | {line}")

        ai = task.get("ai_result_json")
        if ai and ai.get("items"):
            items = ai["items"]
            print(f"\n  --- AI Parsed: {len(items)} items ---")
            print(f"  {'品名':<15} {'数量':>5} {'单位'}")
            print(f"  {'-'*35}")
            for item in items:
                name = item.get("raw_name", "?")
                qty = item.get("quantity", "?")
                unit = item.get("unit", "?")
                print(f"  {name:<15} {str(qty):>5} {unit}")
            print(f"\n  SUCCESS: {len(items)} items!")
        else:
            print(f"\n  FAILED: No AI result")

    finally:
        server_proc.kill()
        server_proc.wait()


if __name__ == "__main__":
    main()
