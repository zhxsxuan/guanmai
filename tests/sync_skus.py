"""Sync SKUs from Guanmai for the first available customer, then update group binding."""
import asyncio
import json
import httpx


async def main():
    async with httpx.AsyncClient(base_url="http://localhost:8000", timeout=300) as c:
        # Login
        r = await c.post("/api/v1/auth/login", json={"username": "testadmin", "password": "test123456"})
        token = r.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        print("Logged in OK")

        # List GM customers
        cr = await c.get("/api/v1/sku/gm-customers", headers=h)
        customers = cr.json().get("customers", [])
        print(f"\nGuanmai customers ({len(customers)}):")
        for cu in customers[:10]:
            cid = cu["customer_id"]
            cname = cu["customer_name"]
            synced = cu["sku_synced_count"]
            print(f"  {cid}: {cname}  (synced: {synced})")

        if not customers:
            print("No customers found!")
            return

        # Pick first customer
        target = customers[0]
        cid = target["customer_id"]
        cname = target["customer_name"]
        print(f"\nSyncing SKUs for: {cid} ({cname})...")

        sr = await c.post(f"/api/v1/sku/sync?customer_id={cid}", headers=h)
        print(f"Sync status: {sr.status_code}")
        print(f"Result: {json.dumps(sr.json(), ensure_ascii=False)}")

        # Update group binding
        print(f"\nUpdating test group binding with customer_id={cid}...")
        gr = await c.get("/api/v1/merchant/groups", headers=h)
        groups = gr.json()
        test_group = None
        for g in groups:
            if g["wx_group_id"] == "test-multi-date-group":
                test_group = g
                break

        if test_group:
            ur = await c.put(
                f"/api/v1/merchant/groups/{test_group['id']}",
                headers=h,
                json={"gm_customer_id": cid, "gm_customer_name": cname},
            )
            print(f"Update status: {ur.status_code}")
            if ur.status_code == 200:
                print(f"Group binding updated: customer_id={cid}")
            else:
                print(f"Update response: {ur.text[:300]}")
        else:
            print("Test group not found!")

        # Verify SKU count
        skus = await c.get(f"/api/v1/sku/list?customer_id={cid}&page_size=5", headers=h)
        data = skus.json()
        print(f"\nSKUs for customer {cid}: total={data.get('total', '?')}")
        for item in data.get("items", [])[:5]:
            print(f"  {item['gm_sku_id']}: {item['name']}  unit={item.get('std_unit','?')}")


if __name__ == "__main__":
    asyncio.run(main())
