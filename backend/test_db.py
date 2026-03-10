import asyncio
from app.database import async_session_factory
from app.models.merchant import GroupBinding
from sqlalchemy import select

async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(GroupBinding).where(GroupBinding.wx_group_id == '52081255232@chatroom'))
        b = result.scalars().first()
        print('DB Binding found:', b is not None)
        if b:
            print('merchant_id:', b.merchant_id)
        
        all_b = await db.execute(select(GroupBinding))
        groups = all_b.scalars().all()
        data = {
            "found": b is not None,
            "merchant_id": str(b.merchant_id) if b else None,
            "all_groups": [(g.wx_group_name, g.wx_group_id) for g in groups]
        }
        import json
        with open("test_db_out.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

if __name__ == '__main__':
    asyncio.run(main())
