"""E2E: simulate parse with context for '再来3斤' - output as JSON."""
import asyncio, json
from dotenv import load_dotenv
load_dotenv()

from app.services.dify_client import get_dify_client
from app.services.ai_service import _call_llm

async def main():
    dify = get_dify_client()
    ctx = await dify.get_user_context("echo", group_id="echo", max_messages=20)
    print(f"Context count: {len(ctx)}")

    # Show context as JSON (avoids encoding issue)
    print("Context:")
    print(json.dumps(ctx, ensure_ascii=False, indent=2))

    print("\n--- With context ---")
    r1 = await _call_llm("再来3斤", chat_context=ctx)
    print(json.dumps(r1, ensure_ascii=False, indent=2))

    print("\n--- Without context ---")
    r2 = await _call_llm("再来3斤", chat_context=None)
    print(json.dumps(r2, ensure_ascii=False, indent=2))

asyncio.run(main())
