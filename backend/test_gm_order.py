"""直接测试观麦下单 API，跳过所有前端/截单校验。"""
import asyncio
import json
import sys
import os

sys.path.insert(0, r"d:\pageflux\guanmai\backend")
os.chdir(r"d:\pageflux\guanmai\backend")

from dotenv import load_dotenv
load_dotenv(r"d:\pageflux\guanmai\backend\.env")


async def main():
    from app.services.guanmai_client import get_guanmai_client

    client = get_guanmai_client()

    # 1. 查看运营时间配置
    print("=== 运营时间配置 ===")
    times = await client.list_service_times()
    for t in times:
        print(json.dumps(t, indent=2, ensure_ascii=False))
    print()

    time_config_id = str(times[0]["time_config_id"]) if times else None
    print(f"使用 time_config_id: {time_config_id}")

    # 2. 查看客户列表（前5个）
    print("\n=== 客户列表（前5个）===")
    customers = await client.list_customers()
    for c in (customers or [])[:5]:
        print(json.dumps(c, indent=2, ensure_ascii=False))

    if not customers:
        print("没有找到客户，退出")
        return

    # 打印所有字段名找到正确的 ID 字段
    print("字段名:", list(customers[0].keys()))
    customer_id = str(customers[0].get("id") or customers[0].get("customer_id") or customers[0].get("sid") or "")
    print(f"\n使用 customer_id: {customer_id} ({customers[0].get('name')})")

    # 3. 直接发下单请求
    print("\n=== 发送下单请求 ===")
    payload = {
        "customer_id": customer_id,
        "time_config_id": time_config_id,
        "products": [
            {"sku_id": "D383794229", "count": 60}
        ],
        "receive_begin_time": "2026-03-06 06:00:00",
        "receive_end_time": "2026-03-06 22:00:00",
    }
    print("请求体:", json.dumps(payload, indent=2, ensure_ascii=False))

    result = await client.create_order(
        customer_id=customer_id,
        products=payload["products"],
        time_config_id=time_config_id,
        receive_begin_time="2026-03-06 06:00:00",
        receive_end_time="2026-03-06 22:00:00",
    )
    print(f"\n=== 观麦 API 响应 ===")
    print(json.dumps(result, indent=2, ensure_ascii=False))


asyncio.run(main())
