"""E2E test: Import CSV → SKU matching → verify results."""
import asyncio
import csv
import io
import sys
from datetime import datetime, timezone

sys.path.insert(0, ".")

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.config import settings
from app.models.sku import SKUCache
from app.services.sku_service import SKUMatcher, load_sku_catalog, match_items


async def main():
    print("=" * 50)
    print("  SKU Matching E2E Test")
    print("=" * 50)

    # 1. Setup DB
    engine = create_async_engine(settings.database_url)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    async with SessionLocal() as db:
        # 2. Clear existing SKU cache
        await db.execute(text("DELETE FROM sku_cache"))
        await db.commit()
        print("\n[1] Cleared sku_cache")

        # 3. Import test CSV
        with open("tests/test_data/sample_skus.csv", "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            count = 0
            for row in reader:
                gm_id = row.get("gm_sku_id", "").strip()
                name = row.get("name", "").strip()
                if not gm_id or not name:
                    continue
                aliases = [a.strip() for a in row.get("aliases", "").split(";") if a.strip()]
                sku = SKUCache(
                    gm_sku_id=gm_id,
                    name=name,
                    aliases=aliases,
                    std_unit=row.get("std_unit", "").strip() or None,
                    category_1=row.get("category_1", "").strip() or None,
                    category_2=row.get("category_2", "").strip() or None,
                    synced_at=datetime.now(timezone.utc),
                )
                db.add(sku)
                count += 1
            await db.commit()
            print(f"[2] Imported {count} SKUs from CSV")

        # 4. Test matching with various names
        test_names = [
            # Exact matches (alias)
            ("白菜", "SKU001", 0.9),      # alias of 大白菜
            ("番茄", "SKU003", 0.9),      # alias of 西红柿
            ("猪肉", "SKU006", 0.9),      # alias of 五花肉
            # Contains matches
            ("有机大白菜", "SKU001", 0.7), # contains 大白菜
            ("猪肉(五花)", "SKU006", 0.7), # contains 五花 or 猪肉
            # Edit distance
            ("白才", "SKU001", 0.4),       # typo → 白菜
            # No match
            ("可乐", None, 0.0),           # not in catalog
        ]

        print(f"\n[3] Testing {len(test_names)} match cases...")
        print("-" * 60)
        print(f"  {'Input':<15} {'Expected':>8} {'Got':>8} {'Conf':>6} {'OK?':>4}")
        print("-" * 60)

        skus = await load_sku_catalog(db)
        matcher = SKUMatcher(skus)
        passed = 0

        for raw_name, expected_id, min_conf in test_names:
            result = matcher.match(raw_name)
            got_id = result["gm_sku_id"]
            conf = result["confidence"]
            ok = (got_id == expected_id) and (conf >= min_conf if expected_id else True)
            status = "PASS" if ok else "FAIL"
            if ok:
                passed += 1
            print(f"  {raw_name:<15} {expected_id or 'None':>8} {got_id or 'None':>8} {conf:>6.2f} {status:>4}")

        print("-" * 60)

        # 5. Test match_items (the function called by ai_service)
        print(f"\n[4] Testing match_items() with AI-style data...")
        ai_items = [
            {"raw_name": "白菜", "quantity": 30, "unit": "斤"},
            {"raw_name": "土豆", "quantity": 50, "unit": "斤"},
            {"raw_name": "西红柿", "quantity": 20, "unit": "斤"},
            {"raw_name": "青椒", "quantity": 15, "unit": "斤"},
            {"raw_name": "五花肉", "quantity": 8, "unit": "斤"},
            {"raw_name": "鸡蛋", "quantity": 3, "unit": "斤"},
            {"raw_name": "芫荽", "quantity": 2, "unit": "斤"},  # alias of 香菜
            {"raw_name": "可乐", "quantity": 5, "unit": "瓶"},  # no match
        ]

        matched = await match_items(db, ai_items)
        print(f"\n  {'Name':<12} {'SKU ID':>8} {'SKU Name':<8} {'Conf':>6}")
        print("  " + "-" * 45)
        matched_count = 0
        for item in matched:
            skid = item.get("suggest_sku_id") or "None"
            skname = item.get("suggest_sku_name") or "None"
            conf = item.get("confidence", 0)
            if item.get("suggest_sku_id"):
                matched_count += 1
            print(f"  {item['raw_name']:<12} {skid:>8} {skname:<8} {conf:>6.2f}")

        print(f"\n  Matched: {matched_count}/{len(ai_items)}")

    await engine.dispose()

    # Summary
    print("\n" + "=" * 50)
    total = len(test_names) + len(ai_items)
    print(f"  Unit tests: {passed}/{len(test_names)}")
    print(f"  Integration: {matched_count}/{len(ai_items)} items matched")
    if passed >= len(test_names) - 1 and matched_count >= 6:
        print("  RESULT: SUCCESS")
    else:
        print("  RESULT: NEEDS REVIEW")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
