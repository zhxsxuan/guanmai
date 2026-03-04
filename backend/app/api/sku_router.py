"""SKU management API: sync from Guanmai, search, match, CSV import."""

import csv
import io
import logging

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database import get_db
from app.models.merchant import User
from app.models.sku import SKUCache
from app.services.sku_service import SKUMatcher, load_sku_catalog, match_items

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sku", tags=["SKU"])


# ── Schemas ──────────────────────────────────────────────────────────

class SKUResponse(BaseModel):
    model_config = {"from_attributes": True}
    gm_sku_id: str
    name: str
    aliases: list[str] | None = None
    spu_id: str | None = None
    category_1: str | None = None
    category_2: str | None = None
    pinlei_id: str | None = None
    std_unit: str | None = None
    sale_unit: str | None = None
    sale_ratio: float | None = None
    sale_price: float | None = None
    std_sale_price: float | None = None
    salemenu_id: str | None = None
    spec_id: str | None = None
    state: int | None = None
    weighing: int | None = None
    is_price_timing: int | None = None
    sale_num_least: float | None = None
    origin_place: str | None = None
    image_url: str | None = None
    description: str | None = None
    is_active: bool = True


class SKUListResponse(BaseModel):
    items: list[SKUResponse]
    total: int


class MatchRequest(BaseModel):
    names: list[str] = Field(..., description="要匹配的商品名列表")


class MatchResult(BaseModel):
    raw_name: str
    gm_sku_id: str | None = None
    sku_name: str | None = None
    confidence: float = 0.0


class MatchResponse(BaseModel):
    results: list[MatchResult]


class SyncResult(BaseModel):
    synced: int
    message: str


# ── Endpoints ────────────────────────────────────────────────────────

@router.get("/gm-customers")
async def list_gm_customers(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetch customer list from Guanmai and show local sync/binding status."""
    from app.services.guanmai_client import get_guanmai_client_for_merchant
    from app.models.merchant import GroupBinding

    client = get_guanmai_client_for_merchant(current_user.merchant)
    if not client.is_configured:
        raise HTTPException(400, "Guanmai API credentials not configured")

    gm_customers = await client.list_customers()

    # Get local binding info (scoped by merchant)
    bindings_result = await db.execute(
        select(GroupBinding.gm_customer_id, GroupBinding.gm_customer_name, GroupBinding.wx_group_name)
        .where(GroupBinding.gm_customer_id.isnot(None))
        .where(GroupBinding.merchant_id == current_user.merchant_id)
    )
    binding_map: dict[str, dict] = {}
    for row in bindings_result.fetchall():
        binding_map[row[0]] = {"customer_name": row[1], "wx_group": row[2]}

    # Get local SKU counts per customer (scoped by merchant)
    sku_counts_result = await db.execute(
        select(SKUCache.gm_customer_id, func.count(SKUCache.id))
        .where(SKUCache.gm_customer_id != "")
        .where(SKUCache.merchant_id == current_user.merchant_id)
        .group_by(SKUCache.gm_customer_id)
    )
    sku_counts = {row[0]: row[1] for row in sku_counts_result.fetchall()}

    results = []
    for c in gm_customers:
        cid = str(c.get("customer_id", c.get("sid", c.get("id", ""))))
        name = c.get("customer_name", c.get("name", ""))
        if not cid:
            continue
        binding = binding_map.get(cid, {})
        results.append({
            "customer_id": cid,
            "customer_name": name,
            "address": c.get("customer_address", c.get("address_name", "")) or "",
            "phone": c.get("receiver_telephone", c.get("phone", "")) or "",
            "bound_group": binding.get("wx_group", None),
            "sku_synced_count": sku_counts.get(cid, 0),
        })

    return {"customers": results, "total": len(results)}

@router.get("/customers")
async def list_sku_customers(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List distinct customer IDs that have SKUs in cache (scoped by merchant)."""
    mid = current_user.merchant_id
    result = await db.execute(
        select(SKUCache.gm_customer_id)
        .where(SKUCache.merchant_id == mid)
        .where(SKUCache.gm_customer_id.isnot(None))
        .where(SKUCache.gm_customer_id != "")
        .distinct()
        .order_by(SKUCache.gm_customer_id)
    )
    customer_ids = [row[0] for row in result.fetchall()]

    count_result = await db.execute(
        select(SKUCache.gm_customer_id, func.count(SKUCache.id))
        .where(SKUCache.merchant_id == mid)
        .where(SKUCache.gm_customer_id.isnot(None))
        .where(SKUCache.gm_customer_id != "")
        .group_by(SKUCache.gm_customer_id)
        .order_by(SKUCache.gm_customer_id)
    )
    counts = {row[0]: row[1] for row in count_result.fetchall()}

    unassigned_result = await db.execute(
        select(func.count(SKUCache.id))
        .where(SKUCache.merchant_id == mid)
        .where(
            (SKUCache.gm_customer_id.is_(None)) | (SKUCache.gm_customer_id == "")
        )
    )
    unassigned_count = unassigned_result.scalar() or 0

    return {
        "customers": [
            {"customer_id": cid, "sku_count": counts.get(cid, 0)}
            for cid in customer_ids
        ],
        "unassigned_count": unassigned_count,
    }


@router.get("/salemenus")
async def list_sku_salemenus(
    customer_id: str = Query(..., description="客户 ID 过滤"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List distinct salemenu IDs for a specific customer (scoped by merchant)."""
    query = (
        select(SKUCache.salemenu_id, func.count(SKUCache.id))
        .where(SKUCache.merchant_id == current_user.merchant_id)
        .where(SKUCache.gm_customer_id == customer_id)
        .where(SKUCache.salemenu_id.isnot(None))
        .where(SKUCache.salemenu_id != "")
        .group_by(SKUCache.salemenu_id)
        .order_by(SKUCache.salemenu_id)
    )
    result = await db.execute(query)
    salemenus = [
        {"salemenu_id": row[0], "sku_count": row[1]}
        for row in result.fetchall()
    ]
    return {"salemenus": salemenus}


@router.get("/list", response_model=SKUListResponse)
async def list_skus(
    q: str = Query("", description="搜索关键词"),
    customer_id: str = Query("", description="客户 ID 过滤"),
    salemenu_id: str = Query("", description="特定报价单过滤"),
    active_only: bool = Query(True, description="只显示启用的"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List SKUs from local cache (scoped by merchant)."""
    mid = current_user.merchant_id
    query = select(SKUCache).where(SKUCache.merchant_id == mid)
    count_query = select(func.count(SKUCache.id)).where(SKUCache.merchant_id == mid)

    if active_only:
        query = query.where(SKUCache.is_active.is_(True))
        count_query = count_query.where(SKUCache.is_active.is_(True))

    if customer_id:
        query = query.where(SKUCache.gm_customer_id == customer_id)
        count_query = count_query.where(SKUCache.gm_customer_id == customer_id)

    if salemenu_id:
        query = query.where(SKUCache.salemenu_id == salemenu_id)
        count_query = count_query.where(SKUCache.salemenu_id == salemenu_id)

    if q:
        query = query.where(SKUCache.name.ilike(f"%{q}%"))
        count_query = count_query.where(SKUCache.name.ilike(f"%{q}%"))

    total = (await db.execute(count_query)).scalar() or 0
    result = await db.execute(
        query.offset((page - 1) * page_size).limit(page_size).order_by(SKUCache.name)
    )
    skus = result.scalars().all()

    return SKUListResponse(
        items=[SKUResponse.model_validate(s) for s in skus],
        total=total,
    )


@router.post("/match", response_model=MatchResponse)
async def match_names(
    req: MatchRequest,
    db: AsyncSession = Depends(get_db),
):
    """Match raw product names to SKUs using the 3-layer algorithm."""
    skus = await load_sku_catalog(db)
    if not skus:
        raise HTTPException(400, "No SKUs in cache. Import or sync first.")

    matcher = SKUMatcher(skus)
    results = []
    for name in req.names:
        m = matcher.match(name)
        results.append(MatchResult(
            raw_name=name,
            gm_sku_id=m["gm_sku_id"],
            sku_name=m["sku_name"],
            confidence=m["confidence"],
        ))
    return MatchResponse(results=results)


@router.post("/sync", response_model=SyncResult)
async def sync_from_guanmai(
    customer_id: str = Query("", description="观麦客户 ID (sid); 留空=全局同步"),
    current_user: User = Depends(get_current_user),
):
    """Sync SKU catalog from Guanmai OpenAPI.

    If customer_id is provided, only syncs SKUs from that customer's
    price list and tags them with gm_customer_id for scoped matching.
    """
    from app.services.guanmai_client import get_guanmai_client_for_merchant
    from datetime import datetime, timezone
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.database import async_session_factory

    client = get_guanmai_client_for_merchant(current_user.merchant)
    if not client.is_configured:
        raise HTTPException(400, "Guanmai API credentials not configured (GM_APPID / GM_SECRET)")

    logger.info("Starting SKU sync%s", f" for customer {customer_id}" if customer_id else " (global)")

    # Phase 1: Fetch all data from Guanmai API (no DB session needed)
    if customer_id:
        gm_skus = await client.list_all_customer_skus(customer_id)
    else:
        gm_skus = await client.list_all_skus()
    if not gm_skus:
        return SyncResult(synced=0, message="No SKUs returned from Guanmai")

    logger.info("Fetched %d SKUs from Guanmai API, upserting...", len(gm_skus))

    # Phase 2: Prepare all rows
    now = datetime.now(timezone.utc)
    rows: list[dict] = []
    for gm in gm_skus:
        gm_id = str(gm.get("sku_id", ""))
        name = gm.get("sku_name", "")
        if not gm_id or not name:
            continue

        images = gm.get("img_url") or gm.get("image_url") or gm.get("images") or []
        image_url = None
        if isinstance(images, list) and images:
            image_url = images[0]
        elif isinstance(images, str) and images:
            image_url = images

        rows.append({
            "gm_sku_id": gm_id,
            "name": name,
            "aliases": [],
            "merchant_id": current_user.merchant_id,
            "gm_customer_id": customer_id or "",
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
            "image_url": image_url,
            "is_active": True,
            "synced_at": now,
        })

    # Phase 3: Batch upsert with a fresh DB session
    db_batch_size = 200
    conflict_keys = ["gm_sku_id", "gm_customer_id", "merchant_id"]
    async with async_session_factory() as db:
        for i in range(0, len(rows), db_batch_size):
            batch = rows[i:i + db_batch_size]
            stmt = pg_insert(SKUCache).values(batch)
            stmt = stmt.on_conflict_do_update(
                index_elements=conflict_keys,
                set_={col: stmt.excluded[col] for col in batch[0] if col not in conflict_keys},
            )
            await db.execute(stmt)
            if (i + db_batch_size) % 1000 < db_batch_size:
                logger.info("Upserted %d/%d SKUs", min(i + db_batch_size, len(rows)), len(rows))

        await db.commit()

    msg = f"Synced {len(rows)} SKUs"
    if customer_id:
        msg += f" for customer {customer_id}"
    logger.info(msg)
    return SyncResult(synced=len(rows), message=msg)


@router.post("/import-csv", response_model=SyncResult)
async def import_csv(
    file: UploadFile = File(..., description="CSV文件: gm_sku_id,name,aliases,std_unit,category_1,category_2"),
    db: AsyncSession = Depends(get_db),
):
    """Import SKUs from a CSV file.

    CSV columns: gm_sku_id, name, aliases (semicolon-separated), std_unit, category_1, category_2
    """
    content = await file.read()
    text = content.decode("utf-8-sig")  # Handle BOM
    reader = csv.DictReader(io.StringIO(text))

    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    count = 0

    for row in reader:
        gm_id = row.get("gm_sku_id", "").strip()
        name = row.get("name", "").strip()
        if not gm_id or not name:
            continue

        aliases = [a.strip() for a in row.get("aliases", "").split(";") if a.strip()]
        std_unit = row.get("std_unit", "").strip() or None
        cat1 = row.get("category_1", "").strip() or None
        cat2 = row.get("category_2", "").strip() or None

        # Upsert
        existing = await db.execute(
            select(SKUCache).where(SKUCache.gm_sku_id == gm_id)
        )
        sku = existing.scalar_one_or_none()

        if sku:
            sku.name = name
            sku.aliases = aliases
            sku.std_unit = std_unit
            sku.category_1 = cat1
            sku.category_2 = cat2
            sku.synced_at = now
        else:
            sku = SKUCache(
                gm_sku_id=gm_id,
                name=name,
                aliases=aliases,
                std_unit=std_unit,
                category_1=cat1,
                category_2=cat2,
                synced_at=now,
            )
            db.add(sku)
        count += 1

    await db.commit()
    return SyncResult(synced=count, message=f"Imported {count} SKUs from CSV")
