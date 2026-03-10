"""Guanmai OpenAPI client.

Based on official sample code. Endpoints use:
    Base URL: https://open.guanmai.cn/v1/api/
    Auth: POST /auth/access_token/get/1.0  {appid, secret}
    Token passed as query param: ?access_token=xxx
"""

import logging
import time
import uuid
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class GuanmaiClient:
    """Client for Guanmai OpenAPI."""

    BASE_URL = "https://open.guanmai.cn/v1/api"

    def __init__(self, appid: str = "", secret: str = ""):
        self._appid = appid
        self._secret = secret
        self._access_token: str = ""
        self._token_expires: float = 0.0
        self._http: httpx.AsyncClient | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self._appid and self._secret)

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

        appid = self._appid
        secret = self._secret

        client = self._get_http()
        resp = await client.post(
            f"{self.BASE_URL}/auth/access_token/get/1.0",
            json={
                "appid": appid,
                "secret": secret,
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
            req_id = uuid.uuid4().hex
            try:
                client = self._get_http()
                logger.info(
                    "Guanmai API GET: url=%s%s, req_id=%s, params=%s",
                    self.BASE_URL, path, req_id, {k: v for k, v in all_params.items() if k != "access_token"},
                )
                resp = await client.get(
                    f"{self.BASE_URL}{path}",
                    params=all_params,
                    headers={"x-guanmai-request-id": req_id},
                )
                logger.info(
                    "Guanmai API GET response: url=%s%s, req_id=%s, status_code=%d",
                    self.BASE_URL, path, req_id, resp.status_code,
                )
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
            req_id = uuid.uuid4().hex  # random UUID without dashes
            try:
                client = self._get_http()
                logger.info(
                    "Guanmai API POST: url=%s%s, req_id=%s, payload=%s",
                    self.BASE_URL, path, req_id, data or {},
                )
                resp = await client.post(
                    f"{self.BASE_URL}{path}",
                    params={"access_token": token},
                    json=data or {},
                    headers={"x-guanmai-request-id": req_id},
                )
                logger.info(
                    "Guanmai API POST response: path=%s, req_id=%s, status_code=%d",
                    path, req_id, resp.status_code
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

    async def list_categories(self, category1_id: str | None = None, category2_id: str | None = None) -> list[dict]:
        """Fetch product categories (品类/pinlei) list.

        Guanmai hierarchy: 一级分类 → 二级分类 → 品类(pinlei) → SPU → SKU
        This calls /product/pinlei/list/1.0.
        """
        params: dict = {}
        if category1_id:
            params["category1_id"] = category1_id
        if category2_id:
            params["category2_id"] = category2_id
        result = await self._get("/product/pinlei/list/1.0", params=params)
        return result.get("data", [])

    async def list_category1(self) -> list[dict]:
        """Fetch top-level categories (一级分类)."""
        result = await self._get("/product/category1/list/1.0")
        return result.get("data", [])

    async def list_category2(self, category1_id: str | None = None) -> list[dict]:
        """Fetch second-level categories (二级分类)."""
        params: dict = {}
        if category1_id:
            params["category1_id"] = category1_id
        result = await self._get("/product/category2/list/1.0", params=params)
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
        """Fetch complete customer list with pagination."""
        all_customers: list[dict] = []
        offset = 0
        limit = 100  # max per page

        while True:
            result = await self._get("/customer/list/1.0", params={
                "offset": offset,
                "limit": limit,
            })
            data = result.get("data", [])
            if not data:
                break
            all_customers.extend(data)
            if len(data) < limit:
                break  # last page
            offset += limit

        logger.info("Fetched %d total customers from Guanmai", len(all_customers))
        return all_customers

    # ── Order endpoints ──────────────────────────────────────────────

    async def get_default_time_config(self) -> dict:
        """Get the best available service time config for order creation.

        Prefers type=1 (regular) over type=2 (presale).
        Returns the full service time config dict.
        """
        times = await self.list_service_times()
        if not times:
            raise RuntimeError("No service time configurations found in Guanmai")
        # Prefer type=1 configs; fall back to first available
        regular = [t for t in times if t.get("type") == 1]
        return regular[0] if regular else times[0]

    async def get_default_time_config_id(self) -> str:
        """Get the first available time_config_id for order creation."""
        config = await self.get_default_time_config()
        return str(config["time_config_id"])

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
                           If None, auto-fetches the best available one.
            receive_begin_time: e.g. '2026-02-20 06:00:00'
            receive_end_time: e.g. '2026-02-20 22:00:00'
        """
        from datetime import datetime, timedelta

        # Auto-fetch time config if not provided
        config = None
        if not time_config_id:
            config = await self.get_default_time_config()
            time_config_id = str(config["time_config_id"])

        # Auto-compute receive times from the service time config
        if (not receive_begin_time or not receive_end_time) and config:
            rtl = config.get("receive_time_limit", {})
            s_span = int(rtl.get("s_span_time", 1))
            e_span = int(rtl.get("e_span_time", 1))
            start_hm = rtl.get("start", "06:00")
            end_hm = rtl.get("end", "22:00")

            base = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            sh, sm = (int(x) for x in start_hm.split(":"))
            eh, em = (int(x) for x in end_hm.split(":"))

            begin_dt = (base + timedelta(days=s_span)).replace(hour=sh, minute=sm)
            end_dt = (base + timedelta(days=e_span)).replace(hour=eh, minute=em)

            receive_begin_time = receive_begin_time or begin_dt.strftime("%Y-%m-%d %H:%M:%S")
            receive_end_time = receive_end_time or end_dt.strftime("%Y-%m-%d %H:%M:%S")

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
        logger.info(">>> create_order payload: %s", payload)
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
        logger.info(">>> add_order_sku payload: %s", payload)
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
        logger.info(">>> update_order_sku payload: %s", payload)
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

    # ── Quota / Subscription Management ──────────────────────────────

    async def get_subscription_quota(self) -> dict:
        """获取租户智能录单额度信息.

        Returns:
            dict with keys: id, group_id, name, is_active, available_quota,
            open_time, create_time, update_time
        """
        result = await self._get("/orderagent/get/1.0")
        if result.get("code") != 0:
            raise RuntimeError(f"获取额度失败: {result.get('msg', 'unknown')}")
        return result.get("data", {})

    async def consume_quota(
        self,
        customer_id: str,
        order_count: int = 1,
        order_line_count: int = 0,
    ) -> dict:
        """上报智能录单消耗额度.

        Args:
            customer_id: 观麦客户 ID (下单对象)
            order_count: 订单数量，通常为 1
            order_line_count: 订单商品行数 (SKU 种类数)

        Returns:
            API 响应 {code, msg}
        """
        result = await self._post(
            "/orderagent/quota-consume/1.0",
            data={
                "customer_id": customer_id,
                "order_count": order_count,
                "order_line_count": order_line_count,
            },
        )
        if result.get("code") != 0:
            logger.warning(
                "Quota consumption report failed for customer %s: %s",
                customer_id, result.get("msg"),
            )
        else:
            logger.info(
                "Quota consumed: customer=%s, orders=%d, lines=%d",
                customer_id, order_count, order_line_count,
            )
        return result

    async def get_customer_recent_orders(
        self,
        customer_id: str | None = None,
        days: int = 30,
        limit: int = 50,
    ) -> list[dict]:
        """Fetch recent orders for LLM context (READ-ONLY).

        Uses GET /order/list/1.0 to retrieve recent orders.
        Returns simplified order dicts with product details.
        """
        from datetime import datetime, timedelta

        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        token = await self._ensure_token()
        client = self._get_http()

        params: dict = {
            "access_token": token,
            "query_type": 2,  # by delivery date
            "start_date": start_date,
            "end_date": end_date,
            "offset": 0,
            "limit": limit,
        }
        if customer_id:
            params["customer_id"] = customer_id

        try:
            resp = await client.get(
                f"{self.BASE_URL}/order/list/1.0",
                params=params,
            )
            resp.raise_for_status()
            result = resp.json()

            if result.get("code") != 0:
                logger.warning(
                    "Order list API error: code=%s, msg=%s",
                    result.get("code"), result.get("msg"),
                )
                return []

            orders = result.get("data") or []
            if not isinstance(orders, list):
                return []

            # Simplify for LLM context
            # Note: list API doesn't include per-SKU details,
            # but includes customer, date, total, and remark
            simplified = []
            for order in orders:
                customer = order.get("customer") or {}
                simplified.append({
                    "order_id": order.get("order_id", ""),
                    "customer_name": customer.get("customer_name", ""),
                    "receive_date": (order.get("receive_begin_time") or "")[:10],
                    "total_price": order.get("total_price"),
                    "status": order.get("status"),
                    "remark": order.get("last_remark") or order.get("remark") or "",
                })
            return simplified

        except Exception as e:
            logger.error("Failed to fetch customer recent orders: %s", e)
            return []


# Module-level singleton (uses global env credentials)
_client: GuanmaiClient | None = None

# Per-merchant client cache
_merchant_clients: dict[str, GuanmaiClient] = {}


def get_guanmai_client() -> GuanmaiClient:
    """Get or create the Guanmai API client singleton (global credentials)."""
    global _client
    if _client is None:
        _client = GuanmaiClient()
    return _client


def get_guanmai_client_for_merchant(merchant) -> GuanmaiClient:
    """Get or create a GuanmaiClient for a specific merchant.

    Uses the merchant's own gm_appid/gm_secret if available,
    otherwise falls back to the global singleton.
    """
    if not merchant.gm_appid or not merchant.gm_secret:
        raise RuntimeError(
            f"商户 '{merchant.name}' 未配置观麦 API 凭证 (gm_appid/gm_secret)，"
            "请在超级管理后台编辑该商户并填写 AppID 和 Secret"
        )

    key = str(merchant.id)
    if key not in _merchant_clients:
        _merchant_clients[key] = GuanmaiClient(
            appid=merchant.gm_appid,
            secret=merchant.gm_secret,
        )
    return _merchant_clients[key]
