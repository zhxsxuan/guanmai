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
        self._http: httpx.AsyncClient | None = None

    @property
    def is_configured(self) -> bool:
        return bool(settings.gm_appid and settings.gm_secret)

    def _get_http(self) -> httpx.AsyncClient:
        """Get or create a persistent HTTP client."""
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(timeout=60.0, trust_env=False)
        return self._http

    def _reset_http(self) -> None:
        """Close and reset the HTTP client (forces fresh connection)."""
        if self._http and not self._http.is_closed:
            # Schedule close but don't await (fire and forget)
            import asyncio
            try:
                asyncio.get_event_loop().create_task(self._http.aclose())
            except RuntimeError:
                pass
        self._http = None

    async def _ensure_token(self) -> str:
        """Get valid access_token, refreshing if expired."""
        if self._access_token and time.time() < self._token_expires:
            return self._access_token

        if not self.is_configured:
            raise RuntimeError("Guanmai API credentials not configured (GM_APPID / GM_SECRET)")

        client = self._get_http()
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
        """Make authenticated GET request with retry on connection errors."""
        token = await self._ensure_token()
        all_params = {"access_token": token}
        if params:
            all_params.update(params)

        max_retries = 3
        for attempt in range(max_retries):
            try:
                client = self._get_http()
                resp = await client.get(f"{self.BASE_URL}{path}", params=all_params)
                resp.raise_for_status()
                return resp.json()
            except (httpx.ReadError, httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadTimeout) as e:
                logger.warning("HTTP connection error on attempt %d/%d: %s", attempt + 1, max_retries, e)
                self._reset_http()
                if attempt == max_retries - 1:
                    raise

    async def _post(self, path: str, data: dict | None = None) -> Any:
        """Make authenticated POST request with retry on connection errors."""
        token = await self._ensure_token()

        max_retries = 3
        for attempt in range(max_retries):
            try:
                client = self._get_http()
                resp = await client.post(
                    f"{self.BASE_URL}{path}",
                    params={"access_token": token},
                    json=data or {},
                )
                resp.raise_for_status()
                return resp.json()
            except (httpx.ReadError, httpx.ConnectError, httpx.RemoteProtocolError) as e:
                logger.warning("HTTP connection error on attempt %d/%d: %s", attempt + 1, max_retries, e)
                self._reset_http()
                if attempt == max_retries - 1:
                    raise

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
        receive_begin_time: str | None = None,
        receive_end_time: str | None = None,
    ) -> dict:
        """Create order in Guanmai system.

        Args:
            customer_id: Guanmai customer/shop ID (sid)
            products: List of {sku_id, amount, unit_price(optional)}
            receive_begin_time: e.g. '2026-02-20 06:00:00'
            receive_end_time: e.g. '2026-02-20 22:00:00'
        """
        payload: dict = {
            "sid": customer_id,
            "products": products,
        }
        if receive_begin_time:
            payload["receive_begin_time"] = receive_begin_time
        if receive_end_time:
            payload["receive_end_time"] = receive_end_time
        result = await self._post("/order/create/1.0", payload)
        return result

    async def list_customer_skus(
        self,
        customer_id: str,
        offset: int = 0,
        limit: int = 100,
    ) -> list[dict]:
        """Fetch SKU list scoped to a specific customer's price list.

        In Guanmai, SKUs belong to a customer's 报价单 (salemenu),
        so the same product has different SKU IDs for different customers.
        """
        result = await self._get(
            "/product/sku/list/1.0",
            params={"sid": customer_id, "offset": offset, "limit": limit},
        )
        return result.get("data", [])

    async def list_all_customer_skus(self, customer_id: str) -> list[dict]:
        """Fetch ALL SKUs for a specific customer by paginating."""
        all_skus: list[dict] = []
        offset = 0
        batch_size = 100

        while True:
            batch = await self.list_customer_skus(
                customer_id, offset=offset, limit=batch_size,
            )
            if not batch:
                break
            all_skus.extend(batch)
            if len(batch) < batch_size:
                break
            offset += batch_size

        logger.info("Fetched %d SKUs for customer %s", len(all_skus), customer_id)
        return all_skus


# Module-level singleton
_client: GuanmaiClient | None = None


def get_guanmai_client() -> GuanmaiClient:
    """Get or create the Guanmai API client singleton."""
    global _client
    if _client is None:
        _client = GuanmaiClient()
    return _client
