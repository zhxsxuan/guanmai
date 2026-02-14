"""Show full details of latest 2 tasks."""
import asyncio, sys
sys.path.insert(0, ".")
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.config import settings

async def main():
    e = create_async_engine(settings.database_url)
    S = async_sessionmaker(e, expire_on_commit=False)
    async with S() as db:
        r = await db.execute(text(
            "SELECT id, message_type, raw_media_url, ai_result_json, raw_text "
            "FROM order_tasks ORDER BY created_at DESC LIMIT 2"
        ))
        for row in r.fetchall():
            tid = str(row[0])
            mtype = row[1]
            media = row[2] or "None"
            ai = row[3]
            raw = (row[4] or "")[:100]
            count = len(ai.get("items", [])) if ai else 0
            print(f"=== Task: {tid} ===")
            print(f"Type: {mtype}")
            print(f"Items: {count}")
            print(f"Media: {media}")
            print(f"Raw text: {raw}...")
            if ai and ai.get("items"):
                for it in ai["items"]:
                    rn = it.get("raw_name", "?")
                    sn = it.get("suggest_sku_name") or "-"
                    si = it.get("suggest_sku_id") or "-"
                    c = it.get("confidence", 0)
                    q = it.get("quantity", "?")
                    u = it.get("unit", "?")
                    print(f"  {rn} {q}{u} -> {sn} [{si}] conf={c:.2f}")
            print()
    await e.dispose()

asyncio.run(main())
