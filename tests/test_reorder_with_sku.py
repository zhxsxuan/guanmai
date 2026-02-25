"""Update group binding and send new multi-date order for SKU matching test."""
import asyncio
import json
import uuid
import httpx


async def main():
    async with httpx.AsyncClient(base_url="http://localhost:8000", timeout=120) as c:
        r = await c.post("/api/v1/auth/login", json={"username": "testadmin", "password": "test123456"})
        token = r.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}

        # Delete old group, create with real customer_id
        gr = await c.get("/api/v1/merchant/groups", headers=h)
        for g in gr.json():
            if g["wx_group_id"] == "test-multi-date-group":
                dr = await c.delete(f"/api/v1/merchant/groups/{g['id']}", headers=h)
                print(f"Deleted old group: {dr.status_code}")
                break

        cr = await c.post("/api/v1/merchant/groups", headers=h, json={
            "wx_group_id": "test-multi-date-group",
            "group_name": "Test Multi-Date Group",
            "gm_customer_id": "S3111703",
            "gm_customer_name": "技术测试店铺02",
        })
        print(f"Created group with S3111703: {cr.status_code}")
        if cr.status_code not in (200, 201):
            print(f"Response: {cr.text[:300]}")
            return

        # Send new multi-date order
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
        print(f"\nSending multi-date order (event_id={event_id[:8]})...")
        wr = await c.post("/api/v1/webhook/message", json={
            "event_id": event_id,
            "group_id": "test-multi-date-group",
            "user_id": "test-user",
            "message_type": "text",
            "content": MULTI_DATE_TEXT,
            "timestamp": "2026-02-24T05:20:00+08:00",
        })
        print(f"Webhook: {wr.status_code}")
        task_id = wr.json().get("task_id", "")
        print(f"Task ID: {task_id}")

        # Poll
        print("\nWaiting for AI + SKU matching...")
        for attempt in range(40):
            await asyncio.sleep(2)
            t = await c.get(f"/api/v1/tasks/{task_id}", headers=h)
            if t.status_code != 200:
                continue
            task = t.json()
            ai = task.get("ai_result_json")
            if ai is not None:
                print(f"[{attempt*2}s] AI complete!")
                dg = ai.get("date_groups") or []
                if dg:
                    has_sku = False
                    for i, g in enumerate(dg):
                        print(f"\n  [{i}] {g.get('receive_date')} / {g.get('store_name')}")
                        for item in g.get("items", []):
                            sid = item.get("suggest_sku_id")
                            sname = item.get("suggest_sku_name")
                            conf = item.get("confidence", 0)
                            raw = item.get("raw_name")
                            if sid:
                                has_sku = True
                            mark = "OK" if sid else "MISS"
                            print(f"    [{mark}] {raw} -> sku={sid or '-'}  name={sname or '-'}  conf={conf:.2f}")
                    if has_sku:
                        print("\nSKU matching is working with date_groups!")
                    else:
                        print("\nNo SKUs matched. The test items may not be in the catalog.")
                else:
                    items = ai.get("items", [])
                    for item in items[:5]:
                        print(f"  {item.get('raw_name')} -> {item.get('suggest_sku_id')}")

                print(f"\nFrontend: http://localhost:3000/tasks/{task_id}")
                return
            if attempt % 5 == 0:
                print(f"  [{attempt*2}s] waiting...")

        print("Timeout!")


if __name__ == "__main__":
    asyncio.run(main())
