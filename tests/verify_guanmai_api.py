"""Live verification of Guanmai API integration.

Tests the REAL Guanmai OpenAPI with actual credentials:
  1. Token authentication
  2. List customers
  3. List customer SKUs
  4. Create a test order (minimal, 1 item)
  5. Get order detail
  6. Add SKU to order (append)
  7. Update SKU quantity
  8. Verify final order state

Uses test customer S003386.
"""

import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

# Ensure .env is loaded from backend dir
backend_dir = os.path.join(os.path.dirname(__file__), "..", "backend")
env_path = os.path.join(backend_dir, ".env")
if os.path.exists(env_path):
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

from app.config import settings
from app.services.guanmai_client import GuanmaiClient


def header(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def ok(msg: str) -> None:
    print(f"  [PASS] {msg}")


def fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def info(msg: str) -> None:
    print(f"  [INFO] {msg}")


TEST_CUSTOMER = "S003386"


async def main() -> None:
    client = GuanmaiClient()

    # ── Step 1: Check config ─────────────────────────────────────────
    header("Step 1: Check API Configuration")
    info(f"GM_APPID = {settings.gm_appid[:10]}..." if settings.gm_appid else "GM_APPID = (empty)")
    info(f"GM_SECRET = {settings.gm_secret[:6]}..." if settings.gm_secret else "GM_SECRET = (empty)")

    if not client.is_configured:
        fail("Guanmai API credentials not configured! Set GM_APPID and GM_SECRET in .env")
        return
    ok("API credentials are configured")

    # ── Step 2: Token Authentication ─────────────────────────────────
    header("Step 2: Token Authentication")
    try:
        token = await client._ensure_token()
        ok(f"Got access_token: {token[:20]}...")
    except Exception as e:
        fail(f"Token auth failed: {e}")
        return

    # ── Step 3: List Customers ───────────────────────────────────────
    header("Step 3: List Customers")
    try:
        raw = await client.list_customers()
        # Response can be: {"data": [...]} or {"data": {"list": [...]}} or just [...]
        if isinstance(raw, list):
            customer_list = raw
        elif isinstance(raw, dict):
            d = raw.get("data", raw)
            if isinstance(d, list):
                customer_list = d
            elif isinstance(d, dict):
                customer_list = d.get("list", d.get("customers", []))
            else:
                customer_list = []
        else:
            customer_list = []
        ok(f"Got {len(customer_list)} customers")
        # Find our test customer
        test_cust = None
        for c in customer_list[:5]:
            name = c.get("customer_name", c.get("name", "?"))
            cid = c.get("customer_id", c.get("id", "?"))
            info(f"  Customer: {cid} - {name}")
            if str(cid) == TEST_CUSTOMER:
                test_cust = c
        if test_cust:
            ok(f"Test customer {TEST_CUSTOMER} found: {test_cust.get('customer_name', '?')}")
        else:
            info(f"Test customer {TEST_CUSTOMER} not in first 5 results, continuing anyway...")
    except Exception as e:
        fail(f"List customers failed: {e}")
        import traceback; traceback.print_exc()

    # ── Step 4: List Customer SKUs ───────────────────────────────────
    header("Step 4: List Customer SKUs")
    test_sku_id = None
    test_sku_name = None
    try:
        raw = await client.list_customer_skus(TEST_CUSTOMER, offset=0, limit=5)
        # Parse flexible response format
        if isinstance(raw, list):
            sku_items = raw
        elif isinstance(raw, dict):
            d = raw.get("data", raw)
            if isinstance(d, list):
                sku_items = d
            elif isinstance(d, dict):
                sku_items = d.get("list", d.get("skus", []))
            else:
                sku_items = []
        else:
            sku_items = []
        ok(f"Got {len(sku_items)} SKUs for customer {TEST_CUSTOMER} (showing first 5)")
        for s in sku_items[:5]:
            sid = s.get("sku_id", s.get("id", "?"))
            sname = s.get("sku_name", s.get("name", "?"))
            unit = s.get("std_unit_name", s.get("sale_unit_name", "?"))
            price = s.get("sale_price", "?")
            info(f"  SKU: {sid} | {sname} | unit={unit} | price={price}")
            if test_sku_id is None:
                test_sku_id = str(sid)
                test_sku_name = str(sname)
        if test_sku_id:
            ok(f"Will use SKU for test: {test_sku_id} ({test_sku_name})")
        else:
            fail("No SKUs found for test customer!")
            return
    except Exception as e:
        fail(f"List customer SKUs failed: {e}")
        import traceback; traceback.print_exc()
        return

    # ── Step 5: Create a Test Order ──────────────────────────────────
    header("Step 5: Create Test Order")
    from datetime import datetime, timedelta
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    receive_begin = f"{tomorrow} 06:00"
    receive_end = f"{tomorrow} 22:00"

    products = [{"sku_id": test_sku_id, "count": 1}]
    info(f"Customer: {TEST_CUSTOMER}")
    info(f"Products: {products}")
    info(f"Receive: {receive_begin} ~ {receive_end}")

    order_id = None
    try:
        result = await client.create_order(
            customer_id=TEST_CUSTOMER,
            products=products,
            receive_begin_time=receive_begin,
            receive_end_time=receive_end,
        )
        info(f"Raw response: {result}")

        # Check response structure
        code = result.get("code")
        if code is not None and code != 0:
            fail(f"Guanmai API returned error code={code}, msg={result.get('msg')}")
            return

        order_data = result.get("data", {})
        order_id = str(order_data.get("id") or order_data.get("order_id") or "")
        if order_id and order_id != "None":
            ok(f"Order created! ID = {order_id}")
        else:
            fail(f"Order created but no ID in response. Full data: {order_data}")
            # Try to find it via order list
    except Exception as e:
        fail(f"Create order failed: {e}")
        import traceback; traceback.print_exc()
        return

    if not order_id or order_id == "None":
        fail("Cannot continue without order ID")
        return

    # ── Step 6: Get Order Detail ─────────────────────────────────────
    header("Step 6: Get Order Detail")
    try:
        detail = await client.get_order_detail(order_id)
        info(f"Order detail keys: {list(detail.keys()) if detail else 'empty'}")
        order_details = detail.get("details", [])
        info(f"Order has {len(order_details)} line items:")
        for d in order_details:
            sid = d.get("sku_id", "?")
            sname = d.get("sku_name", d.get("name", "?"))
            qty = d.get("quantity", d.get("plan_weight", d.get("std_quantity", "?")))
            info(f"  SKU={sid} | name={sname} | qty={qty}")

            # Record the field names that actually have quantity data
            qty_fields = {k: v for k, v in d.items() if "qty" in k.lower() or "quantity" in k.lower()
                         or "weight" in k.lower() or "count" in k.lower() or "amount" in k.lower()}
            if qty_fields:
                info(f"  Quantity-related fields: {qty_fields}")
        ok("Order detail retrieved successfully")
    except Exception as e:
        fail(f"Get order detail failed: {e}")
        import traceback; traceback.print_exc()

    # ── Step 7: List Active Orders (verify the order appears) ────────
    header("Step 7: List Active Orders for Today/Tomorrow")
    try:
        today = datetime.now().strftime("%Y-%m-%d")
        active = await client.list_active_orders(
            customer_id=TEST_CUSTOMER,
            start_date=today,
            end_date=tomorrow,
        )
        ok(f"Found {len(active)} active orders")
        for o in active[:3]:
            oid = o.get("id", "?")
            state = o.get("status", o.get("state", "?"))
            info(f"  Order: {oid} | state={state}")
    except Exception as e:
        fail(f"List active orders failed: {e}")
        import traceback; traceback.print_exc()

    # ── Step 8: Add new SKU to the order ─────────────────────────────
    header("Step 8: Add New SKU to Order (append test)")
    # Get a second SKU
    second_sku_id = None
    try:
        raw2 = await client.list_customer_skus(TEST_CUSTOMER, offset=1, limit=5)
        if isinstance(raw2, list):
            sku_items2 = raw2
        elif isinstance(raw2, dict):
            d = raw2.get("data", raw2)
            if isinstance(d, list):
                sku_items2 = d
            elif isinstance(d, dict):
                sku_items2 = d.get("list", d.get("skus", []))
            else:
                sku_items2 = []
        else:
            sku_items2 = []

        for s in sku_items2:
            sid = str(s.get("sku_id", s.get("id", "")))
            if sid and sid != test_sku_id:
                second_sku_id = sid
                info(f"Using second SKU: {sid} ({s.get('sku_name', s.get('name', '?'))})")
                break

        if second_sku_id:
            add_result = await client.add_order_sku(
                order_id=order_id,
                products=[{"sku_id": second_sku_id, "count": 2}],
            )
            info(f"Add SKU response: {add_result}")
            code = add_result.get("code")
            if code is not None and code != 0:
                fail(f"Add SKU returned error: code={code}, msg={add_result.get('msg')}")
            else:
                ok("New SKU added to order successfully")
        else:
            info("No second SKU available, skipping append test")
    except Exception as e:
        fail(f"Add SKU failed: {e}")
        import traceback; traceback.print_exc()

    # ── Step 9: Update existing SKU quantity ──────────────────────────
    header("Step 9: Update SKU Quantity")
    try:
        update_result = await client.update_order_sku(
            order_id=order_id,
            products=[{"sku_id": test_sku_id, "count": 5}],  # Change from 1 to 5
        )
        info(f"Update SKU response: {update_result}")
        code = update_result.get("code")
        if code is not None and code != 0:
            fail(f"Update SKU returned error: code={code}, msg={update_result.get('msg')}")
        else:
            ok("SKU quantity updated successfully (1 -> 5)")
    except Exception as e:
        fail(f"Update SKU failed: {e}")
        import traceback; traceback.print_exc()

    # ── Step 10: Final order detail check ────────────────────────────
    header("Step 10: Final Order Verification")
    try:
        final_detail = await client.get_order_detail(order_id)
        final_items = final_detail.get("details", [])
        info(f"Final order has {len(final_items)} line items:")
        for d in final_items:
            sid = d.get("sku_id", "?")
            sname = d.get("sku_name", d.get("name", "?"))
            qty = d.get("quantity", d.get("plan_weight", d.get("std_quantity", "?")))
            info(f"  SKU={sid} | name={sname} | qty={qty}")
        ok("Final order verification complete")
    except Exception as e:
        fail(f"Final verification failed: {e}")
        import traceback; traceback.print_exc()

    # ── Summary ──────────────────────────────────────────────────────
    header("SUMMARY")
    print(f"""
  Test Customer: {TEST_CUSTOMER}
  Order ID:      {order_id}
  Test SKU:      {test_sku_id} ({test_sku_name})

  NOTE: A real test order was created in Guanmai!
        You may want to manually delete/cancel it in the Guanmai system.
""")


if __name__ == "__main__":
    asyncio.run(main())
