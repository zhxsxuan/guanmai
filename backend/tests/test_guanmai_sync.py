"""Direct Guanmai sync: fetch all SKUs and upsert into sku_cache."""
import asyncio
import sys
import json

sys.path.insert(0, ".")

from datetime import datetime, timezone
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.config import settings
from app.models.sku import SKUCache
from app.services.guanmai_client import get_guanmai_client


async def main():
    client = get_guanmai_client()
    print(f"Configured: {client.is_configured}")

    # 1. Auth
    token = await client._ensure_token()
    print(f"Token: {token[:20]}...")

    # 2. Fetch SKUs (paginate)
    print("\nFetching SKUs from Guanmai...")
    all_skus = []
    offset = 0
    batch_size = 100

    while True:
        batch = await client.list_skus(offset=offset, limit=batch_size)
        if not batch:
            break
        all_skus.extend(batch)
        print(f"  Fetched {len(all_skus)} SKUs so far... (batch={len(batch)})")
        if len(batch) < batch_size:
            break
        offset += batch_size

    print(f"\nTotal SKUs: {len(all_skus)}")
    if all_skus:
        print(f"Sample: {all_skus[0].get('sku_id')} = {all_skus[0].get('sku_name')}")

    # 3. Upsert into DB
    engine = create_async_engine(settings.database_url)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    async with SessionLocal() as db:
        # Clear old synced data (keep CSV imports)
        await db.execute(text("DELETE FROM sku_cache WHERE gm_sku_id LIKE 'D%' OR gm_sku_id LIKE 'S%'"))
        await db.commit()

        now = datetime.now(timezone.utc)
        count = 0
        for gm in all_skus:
            gm_id = str(gm.get("sku_id", ""))
            name = gm.get("sku_name", "")
            if not gm_id or not name:
                continue

            existing = await db.execute(
                select(SKUCache).where(SKUCache.gm_sku_id == gm_id)
            )
            sku = existing.scalar_one_or_none()

            if sku:
                sku.name = name
                sku.std_unit = gm.get("std_unit_name", sku.std_unit)
                sku.synced_at = now
            else:
                sku = SKUCache(
                    gm_sku_id=gm_id,
                    name=name,
                    aliases=[],
                    std_unit=gm.get("std_unit_name"),
                    category_1=str(gm.get("category1_id", "")),
                    category_2=str(gm.get("category2_id", "")),
                    description=gm.get("desc"),
                    synced_at=now,
                )
                db.add(sku)
            count += 1

        await db.commit()
        print(f"\nSynced {count} SKUs to local DB")

        # 4. Verify
        result = await db.execute(select(SKUCache).where(SKUCache.is_active.is_(True)))
        all_local = result.scalars().all()
        print(f"Total active SKUs in DB: {len(all_local)}")
        for s in all_local[:10]:
            print(f"  [{s.gm_sku_id}] {s.name} ({s.std_unit})")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
