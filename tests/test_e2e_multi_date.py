"""E2E test: send multi-date order text via webhook, wait for AI parsing, print result."""
import asyncio
import json
import sys
import os
import uuid
import time

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "backend", ".env"))

BASE_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")

MULTI_DATE_TEXT = """幼儿一周食材验收单数据核对单 肉类

日期      名称（幼儿）         数量     单位    备注
1月19日   精瘦肉              20.00    斤      送货单
1月19日   鸭肉                61.00    斤      砍50斤
1月19日   牛肉                20.00    斤      送货单
1月19日   精瘦肉              18.00    斤      送货单
1月20日   新鲜鸡中亦(按520个配送) 48.30   斤      送货单
1月20日   海虾（大只的）       65.00    斤      送货单
1月20日   排骨（排骨头另外）    20.00    斤      砍10斤
1月20日   精瘦肉              20.00    斤      送货单
1月20日   精瘦肉              13.00    斤      送货单
1月21日   精瘦肉              13.00    斤      送货单
1月21日   精瘦肉              20.00    斤      送货单"""


async def main():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30) as client:
        # 1. Login to get auth token
        print("1. Logging in...")
        try:
            login_resp = await client.post("/api/v1/auth/login", json={
                "username": "admin",
                "password": "test123456",
            })
            if login_resp.status_code != 200:
                # Try register
                print("   Login failed, trying to register...")
                reg_resp = await client.post("/api/v1/auth/register", json={
                    "username": "testadmin",
                    "password": "test123456",
                    "merchant_name": "Test Merchant",
                    "display_name": "Admin",
                })
                if reg_resp.status_code in (200, 201):
                    token = reg_resp.json()["access_token"]
                    print(f"   Registered, token: {token[:20]}...")
                else:
                    print(f"   Register failed: {reg_resp.status_code} {reg_resp.text[:200]}")
                    return
            else:
                token = login_resp.json()["access_token"]
                print(f"   Logged in, token: {token[:20]}...")
        except Exception as e:
            print(f"   Auth error: {e}")
            return

        headers = {"Authorization": f"Bearer {token}"}

        # 2. Find a group binding
        print("\n2. Finding group bindings...")
        groups_resp = await client.get("/api/v1/merchant/groups", headers=headers)
        if groups_resp.status_code != 200:
            print(f"   Failed: {groups_resp.status_code} {groups_resp.text[:200]}")
            # Create a test group binding
            print("   Creating test group binding...")
            create_resp = await client.post("/api/v1/merchant/groups", headers=headers, json={
                "wx_group_id": "test-multi-date-group",
                "group_name": "Test Multi-Date Group",
                "gm_customer_id": "test_customer",
            })
            if create_resp.status_code in (200, 201):
                group_id = "test-multi-date-group"
                print(f"   Created group binding: {group_id}")
            else:
                print(f"   Create failed: {create_resp.status_code} {create_resp.text[:200]}")
                return
        else:
            groups = groups_resp.json()
            if not groups:
                print("   No groups found, creating one...")
                create_resp = await client.post("/api/v1/merchant/groups", headers=headers, json={
                    "wx_group_id": "test-multi-date-group",
                    "group_name": "Test Multi-Date Group",
                    "gm_customer_id": "test_customer",
                })
                if create_resp.status_code in (200, 201):
                    group_id = "test-multi-date-group"
                else:
                    print(f"   Failed: {create_resp.status_code}")
                    return
            else:
                group_id = groups[0]["wx_group_id"] if isinstance(groups, list) else groups.get("items", [{}])[0].get("wx_group_id", "")
                print(f"   Using group: {group_id}")

        # 3. Send webhook message
        event_id = str(uuid.uuid4())
        print(f"\n3. Sending webhook message (event_id={event_id[:8]}...)...")
        webhook_resp = await client.post("/api/v1/webhook/message", json={
            "event_id": event_id,
            "group_id": group_id,
            "user_id": "test-user",
            "message_type": "text",
            "content": MULTI_DATE_TEXT,
            "timestamp": "2026-02-24T05:00:00+08:00",
        })
        print(f"   Status: {webhook_resp.status_code}")
        webhook_data = webhook_resp.json()
        print(f"   Response: {json.dumps(webhook_data, ensure_ascii=False)}")

        if webhook_resp.status_code not in (200, 201):
            print("   Webhook failed!")
            return

        task_id = webhook_data.get("task_id", "")
        print(f"   Task ID: {task_id}")

        # 4. Poll for AI parsing completion
        print("\n4. Waiting for AI parsing...")
        for attempt in range(30):
            await asyncio.sleep(2)
            task_resp = await client.get(f"/api/v1/tasks/{task_id}", headers=headers)
            if task_resp.status_code != 200:
                print(f"   Poll failed: {task_resp.status_code}")
                continue
            task_data = task_resp.json()
            status = task_data.get("status", "")
            ai_result = task_data.get("ai_result_json")
            print(f"   [{attempt*2}s] status={status}, has_ai_result={ai_result is not None}")

            if ai_result is not None:
                print("\n5. AI Parsing Complete!")
                print(f"   Status: {status}")

                date_groups = ai_result.get("date_groups") or []
                stores = ai_result.get("stores") or []
                items = ai_result.get("items") or []

                if date_groups:
                    print(f"   date_groups: {len(date_groups)} groups")
                    for i, g in enumerate(date_groups):
                        d = g.get("receive_date", "?")
                        s = g.get("store_name", "?")
                        n = len(g.get("items", []))
                        print(f"     Group {i}: {d} / {s} ({n} items)")
                        for item in g.get("items", []):
                            print(f"       - {item.get('raw_name')}: {item.get('quantity')} {item.get('unit', '')}")
                elif stores:
                    print(f"   stores: {len(stores)} (legacy)")
                else:
                    print(f"   flat items: {len(items)}")

                print(f"\n   receive_date: {ai_result.get('receive_date')}")
                print(f"\n   >> Open in frontend: http://localhost:3000/tasks/{task_id}")
                return

        print("   Timeout: AI parsing did not complete in 60s")


if __name__ == "__main__":
    asyncio.run(main())
