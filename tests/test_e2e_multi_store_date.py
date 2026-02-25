"""E2E test: multi-store + multi-date order text via webhook."""
import asyncio
import json
import os
import sys
import uuid

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "backend", ".env"))

BASE_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")

# Multi-store + multi-date: food delivery for 2 branches over 3 days
MULTI_STORE_DATE_TEXT = """配送计划表 — 柠檬店 + 草莓店

2月25日 柠檬店:
  精瘦肉 30斤
  鸡翅 20斤
  青菜 50斤

2月25日 草莓店:
  精瘦肉 15斤
  排骨 25斤
  土豆 30斤
  西红柿 20斤

2月26日 柠檬店:
  鸭肉 40斤
  牛肉 20斤
  白菜 60斤

2月26日 草莓店:
  鸡蛋 5箱
  海虾 30斤

2月27日 柠檬店:
  精瘦肉 25斤
  豆腐 15盒

2月27日 草莓店:
  精瘦肉 20斤
  鸡翅 15斤
  大蒜 10斤"""


async def main():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30) as client:
        # 1. Login
        print("1. Logging in...")
        login_resp = await client.post("/api/v1/auth/login", json={
            "username": "testadmin", "password": "test123456",
        })
        if login_resp.status_code != 200:
            print(f"   Login failed: {login_resp.status_code} {login_resp.text[:200]}")
            return
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        print(f"   OK, token: {token[:20]}...")

        # 2. Send webhook
        event_id = str(uuid.uuid4())
        print(f"\n2. Sending multi-store + multi-date text (event_id={event_id[:8]}...)...")
        resp = await client.post("/api/v1/webhook/message", json={
            "event_id": event_id,
            "group_id": "test-multi-date-group",
            "user_id": "test-user",
            "message_type": "text",
            "content": MULTI_STORE_DATE_TEXT,
            "timestamp": "2026-02-24T05:12:00+08:00",
        })
        print(f"   Status: {resp.status_code}")
        data = resp.json()
        print(f"   Response: {json.dumps(data, ensure_ascii=False)}")
        if resp.status_code not in (200, 201):
            return

        task_id = data["task_id"]
        print(f"   Task ID: {task_id}")

        # 3. Poll
        print("\n3. Waiting for AI parsing...")
        for attempt in range(30):
            await asyncio.sleep(2)
            task_resp = await client.get(f"/api/v1/tasks/{task_id}", headers=headers)
            if task_resp.status_code != 200:
                print(f"   [{attempt*2}s] poll failed: {task_resp.status_code}")
                continue
            task = task_resp.json()
            ai = task.get("ai_result_json")
            print(f"   [{attempt*2}s] status={task['status']}, has_ai={ai is not None}")

            if ai is not None:
                print(f"\n4. AI Parsing Complete!")
                dg = ai.get("date_groups") or []
                if dg:
                    print(f"   date_groups: {len(dg)} groups")
                    dates = set()
                    stores = set()
                    for i, g in enumerate(dg):
                        d = g.get("receive_date", "?")
                        s = g.get("store_name", "?")
                        n = len(g.get("items", []))
                        dates.add(d)
                        stores.add(s)
                        print(f"     [{i}] {d} / {s} ({n} items)")
                        for item in g.get("items", []):
                            print(f"         - {item.get('raw_name')}: {item.get('quantity')} {item.get('unit', '')}")
                    print(f"\n   Unique dates: {sorted(dates)}")
                    print(f"   Unique stores: {sorted(stores)}")
                    if len(dates) >= 3 and len(stores) >= 2:
                        print("   PASS: Multi-date + multi-store correctly identified!")
                    else:
                        print(f"   WARN: Expected >=3 dates and >=2 stores")
                else:
                    print(f"   No date_groups! stores={len(ai.get('stores', []))}, items={len(ai.get('items', []))}")

                print(f"\n   >> Frontend: http://localhost:3000/tasks/{task_id}")
                return

        print("   Timeout!")


if __name__ == "__main__":
    asyncio.run(main())
