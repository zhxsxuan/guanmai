import asyncio
import os
import sys

# Add backend dir to path so we can import app modules directly
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "backend"))

from app.services.ai_service import validate_order_text

async def main():
    print("Testing Dify validate_order_text...\n")
    
    # We will pass customer_id=None to test global matching
    # assuming we have some SKUs in the local cache from previous runs
    
    scenarios = [
        {
            "name": "1. Perfect order",
            "text": "大白菜50斤",
            "expect_valid": True,
        },
        {
            "name": "2. Missing quantity",
            "text": "来点白菜",
            "expect_valid": False,
        },
        {
            "name": "3. Non-existent item",
            "text": "奥特曼5个",
            "expect_valid": False,
        },
        {
            "name": "4. Empty input",
            "text": "    ",
            "expect_valid": False,
        },
    ]
    
    for s in scenarios:
        print(f"--- Running '{s['name']}' ---")
        print(f"Input: '{s['text']}'")
        try:
            res = await validate_order_text(s["text"], customer_id=None)
            print(f"is_valid:      {res['is_valid']}")
            print(f"reply_suggest: {res['reply_suggest']}")
            print(f"parsed_items:  {len(res['parsed_items'])} item(s)")
            for it in res["parsed_items"]:
                print(f"  - {it['raw_name']} | qty: {it['quantity']} | sku: {it['suggest_sku_id']} (conf: {it['confidence']})")
                
            if res["is_valid"] != s["expect_valid"]:
                print(f"[FAIL] Expected is_valid={s['expect_valid']} but got {res['is_valid']}")
            else:
                print(f"[PASS]")
        except Exception as e:
            print(f"[ERROR] {e}")
            import traceback
            traceback.print_exc()
        print()

if __name__ == "__main__":
    asyncio.run(main())
