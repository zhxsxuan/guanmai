"""Direct test of ai_service to find the error."""
import asyncio
import sys
sys.path.insert(0, ".")

from app.services.ai_service import _call_llm, parse_order_task

async def main():
    print("=== Test 1: Direct LLM call ===")
    try:
        result = await _call_llm("土豆50斤 番茄30斤 青菜20把 鸡蛋5箱")
        import json
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}")

    print("\n=== Test 2: parse_order_task ===")
    try:
        await parse_order_task("c677939b-16aa-4577-bd10-f925884797b7")
        print("Done - check DB for ai_result_json")
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}")

asyncio.run(main())
