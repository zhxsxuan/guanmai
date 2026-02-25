"""Sync SKUs from Guanmai and retest multi-date order with SKU matching."""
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


async def main():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=60) as client:
        # 1. Login
        print("1. Logging in...")
        r = await client.post("/api/v1/auth/login", json={"username": "testadmin", "password": "test123456"})
        token = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        print("   OK")

        # 2. Check Guanmai customers
        print("\n2. Fetching Guanmai customers...")
        try:
            cust_resp = await client.get("/api/v1/sku/gm-customers", headers=headers)
            if cust_resp.status_code == 200:
                cust_data = cust_resp.json()
                customers = cust_data.get("customers", [])
                print(f"   Found {len(customers)} customers from Guanmai")
                for c in customers[:10]:
                    print(f"     {c['customer_id']}: {c['customer_name']}  (synced: {c['sku_synced_count']})")
                
                if customers:
                    # Use the first customer for sync test
                    test_cid = customers[0]["customer_id"]
                    print(f"\n   Will sync SKUs for customer: {test_cid} ({customers[0]['customer_name']})")
                else:
                    print("   No customers found, trying global sync...")
                    test_cid = ""
            else:
                print(f"   Failed: {cust_resp.status_code} {cust_resp.text[:200]}")
                test_cid = ""
        except Exception as e:
            print(f"   Error: {e}")
            test_cid = ""

        # 3. Sync SKUs
        print(f"\n3. Syncing SKUs{f' for customer {test_cid}' if test_cid else ' (global)'}...")
        sync_resp = await client.post(
            f"/api/v1/sku/sync?customer_id={test_cid}" if test_cid else "/api/v1/sku/sync",
            headers=headers,
        )
        print(f"   Status: {sync_resp.status_code}")
        sync_data = sync_resp.json()
        print(f"   Result: {json.dumps(sync_data, ensure_ascii=False)}")

        if sync_data.get("synced", 0) == 0:
            print("   No SKUs synced. Cannot test SKU matching.")
            return

        # 4. Update the test group binding with the real customer_id
        if test_cid:
            print(f"\n4. Updating test group binding with customer_id={test_cid}...")
            # Get existing group binding
            groups_resp = await client.get("/api/v1/merchant/groups", headers=headers)
            groups = groups_resp.json()
            test_group = next((g for g in groups if g["wx_group_id"] == "test-multi-date-group"), None)
            if test_group:
                update_resp = await client.put(
                    f"/api/v1/merchant/groups/{test_group['id']}",
                    headers=headers,
                    json={
                        "gm_customer_id": test_cid,
                        "gm_customer_name": customers[0]["customer_name"] if customers else "",
                    },
                )
                print(f"   Status: {update_resp.status_code}")
                if update_resp.status_code == 200:
                    print(f"   Updated group binding customer_id to {test_cid}")
                else:
                    print(f"   Response: {update_resp.text[:200]}")
            else:
                print("   Test group not found, cannot update")

        # 5. Send a new multi-date order to test SKU matching
        print("\n5. Sending new multi-date order for SKU matching test...")

        MULTI_DATE_TEXT = """配送计划表

2月25日:
  精瘦肉 30斤
  鸡翅 20斤
  青菜 50斤
  鸡蛋 5箱

2月26日:
  鸭肉 40斤
  牛肉 20斤
  白菜 60斤
  排骨 25斤"""

        event_id = str(uuid.uuid4())
        resp = await client.post("/api/v1/webhook/message", json={
            "event_id": event_id,
            "group_id": "test-multi-date-group",
            "user_id": "test-user",
            "message_type": "text",
            "content": MULTI_DATE_TEXT,
            "timestamp": "2026-02-24T05:20:00+08:00",
        })
        print(f"   Webhook status: {resp.status_code}")
        task_id = resp.json().get("task_id", "")
        print(f"   Task ID: {task_id}")

        # 6. Poll for result
        print("\n6. Waiting for AI parsing + SKU matching...")
        for attempt in range(30):
            await asyncio.sleep(2)
            t = await client.get(f"/api/v1/tasks/{task_id}", headers=headers)
            if t.status_code != 200:
                continue
            task = t.json()
            ai = task.get("ai_result_json")
            if ai is not None:
                print(f"   [{attempt*2}s] AI complete!")
                dg = ai.get("date_groups") or []
                if dg:
                    print(f"   {len(dg)} date_groups:")
                    has_sku = False
                    for i, g in enumerate(dg):
                        print(f"     [{i}] {g.get('receive_date')} / {g.get('store_name')}")
                        for item in g.get("items", []):
                            sid = item.get("suggest_sku_id")
                            sname = item.get("suggest_sku_name")
                            conf = item.get("confidence", 0)
                            raw = item.get("raw_name")
                            if sid:
                                has_sku = True
                            print(f"         {raw} -> sku_id={sid}  sku_name={sname}  conf={conf}")
                    if has_sku:
                        print("\n   PASS: SKU matching is working with date_groups!")
                    else:
                        print("\n   WARN: No SKU IDs matched. SKU names may not match the test items.")
                else:
                    items = ai.get("items", [])
                    for item in items[:5]:
                        print(f"   {item.get('raw_name')} -> sku_id={item.get('suggest_sku_id')}  conf={item.get('confidence')}")

                print(f"\n   >> Frontend: http://localhost:3000/tasks/{task_id}")
                return
            print(f"   [{attempt*2}s] waiting...")
        print("   Timeout!")


if __name__ == "__main__":
    asyncio.run(main())
