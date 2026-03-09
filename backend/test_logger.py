import asyncio
import logging
from app.services.guanmai_client import get_guanmai_client_for_merchant

# Also configure root logger in case it's not set
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

async def test_api():
    try:
        c = await get_guanmai_client_for_merchant('8832c32a-c3d4-4caf-b760-432b7105fe20')
        print(await c.list_categories())
    except Exception as e:
        print('Error:', e)

asyncio.run(test_api())
