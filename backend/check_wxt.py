import os, sys, asyncio, json
sys.path.insert(0, os.getcwd())
import logging
logging.getLogger('sqlalchemy.engine').setLevel(logging.ERROR)

from app.database import async_session_factory
from app.models.merchant import Merchant, User
from sqlalchemy import select
from sqlalchemy.orm import selectinload

async def main():
    async with async_session_factory() as db:
        res = await db.execute(
            select(Merchant)
            .options(selectinload(Merchant.users))
            .where(Merchant.name.like('%温小头%'))
        )
        m = res.scalars().first()
        data = {}
        if m:
            data['name'] = m.name
            data['gm_station_id'] = m.gm_station_id
            data['yjy_access_key'] = m.yjy_access_key
            data['yjy_robot_key'] = m.yjy_robot_key
            data['users'] = [{'username': u.username, 'role': u.role} for u in m.users]
        else:
            data['error'] = 'Not found'
            
        with open('merchant_output.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

asyncio.run(main())
