"""Test real Guanmai API connection."""
import asyncio
import json
import sys

sys.path.insert(0, ".")

from app.services.guanmai_client import get_guanmai_client


async def main():
    client = get_guanmai_client()
    print(f"Configured: {client.is_configured}")

    # 1. Auth
    print("\n=== 1. Getting access_token ===")
    token = await client._ensure_token()
    print(f"Token: {token[:20]}...")

    # 2. Categories
    print("\n=== 2. Category1 list ===")
    cats = await client.list_categories(level=1)
    print(f"Found {len(cats)} categories")
    for c in cats[:5]:
        print(f"  {json.dumps(c, ensure_ascii=False)}")

    # 3. Customers
    print("\n=== 3. Customer list ===")
    customers = await client.list_customers()
    print(f"Found {len(customers)} customers")
    for c in customers[:3]:
        print(f"  {json.dumps(c, ensure_ascii=False, indent=None)[:200]}")

    # 4. SKU list
    print("\n=== 4. SKU list (first 5) ===")
    skus = await client.list_skus(offset=0, limit=5)
    print(f"Returned {len(skus)} SKUs")
    for s in skus:
        name = s.get("name", "?")
        sku_id = s.get("id", "?")
        alias = s.get("alias", [])
        unit = s.get("std_unit_name", "?")
        print(f"  [{sku_id}] {name} (aliases={alias}, unit={unit})")

    # 5. Count all SKUs
    print("\n=== 5. Counting all SKUs ===")
    all_skus = await client.list_all_skus()
    print(f"Total SKUs: {len(all_skus)}")


if __name__ == "__main__":
    asyncio.run(main())
