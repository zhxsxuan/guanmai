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

    async def list_salemenus(self, offset: int = 0, limit: int = 100) -> list[dict]:
        """Fetch sale menus (报价单) list."""
        result = await self._get(
            "/product/salemenu/list/1.0",
            params={"offset": offset, "limit": limit},
        )
        return result.get("data", [])

    async def create_spu(self, spu_name: str, std_unit_name: str, pinlei_id: str) -> str:
        """Create a standard product (SPU) and return its ID."""
        payload = {
            "spu_name": spu_name,
            "std_unit_name": std_unit_name,
            "pinlei_id": pinlei_id,
        }
        result = await self._post("/product/spu/create/1.0", payload)
        if result.get("code") != 0:
            raise RuntimeError(f"Failed to create SPU: {result.get('msg')}")
        return str(result.get("data", {}).get("spu_id"))

    async def create_sku(
        self,
        salemenu_id: str,
        spu_id: str,
        sku_name: str,
        sale_price: float,
        sale_unit_name: str,
    ) -> str:
        """Create a SKU linked to a specific salemenu and SPU."""
        payload = {
            "salemenu_id": salemenu_id,
            "spu_id": spu_id,
            "sku_name": sku_name,
            "sale_price": sale_price,
            "sale_unit_name": sale_unit_name,
            "sale_ratio": 1.0,  # default ratio to SPU std_unit
            "sale_desc": "",
            "is_price_timing": 0,
            "is_weigh": 1,      # Default to weighable 
            "status": 1,        # 1 = active
        }
        result = await self._post("/product/sku/create/1.0", payload)
        if result.get("code") != 0:
            raise RuntimeError(f"Failed to create SKU: {result.get('msg')}")
        return str(result.get("data", {}).get("sku_id"))


    # ── Order Management ─────────────────────────────────────────────

    async def list_service_times(self) -> list[dict]:
        """Fetch available service time configurations for orders."""
        result = await self._get("/product/station_service_time/list/1.0")
        return result.get("data", [])

    async def get_receive_times(self, time_config_id: str) -> list[dict]:
        """Fetch selectable receive time slots for a time config."""
        result = await self._get(
            "/product/receive_time/get/1.0",
            params={"time_config_id": time_config_id},
        )
        return result.get("data", [])

    # ── Customer endpoints ───────────────────────────────────────────

    async def list_customers(self) -> list[dict]:
        """Fetch customer list."""
        result = await self._get("/customer/list/1.0")
        return result.get("data", [])

    # ── Order endpoints ──────────────────────────────────────────────

    async def get_default_time_config_id(self) -> str:
        """Get the first available time_config_id for order creation."""
        times = await self.list_service_times()
        if not times:
            raise RuntimeError("No service time configurations found in Guanmai")
        return str(times[0]["time_config_id"])

    async def create_order(
        self,
        customer_id: str,
        products: list[dict],
        time_config_id: str | None = None,
        receive_begin_time: str | None = None,
        receive_end_time: str | None = None,
        remark: str | None = None,
    ) -> dict:
        """Create order in Guanmai system.

        Args:
            customer_id: Guanmai customer/shop ID (sid)
            products: List of {sku_id, count, unit_price(optional)}
            time_config_id: Service time config ID (required by API).
                           If None, auto-fetches the first available one.
            receive_begin_time: e.g. '2026-02-20 06:00:00'
            receive_end_time: e.g. '2026-02-20 22:00:00'
        """
        # Auto-fetch time_config_id if not provided
        if not time_config_id:
            time_config_id = await self.get_default_time_config_id()

        payload: dict = {
            "customer_id": customer_id,
            "time_config_id": time_config_id,
            "products": products,
        }
        if receive_begin_time:
            payload["receive_begin_time"] = receive_begin_time
        if receive_end_time:
            payload["receive_end_time"] = receive_end_time
        if remark:
            payload["remark"] = remark
        result = await self._post("/order/create/1.0", payload)
        return result

    async def list_active_orders(
        self,
        customer_id: str,
        start_date: str,
        end_date: str,
    ) -> list[dict]:
        """Fetch active orders for a customer within a date range.

        Args:
            customer_id: Guanmai customer/shop ID (sid)
            start_date: 'YYYY-MM-DD'
            end_date: 'YYYY-MM-DD'

        Returns:
            List of order dicts. We filter for state=1 (未分拣) to allow appending.
        """
        payload = {
            "start_date": start_date,
            "end_date": end_date,
            "customer_id": customer_id,
            "status": 1,  # 1 means un-sorted/pending, so it's safe to modify
            "offset": 0,
            "limit": 100,
        }
        result = await self._post("/order/list/1.1", payload)
        data = (result or {}).get("data") or {}
        return data.get("orders", [])

    async def get_order_detail(self, order_id: str) -> dict:
        """Get details of a specific order, including its current SKUs.

        Args:
            order_id: e.g. 'PL12345678'
        """
        result = await self._get(
            "/order/detail/1.0",
            params={"id": order_id}
        )
        return (result or {}).get("data") or {}

    async def add_order_sku(
        self,
        order_id: str,
        products: list[dict],
    ) -> dict:
        """Add new distinct SKUs to an existing order.

        Args:
            order_id: The target order ID
            products: List of {"sku_id": "...", "count": 2.5, "price": (optional)}
        """
        payload = {
            "order_id": order_id,
            "products": products,
        }
        result = await self._post("/order/sku/create/1.0", payload)
        return result

    async def update_order_sku(
        self,
        order_id: str,
        products: list[dict],
    ) -> dict:
        """Update quantities of existing SKUs in an order.

        Args:
            order_id: The target order ID
            products: List of {"sku_id": "...", "count": 10} (Count is the new TOTAL count)
        """
        payload = {
            "order_id": order_id,
            "products": products,
        }
        result = await self._post("/order/sku/update/1.0", payload)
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
