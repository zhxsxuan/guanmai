"""SKU matching service: 3-layer matching algorithm.

Matching priority:
    1. Exact match   — raw_name equals SKU name or alias         → confidence 0.95
    2. Contains match — raw_name contains or is contained by SKU → confidence 0.80
    3. Edit distance  — Levenshtein similarity above threshold    → confidence 0.5-0.75

Below threshold (default 0.7) → marked for human review.
"""

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sku import SKUCache

logger = logging.getLogger(__name__)


# ── Levenshtein distance (pure Python, no extra deps) ────────────────

def _levenshtein(s1: str, s2: str) -> int:
    """Compute Levenshtein edit distance between two strings."""
    if len(s1) < len(s2):
        return _levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)

    prev_row = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            # insertion, deletion, substitution
            curr_row.append(min(
                prev_row[j + 1] + 1,
                curr_row[j] + 1,
                prev_row[j] + (0 if c1 == c2 else 1),
            ))
        prev_row = curr_row
    return prev_row[-1]


def _similarity(s1: str, s2: str) -> float:
    """String similarity: 1.0 = identical, 0.0 = completely different."""
    if not s1 or not s2:
        return 0.0
    max_len = max(len(s1), len(s2))
    dist = _levenshtein(s1, s2)
    return 1.0 - dist / max_len


# ── SKU matching ─────────────────────────────────────────────────────

class SKUMatcher:
    """Match raw product names to SKU catalog entries."""

    def __init__(self, skus: list[SKUCache]):
        """Build index from SKU list for fast matching."""
        self._skus = skus
        # Build name → SKU lookup (lowercase for case-insensitive matching)
        self._exact: dict[str, SKUCache] = {}
        for sku in skus:
            self._exact[sku.name.strip().lower()] = sku
            for alias in (sku.aliases or []):
                if alias:
                    self._exact[alias.strip().lower()] = sku

    def match(self, raw_name: str) -> dict[str, Any]:
        """Match a raw product name to a SKU.

        Returns dict with:
            gm_sku_id: str | None
            sku_name: str | None
            confidence: float  (0.0 - 1.0)
        """
        if not raw_name or not self._skus:
            return {"gm_sku_id": None, "sku_name": None, "confidence": 0.0, "sale_unit": None}

        query = raw_name.strip().lower()

        # Layer 1: Exact match (name or alias)
        if query in self._exact:
            sku = self._exact[query]
            return {
                "gm_sku_id": sku.gm_sku_id,
                "sku_name": sku.name,
                "confidence": 0.95,
                "sale_price": sku.sale_price,
                "sale_unit": sku.sale_unit,
            }

        # Layer 2: Contains match — require >=2 char overlap
        best_contains: SKUCache | None = None
        best_contains_score = 0.0
        for sku in self._skus:
            names = [sku.name.strip().lower()] + [
                a.strip().lower() for a in (sku.aliases or []) if a
            ]
            for name in names:
                if query in name or name in query:
                    shorter = min(len(query), len(name))
                    longer = max(len(query), len(name))
                    if shorter < 2:
                        continue
                    overlap = shorter / longer
                    score = 0.75 + 0.05 * overlap  # 0.75 - 0.80
                    if score > best_contains_score:
                        best_contains = sku
                        best_contains_score = score

        if best_contains and best_contains_score >= 0.75:
            return {
                "gm_sku_id": best_contains.gm_sku_id,
                "sku_name": best_contains.name,
                "confidence": round(best_contains_score, 2),
                "sale_price": best_contains.sale_price,
                "sale_unit": best_contains.sale_unit,
            }

        # Layer 3: Edit distance — stricter threshold for short strings
        best_edit: SKUCache | None = None
        best_edit_sim = 0.0
        for sku in self._skus:
            names = [sku.name.strip().lower()] + [
                a.strip().lower() for a in (sku.aliases or []) if a
            ]
            for name in names:
                sim = _similarity(query, name)
                if sim > best_edit_sim:
                    best_edit = sku
                    best_edit_sim = sim

        min_sim = 0.65
        if best_edit and best_edit_sim >= min_sim:
            confidence = 0.5 + (best_edit_sim - 0.4) * (0.25 / 0.6)
            return {
                "gm_sku_id": best_edit.gm_sku_id,
                "sku_name": best_edit.name,
                "confidence": round(min(confidence, 0.75), 2),
                "sale_price": best_edit.sale_price,
                "sale_unit": best_edit.sale_unit,
            }

        # No match
        return {"gm_sku_id": None, "sku_name": None, "confidence": 0.0, "sale_price": None, "sale_unit": None}

    def match_top_candidates(self, raw_name: str, n: int = 5) -> list[dict[str, Any]]:
        """Return top N SKU candidates from all matching layers.

        Uses a lower threshold for edit distance (0.4) to gather more
        candidates for downstream LLM reranking.
        """
        if not raw_name or not self._skus:
            return []

        query = raw_name.strip().lower()
        candidates: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Layer 1: Exact match
        if query in self._exact:
            sku = self._exact[query]
            candidates.append({
                "gm_sku_id": sku.gm_sku_id,
                "sku_name": sku.name,
                "confidence": 0.95,
                "sale_price": sku.sale_price,
                "sale_unit": sku.sale_unit,
                "match_type": "exact",
            })
            seen_ids.add(sku.gm_sku_id)

        # Layer 2: Contains match
        for sku in self._skus:
            if sku.gm_sku_id in seen_ids:
                continue
            names = [sku.name.strip().lower()] + [
                a.strip().lower() for a in (sku.aliases or []) if a
            ]
            for name in names:
                if query in name or name in query:
                    shorter = min(len(query), len(name))
                    longer = max(len(query), len(name))
                    if shorter < 2:
                        continue
                    overlap = shorter / longer
                    score = 0.75 + 0.05 * overlap
                    candidates.append({
                        "gm_sku_id": sku.gm_sku_id,
                        "sku_name": sku.name,
                        "confidence": round(score, 2),
                        "sale_price": sku.sale_price,
                        "sale_unit": sku.sale_unit,
                        "match_type": "contains",
                    })
                    seen_ids.add(sku.gm_sku_id)
                    break

        # Layer 3: Edit distance — lower threshold to gather more options for LLM
        edit_pool: list[tuple[float, SKUCache]] = []
        for sku in self._skus:
            if sku.gm_sku_id in seen_ids:
                continue
            names = [sku.name.strip().lower()] + [
                a.strip().lower() for a in (sku.aliases or []) if a
            ]
            best_sim = 0.0
            for name in names:
                sim = _similarity(query, name)
                if sim > best_sim:
                    best_sim = sim
            if best_sim >= 0.4:
                edit_pool.append((best_sim, sku))

        edit_pool.sort(key=lambda x: x[0], reverse=True)
        remaining = max(0, n - len(candidates))
        for sim, sku in edit_pool[:remaining]:
            confidence = 0.5 + (sim - 0.4) * (0.25 / 0.6)
            candidates.append({
                "gm_sku_id": sku.gm_sku_id,
                "sku_name": sku.name,
                "confidence": round(min(confidence, 0.75), 2),
                "sale_price": sku.sale_price,
                "sale_unit": sku.sale_unit,
                "match_type": "edit_distance",
            })

        candidates.sort(key=lambda x: x["confidence"], reverse=True)
        return candidates[:n]


async def load_sku_catalog(
    db: AsyncSession,
    customer_id: str | None = None,
    salemenu_ids: list[str] | None = None,
) -> list[SKUCache]:
    """Load active SKUs from the local cache.

    If salemenu_ids is provided, returns all SKUs belonging to those salemenus.
    If customer_id is provided, only returns SKUs belonging to that customer's
    price list. Otherwise returns all active SKUs (legacy / fallback).
    """
    query = select(SKUCache).where(SKUCache.is_active.is_(True))
    if salemenu_ids:
        query = query.where(SKUCache.salemenu_id.in_(salemenu_ids))
    elif customer_id:
        query = query.where(SKUCache.gm_customer_id == customer_id)
    result = await db.execute(query)
    return list(result.scalars().all())


async def match_items(
    db: AsyncSession,
    items: list[dict],
    customer_id: str | None = None,
    salemenu_ids: list[str] | None = None,
) -> list[dict]:
    """Match a list of parsed items to SKUs.

    If salemenu_ids is provided, matches against the union of those salemenus.
    If customer_id is provided, only matches against that customer's SKUs.
    Modifies items in-place, filling in suggest_sku_id, suggest_sku_name,
    and confidence.
    """
    skus = await load_sku_catalog(db, customer_id=customer_id, salemenu_ids=salemenu_ids)
    if not skus:
        context = f" for salemenus {salemenu_ids}" if salemenu_ids else (f" for customer {customer_id}" if customer_id else "")
        logger.warning("No SKUs in cache%s — skipping matching", context)
        return items

    matcher = SKUMatcher(skus)
    matched_count = 0
    for item in items:
        raw_name = item.get("raw_name", "")
        result = matcher.match(raw_name)
        item["suggest_sku_id"] = result["gm_sku_id"]
        item["suggest_sku_name"] = result["sku_name"]
        item["confidence"] = result["confidence"]
        item["unit_price"] = result.get("sale_price")
        if result["gm_sku_id"]:
            matched_count += 1

    logger.info("SKU matching: %d/%d items matched", matched_count, len(items))
    return items


async def get_candidates_for_items(
    db: AsyncSession,
    items: list[dict],
    customer_id: str | None = None,
    salemenu_ids: list[str] | None = None,
    n_candidates: int = 5,
) -> list[dict]:
    """Get top N SKU candidates for each item.

    Enriches each item with a ``candidates`` list containing the top matches
    from all three matching layers.  The caller (typically LLM reranking)
    uses these candidates to select the best one.
    """
    skus = await load_sku_catalog(db, customer_id=customer_id, salemenu_ids=salemenu_ids)
    if not skus:
        for item in items:
            item["candidates"] = []
        return items

    matcher = SKUMatcher(skus)
    for item in items:
        raw_name = item.get("raw_name", "")
        item["candidates"] = matcher.match_top_candidates(raw_name, n=n_candidates)
    return items


async def upsert_manual_sku(
    db: AsyncSession,
    *,
    gm_sku_id: str,
    name: str,
    salemenu_id: str,
    sale_unit_name: str,
    sale_price: float,
    spu_id: str | None = None,
    pinlei_id: str | None = None,
    gm_customer_id: str = "",
) -> SKUCache:
    """Create or update a manually created SKU in local cache.

    This keeps local matching data in sync right after a manual Guanmai SKU creation,
    so retry parsing can immediately hit the new SKU.
    """
    result = await db.execute(
        select(SKUCache).where(
            SKUCache.gm_sku_id == gm_sku_id,
            SKUCache.gm_customer_id == gm_customer_id,
        )
    )
    sku = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if sku is None:
        sku = SKUCache(
            gm_sku_id=gm_sku_id,
            gm_customer_id=gm_customer_id,
            name=name,
            aliases=[],
            spu_id=spu_id,
            pinlei_id=pinlei_id,
            std_unit=sale_unit_name,
            sale_unit=sale_unit_name,
            sale_ratio=1.0,
            sale_price=sale_price,
            std_sale_price=sale_price,
            salemenu_id=salemenu_id,
            state=1,
            is_active=True,
            synced_at=now,
        )
        db.add(sku)
    else:
        sku.name = name
        sku.spu_id = spu_id
        sku.pinlei_id = pinlei_id
        sku.std_unit = sale_unit_name
        sku.sale_unit = sale_unit_name
        sku.sale_ratio = 1.0
        sku.sale_price = sale_price
        sku.std_sale_price = sale_price
        sku.salemenu_id = salemenu_id
        sku.state = 1
        sku.is_active = True
        sku.synced_at = now

    await db.flush()
    await db.refresh(sku)
    return sku
