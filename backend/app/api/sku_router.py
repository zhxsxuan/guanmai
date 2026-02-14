"""SKU management API: sync from Guanmai, search, match, CSV import."""

import csv
import io
import logging

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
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
    category_1: str | None = None
    category_2: str | None = None
    std_unit: str | None = None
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

@router.get("/list", response_model=SKUListResponse)
async def list_skus(
    q: str = Query("", description="搜索关键词"),
    active_only: bool = Query(True, description="只显示启用的"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List SKUs from local cache, with optional search."""
    query = select(SKUCache)
    count_query = select(func.count(SKUCache.id))

    if active_only:
        query = query.where(SKUCache.is_active.is_(True))
        count_query = count_query.where(SKUCache.is_active.is_(True))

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
async def sync_from_guanmai(db: AsyncSession = Depends(get_db)):
    """Sync SKU catalog from Guanmai OpenAPI."""
    from app.services.guanmai_client import get_guanmai_client
    from datetime import datetime, timezone

    client = get_guanmai_client()
    if not client.is_configured:
        raise HTTPException(400, "Guanmai API credentials not configured (GM_APPID / GM_SECRET)")

    gm_skus = await client.list_all_skus()
    if not gm_skus:
        return SyncResult(synced=0, message="No SKUs returned from Guanmai")

    now = datetime.now(timezone.utc)
    count = 0
    for gm in gm_skus:
        # Real API fields: sku_id, sku_name, std_unit_name, category1_id, category2_id, desc
        gm_id = str(gm.get("sku_id", ""))
        name = gm.get("sku_name", "")
        if not gm_id or not name:
            continue

        # Upsert: update if exists, insert if new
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
                aliases=[],  # Guanmai API has no alias field, can be added manually
                std_unit=gm.get("std_unit_name"),
                category_1=str(gm.get("category1_id", "")),
                category_2=str(gm.get("category2_id", "")),
                description=gm.get("desc"),
                synced_at=now,
            )
            db.add(sku)
        count += 1

    await db.commit()
    return SyncResult(synced=count, message=f"Synced {count} SKUs from Guanmai")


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
