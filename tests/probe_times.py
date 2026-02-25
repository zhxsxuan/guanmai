"""Try creating orders with customer S3111703 and find a working time_config."""
import asyncio, os, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
backend_dir = os.path.join(os.path.dirname(__file__), "..", "backend")
with open(os.path.join(backend_dir, ".env")) as f:
    for line in f:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from app.services.guanmai_client import GuanmaiClient
from datetime import datetime, timedelta

async def main():
    c = GuanmaiClient()

    # Get customers to check which ones we have
    print("=== Customers ===")
    customers = await c.list_customers()
    if isinstance(customers, list):
        cust_list = customers
    else:
        d = customers.get("data", customers)
        cust_list = d if isinstance(d, list) else d.get("list", [])
    
    for cu in cust_list[:10]:
        cid = cu.get("customer_id", cu.get("id", "?"))
        cname = cu.get("customer_name", cu.get("name", "?"))
        print(f"  {cid}: {cname}")
    print(f"Total: {len(cust_list)} customers")

    # Try S3111703
    TEST_CUSTOMER = "S3111703"
    print(f"\n=== Using customer: {TEST_CUSTOMER} ===")

    # Get a SKU for this customer
    skus = await c.list_customer_skus(TEST_CUSTOMER, offset=0, limit=1)
    if isinstance(skus, list):
        sku_items = skus
    else:
        d = skus.get("data", skus)
        sku_items = d if isinstance(d, list) else d.get("list", [])
    
    if not sku_items:
        print("No SKUs found for customer!")
        return
    
    test_sku = str(sku_items[0].get("sku_id", sku_items[0].get("id")))
    sku_name = sku_items[0].get("sku_name", sku_items[0].get("name", "?"))
    print(f"Test SKU: {test_sku} ({sku_name})")

    # Get service times
    times = await c.list_service_times()
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    # Try each time_config (limit to first 10 for speed, then try more if needed)
    tried = 0
    for t in times:
        tid = t.get("time_config_id")
        tname = t.get("time_config_name", "?")
        
        payload = {
            "customer_id": TEST_CUSTOMER,
            "time_config_id": tid,
            "products": [{"sku_id": test_sku, "count": 1}],
            "receive_begin_time": f"{tomorrow} 06:00",
            "receive_end_time": f"{tomorrow} 22:00",
        }
        
        try:
            result = await c._post("/order/create/1.0", payload)
            code = result.get("code")
            msg = result.get("msg", "")
            
            if code == 0:
                order_id = result.get("data", {}).get("id")
                print(f"\nSUCCESS!")
                print(f"  time_config_id = {tid} ({tname})")
                print(f"  Order ID = {order_id}")
                print(f"  Full: {json.dumps(result, ensure_ascii=False, indent=2)}")
                return
            elif "时间配置不属于" in msg:
                tried += 1
                continue
            else:
                print(f"  [{tid}] ({tname}): code={code} msg={msg}")
        except Exception as e:
            print(f"  [{tid}] Exception: {e}")
    
    print(f"\nTried {tried} time_configs, all returned station mismatch for {TEST_CUSTOMER}")

asyncio.run(main())
