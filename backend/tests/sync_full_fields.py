"""Direct sync script — populates all new SKU fields from Guanmai API."""
import asyncio
import sys
import traceback

sys.path.insert(0, ".")

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.models.sku import SKUCache
from app.services.guanmai_client import get_guanmai_client


async def main():
    c = get_guanmai_client()
    print("Fetching SKUs from Guanmai...")
    all_skus = await c.list_all_skus()
    print(f"Got {len(all_skus)} SKUs")

    e = create_async_engine(settings.database_url)
    S = async_sessionmaker(e, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    count = 0

    async with S() as db:
        for gm in all_skus:
            gm_id = str(gm.get("sku_id", ""))
            name = gm.get("sku_name", "")
            if not gm_id or not name:
                continue

            fields = {
                "name": name,
                "spu_id": str(gm.get("spu_id", "")) or None,
                "std_unit": gm.get("std_unit_name") or None,
                "sale_unit": gm.get("sale_unit_name") or None,
                "sale_ratio": gm.get("sale_ratio"),
                "sale_price": gm.get("sale_price"),
                "std_sale_price": gm.get("std_sale_price"),
                "salemenu_id": str(gm.get("salemenu_id", "")) or None,
                "spec_id": str(gm.get("spec_id", "")) or None,
                "category_1": str(gm.get("category1_id", "")) or None,
                "category_2": str(gm.get("category2_id", "")) or None,
                "pinlei_id": str(gm.get("pinlei_id", "")) or None,
                "state": gm.get("state"),
                "weighing": gm.get("weighing"),
                "is_price_timing": gm.get("is_price_timing"),
                "sale_num_least": gm.get("sale_num_least"),
                "origin_place": gm.get("origin_place") or None,
                "description": gm.get("desc") or None,
                "image_url": None,
                "synced_at": now,
            }
            images = gm.get("image_url") or gm.get("images") or []
            if isinstance(images, list) and images:
                fields["image_url"] = images[0]
            elif isinstance(images, str) and images:
                fields["image_url"] = images

            r = await db.execute(
                select(SKUCache).where(SKUCache.gm_sku_id == gm_id)
            )
            sku = r.scalar_one_or_none()
            if sku:
                for k, v in fields.items():
                    setattr(sku, k, v)
            else:
                sku = SKUCache(gm_sku_id=gm_id, aliases=[], **fields)
                db.add(sku)
            count += 1

            if count % 2000 == 0:
                await db.flush()
                print(f"  Progress: {count}/{len(all_skus)}")

        await db.commit()
    print(f"Done: synced {count} SKUs with all fields")
    await e.dispose()


try:
    asyncio.run(main())
except Exception:
    traceback.print_exc()
