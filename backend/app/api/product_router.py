"""API router for managing Guanmai products (SPU/SKU)."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.guanmai_client import get_guanmai_client
from app.services.sku_service import upsert_manual_sku

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/product", tags=["Product"])


@router.get("/salemenus")
async def list_salemenus(offset: int = 0, limit: int = 100) -> dict[str, list[dict[str, str]]]:
    """List available sale menus and normalize shape for frontend."""
    try:
        client = get_guanmai_client()
        if not client.is_configured:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Guanmai API credentials not configured",
            )

        menus = await client.list_salemenus(offset=offset, limit=limit)

        normalized: list[dict[str, str]] = []
        for menu in menus:
            menu_id = str(
                menu.get("id")
                or menu.get("salemenu_id")
                or menu.get("menu_id")
                or ""
            ).strip()
            if not menu_id:
                continue

            menu_name = str(
                menu.get("name")
                or menu.get("salemenu_name")
                or menu.get("menu_name")
                or menu.get("title")
                or menu_id
            ).strip()
            normalized.append({"id": menu_id, "name": menu_name})

        return {"data": normalized}
    except Exception as exc:
        logger.exception("Failed to fetch sale menus")
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/categories")
async def list_categories(level: int = 1) -> dict[str, list[dict]]:
    """List Guanmai product categories."""
    try:
        client = get_guanmai_client()
        categories = await client.list_categories(level=level)
        return {"data": categories}
    except Exception as exc:
        logger.exception("Failed to fetch product categories")
        raise HTTPException(status_code=500, detail=str(exc))


class SpuCreateRequest(BaseModel):
    spu_name: str = Field(..., description="Standard product name")
    std_unit_name: str = Field(..., description="Standard unit")
    pinlei_id: str = Field(..., description="Category ID")


class SkuCreateRequest(BaseModel):
    salemenu_id: str = Field(..., description="Target salemenu ID")
    spu_id: str = Field(None, description="Existing SPU ID")
    sku_name: str = Field(..., description="SKU name")
    sale_price: float = Field(..., description="Sale price")
    sale_unit_name: str = Field(..., description="Sale unit")
    pinlei_id: str = Field(None, description="Category ID for auto-creating SPU")


@router.post("/spu")
async def create_spu(req: SpuCreateRequest) -> dict[str, str]:
    """Create a new SPU in Guanmai."""
    try:
        client = get_guanmai_client()
        spu_id = await client.create_spu(
            spu_name=req.spu_name,
            std_unit_name=req.std_unit_name,
            pinlei_id=req.pinlei_id,
        )
        return {"spu_id": spu_id, "message": "SPU created successfully"}
    except Exception as exc:
        logger.exception("Failed to create SPU")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/sku")
async def create_sku(
    req: SkuCreateRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Create a new SKU and add it to the specified salemenu."""
    try:
        client = get_guanmai_client()

        spu_id = req.spu_id
        if not spu_id:
            if not req.pinlei_id:
                raise HTTPException(400, "pinlei_id is required to create a new SPU.")
            logger.info("Auto-creating SPU for %s", req.sku_name)
            spu_id = await client.create_spu(
                spu_name=req.sku_name,
                std_unit_name=req.sale_unit_name,
                pinlei_id=req.pinlei_id,
            )

        sku_id = await client.create_sku(
            salemenu_id=req.salemenu_id,
            spu_id=spu_id,
            sku_name=req.sku_name,
            sale_price=req.sale_price,
            sale_unit_name=req.sale_unit_name,
        )

        # Keep local cache in sync for immediate retry/matching.
        await upsert_manual_sku(
            db,
            gm_sku_id=sku_id,
            name=req.sku_name,
            salemenu_id=req.salemenu_id,
            sale_unit_name=req.sale_unit_name,
            sale_price=req.sale_price,
            spu_id=spu_id,
            pinlei_id=req.pinlei_id,
        )

        return {
            "sku_id": sku_id,
            "message": "SKU created and added to salemenu successfully",
        }
    except Exception as exc:
        logger.exception("Failed to create SKU")
        raise HTTPException(status_code=500, detail=str(exc))
