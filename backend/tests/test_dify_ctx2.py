"""Test: verify context is passed to LLM when parsing 再买3斤."""
import asyncio
from dotenv import load_dotenv
load_dotenv()

from app.services.dify_client import get_dify_client

async def main():
    c = get_dify_client()
    print(f"Dify client: base={c.api_base}")
    r = await c.get_user_context("echo", group_id="echo", max_messages=10)
    print(f"Context entries: {len(r)}")
    for m in r:
        print(f"  {m['role']}: {m['content'][:80]}")

asyncio.run(main())
