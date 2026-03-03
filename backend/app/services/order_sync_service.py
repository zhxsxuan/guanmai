"""Order sync service — read-only historical order sync from Guanmai.

IMPORTANT: This service is READ-ONLY. It NEVER calls any create/update/delete
API on Guanmai. Only list and detail endpoints are used.
"""

import logging
import uuid as uuid_mod
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.historical_order import HistoricalOrder
from app.services.guanmai_client import GuanmaiClient

logger = logging.getLogger(__name__)


class OrderSyncService:
    """Sync historical orders from Guanmai into our database (read-only)."""

    def __init__(self, db: AsyncSession, client: GuanmaiClient, merchant_id: str):
        self.db = db
        self.client = client
        # Ensure merchant_id is a proper UUID object for SQLAlchemy
        self.merchant_id = uuid_mod.UUID(merchant_id) if isinstance(merchant_id, str) else merchant_id

    async def sync_all_orders(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict:
        """Pull all historical orders from Guanmai and upsert into DB.

        Args:
            start_date: 'YYYY-MM-DD', defaults to 1 year ago
            end_date: 'YYYY-MM-DD', defaults to today

        Returns:
            dict with sync stats {total, inserted, updated}
        """
        if not end_date:
            end_date = datetime.now().strftime("%Y-%m-%d")
        if not start_date:
            start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")

        logger.info(
            "Starting order sync for merchant %s: %s → %s",
            self.merchant_id, start_date, end_date,
        )

        total = 0
        inserted = 0
        updated = 0

        # Paginate through orders using the list API
        # We chunk by month to avoid hitting API limits
        current_start = datetime.strptime(start_date, "%Y-%m-%d")
        final_end = datetime.strptime(end_date, "%Y-%m-%d")

        while current_start <= final_end:
            current_end = min(
                current_start + timedelta(days=30),
                final_end,
            )
            chunk_start = current_start.strftime("%Y-%m-%d")
            chunk_end = current_end.strftime("%Y-%m-%d")

            logger.info("Syncing chunk: %s → %s", chunk_start, chunk_end)

            try:
                stats = await self._sync_date_range(chunk_start, chunk_end)
                total += stats["total"]
                inserted += stats["inserted"]
                updated += stats["updated"]
            except Exception as e:
                logger.error(
                    "Failed to sync chunk %s → %s: %s",
                    chunk_start, chunk_end, e,
                )

            current_start = current_end + timedelta(days=1)

        await self.db.commit()

        logger.info(
            "Sync complete for merchant %s: total=%d, inserted=%d, updated=%d",
            self.merchant_id, total, inserted, updated,
        )
        return {"total": total, "inserted": inserted, "updated": updated}

    async def _sync_date_range(self, start_date: str, end_date: str) -> dict:
        """Sync orders within a specific date range.

        Uses GET /order/list/1.0 — READ-ONLY list endpoint.
        Response data is a list of order dicts (not wrapped in {orders: [...]}).
        """
        total = 0
        inserted = 0
        updated = 0
        offset = 0
        limit = 100

        while True:
            # READ-ONLY: only calling list endpoint via GET
            token = await self.client._ensure_token()
            http = self.client._get_http()
            resp = await http.get(
                f"{self.client.BASE_URL}/order/list/1.0",
                params={
                    "access_token": token,
                    "query_type": 2,  # 2 = by delivery date
                    "start_date": start_date,
                    "end_date": end_date,
                    "offset": offset,
                    "limit": limit,
                },
            )
            resp.raise_for_status()
            result = resp.json()

            if result.get("code") != 0:
                logger.warning(
                    "Order list API error: code=%s, msg=%s",
                    result.get("code"), result.get("msg"),
                )
                break

            # data is a list of order dicts
            orders = result.get("data") or []
            if not isinstance(orders, list):
                orders = []

            if not orders:
                break

            for order in orders:
                action = await self._upsert_order(order)
                total += 1
                if action == "inserted":
                    inserted += 1
                elif action == "updated":
                    updated += 1

            if len(orders) < limit:
                break
            offset += limit

        return {"total": total, "inserted": inserted, "updated": updated}

    async def _upsert_order(self, order: dict) -> str:
        """Insert or update a single historical order."""
        gm_order_id = str(order.get("order_id", ""))
        if not gm_order_id:
            return "skipped"

        # Parse order data
        customer = order.get("customer") or {}
        customer_id = str(customer.get("customer_id", "") or order.get("customer_id", ""))
        customer_name = customer.get("customer_name", "") or customer.get("resname", "")
        receive_time = order.get("receive_begin_time", "")
        receive_date = receive_time[:10] if receive_time else None

        # Parse order creation time
        order_created = None
        create_time = order.get("freight_date_time") or order.get("date_time")
        if create_time:
            try:
                order_created = datetime.fromisoformat(create_time.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        # Parse total price
        total_price = None
        try:
            total_price = float(order.get("total_price", 0))
        except (ValueError, TypeError):
            pass

        # Check if exists
        existing = await self.db.execute(
            select(HistoricalOrder).where(
                HistoricalOrder.merchant_id == self.merchant_id,
                HistoricalOrder.gm_order_id == gm_order_id,
            )
        )
        row = existing.scalar_one_or_none()

        if row:
            # Update existing
            row.order_data = order
            row.customer_id = customer_id
            row.customer_name = customer_name
            row.total_price = total_price
            row.status = order.get("status")
            row.receive_date = receive_date
            row.order_created_at = order_created
            row.synced_at = datetime.utcnow()
            return "updated"
        else:
            # Insert new
            new_order = HistoricalOrder(
                merchant_id=self.merchant_id,
                gm_order_id=gm_order_id,
                customer_id=customer_id,
                customer_name=customer_name,
                order_data=order,
                total_price=total_price,
                status=order.get("status"),
                receive_date=receive_date,
                order_created_at=order_created,
                synced_at=datetime.utcnow(),
            )
            self.db.add(new_order)
            return "inserted"

