"""Task service: business logic for order task CRUD and confirmation."""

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
        """Confirm and finalize task — save human result, mark as done.

        In the future, this will also call the Guanmai OpenAPI to create the order.
        """
        task = await self.get_task(task_id)
        if task is None:
            return None

        # Save human-edited result
        task.human_result_json = data.human_result.model_dump()  # type: ignore[assignment]

        # TODO: Call Guanmai OpenAPI to create order here
        # For now, just mark as done
        task.status = TaskStatus.DONE

        await self.db.flush()
        await self.db.refresh(task)
        return task
