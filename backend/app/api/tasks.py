"""Task CRUD API endpoints (protected — requires authentication)."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database import get_db
from app.models.merchant import User, UserRole
from app.models.order_task import TaskStatus
from app.schemas.task import (
    TaskConfirm,
    TaskCreate,
    TaskListResponse,
    TaskResponse,
    TaskStatusEnum,
    TaskUpdate,
)
from app.services.task_service import TaskService

router = APIRouter(prefix="/tasks", tags=["审核任务"])


def _get_service(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TaskService:
    """Create a TaskService scoped to the current merchant."""
    return TaskService(db, current_user.merchant_id)


@router.get("/stats")
async def get_stats(
    service: TaskService = Depends(_get_service),
) -> dict[str, int]:
    """Get task counts by status for the current merchant's dashboard."""
    return await service.get_stats()


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    status: TaskStatusEnum | None = Query(None, description="按状态筛选"),
    created_after: datetime | None = Query(None, description="下单日期起始"),
    created_before: datetime | None = Query(None, description="下单日期结束"),
    receive_date: str | None = Query(None, description="配送日期 (YYYY-MM-DD)"),
    group_id: str | None = Query(None, description="按群组/接单员筛选"),
    assignee_id: UUID | None = Query(None, description="按审核操作员筛选"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    service: TaskService = Depends(_get_service),
    current_user: User = Depends(get_current_user),
) -> TaskListResponse:
    """List tasks for the current merchant with optional filtering and pagination."""
    orm_status = TaskStatus(status.value) if status else None

    # Permission isolation: operators only see their assigned groups
    reviewer_uid = None
    if current_user.role == UserRole.OPERATOR:
        reviewer_uid = current_user.id

    tasks, total = await service.list_tasks(
        status=orm_status,
        created_after=created_after,
        created_before=created_before,
        receive_date=receive_date,
        group_id=group_id,
        assignee_id=assignee_id,
        reviewer_uid=reviewer_uid,
        page=page,
        page_size=page_size,
    )
    return TaskListResponse(
        items=[TaskResponse.model_validate(t) for t in tasks],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: UUID,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """Get a single task by ID (scoped to current merchant)."""
    task = await service.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task(
    data: TaskCreate,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """Create a new order task under the current merchant."""
    task = await service.create_task(data)
    return TaskResponse.model_validate(task)


@router.put("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID,
    data: TaskUpdate,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """Update task fields (human review edits)."""
    task = await service.update_task(task_id, data)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.post("/{task_id}/confirm", response_model=TaskResponse)
async def confirm_task(
    task_id: UUID,
    data: TaskConfirm,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """Confirm and finalize a task — save human result, mark as done."""
    task = await service.confirm_task(task_id, data)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.post("/{task_id}/retry", response_model=TaskResponse)
async def retry_task(
    task_id: UUID,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """Re-trigger AI parsing for a hanging task (e.g. after manual SKU addition)."""
    task = await service.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    
    # Reset status back to pending so frontend updates immediately
    task.status = TaskStatus.PENDING
    task.error_message = None
    await service.db.flush()
    await service.db.refresh(task)

    # Re-run async AI parsing
    import asyncio
    from app.services.ai_service import parse_order_task
    asyncio.create_task(parse_order_task(str(task_id)))

    return TaskResponse.model_validate(task)
