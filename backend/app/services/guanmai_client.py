"""Guanmai OpenAPI client.

Based on official sample code. Endpoints use:
    Base URL: https://open.guanmai.cn/v1/api/
    Auth: POST /auth/access_token/get/1.0  {appid, secret}
    Token passed as query param: ?access_token=xxx
"""

import logging
import time
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class GuanmaiClient:
    """Client for Guanmai OpenAPI."""

    BASE_URL = "https://open.guanmai.cn/v1/api"

    def __init__(self):
        self._access_token: str = ""
        self._token_expires: float = 0.0

    @property
    def is_configured(self) -> bool:
        return bool(settings.gm_appid and settings.gm_secret)

    async def _ensure_token(self) -> str:
        """Get valid access_token, refreshing if expired."""
        if self._access_token and time.time() < self._token_expires:
            return self._access_token

        if not self.is_configured:
            raise RuntimeError("Guanmai API credentials not configured (GM_APPID / GM_SECRET)")

        async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
            resp = await client.post(
                f"{self.BASE_URL}/auth/access_token/get/1.0",
                json={
                    "appid": settings.gm_appid,
                    "secret": settings.gm_secret,
                },
            )
            resp.raise_for_status()
            data = resp.json()

        if data.get("code") != 0:
            raise RuntimeError(f"Guanmai auth failed: {data.get('msg', 'unknown error')}")

        self._access_token = data["data"]["access_token"]
        # Token valid for 1 hour, refresh 5 minutes early
        self._token_expires = time.time() + 3300
        logger.info("Guanmai access_token refreshed, expires in ~55 min")
        return self._access_token

    async def _get(self, path: str, params: dict | None = None) -> Any:
        """Make authenticated GET request."""
        token = await self._ensure_token()
        all_params = {"access_token": token}
        if params:
            all_params.update(params)

        async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
            resp = await client.get(f"{self.BASE_URL}{path}", params=all_params)
            resp.raise_for_status()
            return resp.json()

    async def _post(self, path: str, data: dict | None = None) -> Any:
        """Make authenticated POST request."""
        token = await self._ensure_token()

        async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
            resp = await client.post(
                f"{self.BASE_URL}{path}",
                params={"access_token": token},
                json=data or {},
            )
            resp.raise_for_status()
            return resp.json()

    # ── Product / SKU endpoints ──────────────────────────────────────

    async def list_categories(self, level: int = 1) -> list[dict]:
        """Fetch category list (level 1 or 2)."""
        result = await self._get(f"/product/category{level}/list/1.0")
        return result.get("data", [])

    async def list_skus(self, offset: int = 0, limit: int = 100) -> list[dict]:
        """Fetch SKU list from Guanmai.

        Returns list of dicts with keys like: id, name, alias,
        std_unit_name, category_id_1, category_id_2, desc, etc.
        """
        result = await self._get(
            "/product/sku/list/1.0",
            params={"offset": offset, "limit": limit},
        )
        return result.get("data", [])

    async def list_all_skus(self) -> list[dict]:
        """Fetch ALL SKUs by paginating through the API."""
        all_skus: list[dict] = []
        offset = 0
        batch_size = 100

        while True:
            batch = await self.list_skus(offset=offset, limit=batch_size)
            if not batch:
                break
            all_skus.extend(batch)
            if len(batch) < batch_size:
                break
            offset += batch_size

        logger.info("Fetched %d SKUs from Guanmai", len(all_skus))
        return all_skus

    # ── Customer endpoints ───────────────────────────────────────────

    async def list_customers(self) -> list[dict]:
        """Fetch customer list."""
        result = await self._get("/customer/list/1.0")
        return result.get("data", [])

    # ── Order endpoints ──────────────────────────────────────────────

    async def create_order(
        self,
        customer_id: str,
        products: list[dict],
    ) -> dict:
        """Create order in Guanmai system.

        Args:
            customer_id: Guanmai customer/shop ID (sid)
            products: List of {sku_id, amount, unit_price(分)}
        """
        result = await self._post("/order/create/1.0", {
            "sid": customer_id,
            "products": products,
        })
        return result


# Module-level singleton
_client: GuanmaiClient | None = None


def get_guanmai_client() -> GuanmaiClient:
    """Get or create the Guanmai API client singleton."""
    global _client
    if _client is None:
        _client = GuanmaiClient()
    return _client
