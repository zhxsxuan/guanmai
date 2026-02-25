"""Test: multi-date text order parsing using the new MULTI_GROUP_PROMPT.

Simulates the weekly food receipt table as text input.
"""
import asyncio
import json
import os
import sys

from dotenv import load_dotenv

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "backend", ".env"))

from app.services.ai_service import _call_llm, _parse_llm_json


MULTI_DATE_TEXT = """
幼儿一周食材验收单数据核对单 · 肉类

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
1月20日   精瘦肉              13        斤      送货单
1月20日   精瘦肉              13.00    斤      送货单
1月21日   精瘦肉              13.00    斤      送货单
1月21日   精瘦肉              20.00    斤      送货单
"""


async def main():
    print("=" * 60)
    print("TEST: Multi-date text order parsing")
    print("=" * 60)
    print(f"Input text ({len(MULTI_DATE_TEXT)} chars):")
    print(MULTI_DATE_TEXT[:500])
    print()
    print("Calling LLM with MULTI_GROUP_PROMPT...")

    result = await _call_llm(MULTI_DATE_TEXT, chat_context=None)

    print(f"\n{'='*60}")
    print("PARSED RESULT:")
    print(f"{'='*60}")
    print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])

    # Analyze
    print(f"\n{'='*60}")
    print("ANALYSIS:")
    print(f"{'='*60}")

    date_groups = result.get("date_groups", [])
    stores = result.get("stores", [])
    items = result.get("items", [])

    if date_groups:
        print(f"✅ date_groups found: {len(date_groups)} groups")
        dates_seen = set()
        for i, g in enumerate(date_groups):
            d = g.get("receive_date", "?")
            s = g.get("store_name", "默认")
            n = len(g.get("items", []))
            dates_seen.add(d)
            print(f"  Group {i}: date={d}, store={s}, items={n}")
            for item in g.get("items", []):
                print(f"    - {item.get('raw_name')}: {item.get('quantity')} {item.get('unit', '')}")
        print(f"\nUnique dates: {sorted(dates_seen)}")
        if len(dates_seen) >= 3:
            print("✅ Multiple dates correctly identified!")
        else:
            print(f"⚠️ Expected at least 3 dates (1/19, 1/20, 1/21), got {len(dates_seen)}")
    elif stores:
        print(f"⚠️ Got legacy stores (should have used date_groups): {len(stores)}")
    elif items:
        total = len(items)
        print(f"⚠️ Got flat items (no grouping): {total} items")
        print("This means the LLM didn't use date_groups for multi-date input.")
    else:
        print("❌ No items parsed at all")


if __name__ == "__main__":
    asyncio.run(main())
