"""Task service: business logic for order task CRUD and confirmation."""
import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order_task import OrderTask, TaskStatus
from app.schemas.task import (
    AIParseResult,
    HumanEditResult,
    TaskConfirm,
    TaskCreate,
    TaskUpdate,
)


class TaskService:
    """Service class for order task operations.

    All queries are scoped to a specific merchant_id for data isolation.
    """

    def __init__(self, db: AsyncSession, merchant_id: UUID) -> None:
        self.db = db
        self.merchant_id = merchant_id

    async def get_stats(self) -> dict[str, int]:
        """Get task count grouped by status for the current merchant."""
        result = await self.db.execute(
            select(OrderTask.status, func.count(OrderTask.id))
            .where(OrderTask.merchant_id == self.merchant_id)
            .group_by(OrderTask.status)
        )
        counts = {row[0].value: row[1] for row in result.all()}
        return {
            "pending": counts.get("pending", 0),
            "reviewing": counts.get("reviewing", 0),
            "submitted": counts.get("submitted", 0),
            "done": counts.get("done", 0),
            "failed": counts.get("failed", 0),
        }

    async def list_tasks(
        self,
        *,
        status: TaskStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[OrderTask], int]:
        """List tasks with optional status filter and pagination."""
        query = select(OrderTask).where(OrderTask.merchant_id == self.merchant_id)
        count_query = select(func.count(OrderTask.id)).where(
            OrderTask.merchant_id == self.merchant_id
        )

        if status is not None:
            query = query.where(OrderTask.status == status)
            count_query = count_query.where(OrderTask.status == status)

        # Total count
        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        # Paginated results
        query = query.order_by(OrderTask.created_at.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        tasks = list(result.scalars().all())

        return tasks, total

    async def get_task(self, task_id: UUID) -> OrderTask | None:
        """Get a single task by ID (scoped to merchant)."""
        result = await self.db.execute(
            select(OrderTask).where(
                OrderTask.id == task_id,
                OrderTask.merchant_id == self.merchant_id,
            )
        )
        return result.scalar_one_or_none()

    async def create_task(self, data: TaskCreate) -> OrderTask:
        """Create a new order task."""
        task = OrderTask(
            source_event_id=data.source_event_id,
            merchant_id=self.merchant_id,
            group_id=data.group_id,
            user_id=data.user_id,
            message_type=data.message_type,
            raw_text=data.raw_text,
            raw_media_url=data.raw_media_url,
            ai_result_json=(
                data.ai_result.model_dump() if data.ai_result else None
            ),
            status=TaskStatus.PENDING,
        )
        self.db.add(task)
        await self.db.flush()
        await self.db.refresh(task)
        return task

    async def update_task(self, task_id: UUID, data: TaskUpdate) -> OrderTask | None:
        """Update task fields (human review edits)."""
        task = await self.get_task(task_id)
        if task is None:
            return None

        if data.human_result is not None:
            task.human_result_json = data.human_result.model_dump()  # type: ignore[assignment]
        if data.status is not None:
            task.status = TaskStatus(data.status.value)

        await self.db.flush()
        await self.db.refresh(task)
        return task

    async def confirm_task(self, task_id: UUID, data: TaskConfirm) -> OrderTask | None:
        """Confirm and finalize task — save human result, call Guanmai API.

        Flow:
            1. Save human-edited result
            2. Look up customer_id from GroupBinding
            3. Assemble products list
            4. Compute receive times (from request, AI result, or defaults)
            5. Call Guanmai order/create API
            6. Record openapi_order_id + mark SUBMITTED
        """
        task = await self.get_task(task_id)
        if task is None:
            return None

        # 1. Save human-edited result
        task.human_result_json = data.human_result.model_dump()  # type: ignore[assignment]

        # 2. Look up customer_id from GroupBinding
        from app.models.merchant import GroupBinding

        binding_result = await self.db.execute(
            select(GroupBinding).where(GroupBinding.wx_group_id == task.group_id)
        )
        binding = binding_result.scalar_one_or_none()
        customer_id = binding.gm_customer_id if binding else None

        if not customer_id:
            task.status = TaskStatus.FAILED
            task.error_message = "该群未绑定观麦客户 ID，请在设置页面配置"
            await self.db.flush()
            await self.db.refresh(task)
            return task

        # 3. Assemble products
        products = [
            {"sku_id": item.sku_id, "amount": str(item.quantity)}
            for item in data.human_result.items
        ]

        # 4. Compute receive times
        receive_begin = data.receive_begin_time
        receive_end = data.receive_end_time

        if not receive_begin or not receive_end:
            # Try AI-extracted date, fallback to next day
            ai_date = None
            if task.ai_result_json and isinstance(task.ai_result_json, dict):
                ai_date = task.ai_result_json.get("receive_date")

            if ai_date:
                target_date = ai_date
            else:
                from datetime import timedelta
                target_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

            receive_begin = receive_begin or f"{target_date} 06:00:00"
            receive_end = receive_end or f"{target_date} 22:00:00"

        # 5. Call Guanmai API
        try:
            from app.services.guanmai_client import get_guanmai_client

            client = get_guanmai_client()
            if not client.is_configured:
                task.status = TaskStatus.FAILED
                task.error_message = "观麦 API 未配置 (GM_APPID / GM_SECRET)"
                await self.db.flush()
                await self.db.refresh(task)
                return task

            result = await client.create_order(
                customer_id=customer_id,
                products=products,
                receive_begin_time=receive_begin,
                receive_end_time=receive_end,
            )

            # 6. Record order ID + mark SUBMITTED
            order_data = result.get("data", {})
            order_id = order_data.get("id") or order_data.get("order_id")
            task.openapi_order_id = str(order_id) if order_id else None
            task.status = TaskStatus.SUBMITTED

            # 7. Notify WeChat group via operator (fire-and-forget)
            import asyncio
            from app.api.webhook import notify_wechat_group

            item_count = len(data.human_result.items)
            reply_text = f"订单已提交！共 {item_count} 个商品"
            if task.openapi_order_id:
                reply_text += f" (单号: {task.openapi_order_id})"
            asyncio.create_task(
                notify_wechat_group(
                    session=task.group_id,
                    content=reply_text,
                    at=[task.user_id] if task.user_id and task.user_id != "unknown" else None,
                )
            )

        except Exception as e:
            logger.exception("Guanmai order creation failed for task %s", task_id)
            task.status = TaskStatus.FAILED
            task.error_message = f"观麦下单失败: {e!s}"

        await self.db.flush()
        await self.db.refresh(task)
        return task
