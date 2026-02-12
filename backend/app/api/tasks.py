"""Task CRUD API endpoints for the human review platform."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.order_task import TaskStatus
from app.schemas.common import MessageResponse
from app.schemas.task import (
    TaskConfirm,
    TaskCreate,
    TaskListResponse,
    TaskResponse,
    TaskStatusEnum,
    TaskUpdate,
)
from app.services.task_service import TaskService

router = APIRouter()


def _get_service(db: AsyncSession = Depends(get_db)) -> TaskService:
    return TaskService(db)


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    status: TaskStatusEnum | None = Query(None, description="按状态筛选"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    service: TaskService = Depends(_get_service),
) -> TaskListResponse:
    """获取任务列表 (分页 + 状态筛选)."""
    orm_status = TaskStatus(status.value) if status else None
    tasks, total = await service.list_tasks(
        status=orm_status, page=page, page_size=page_size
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
    """获取单个任务详情."""
    task = await service.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.post("", response_model=TaskResponse, status_code=201)
async def create_task(
    data: TaskCreate,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """创建新任务 (模拟/测试用)."""
    task = await service.create_task(data)
    return TaskResponse.model_validate(task)


@router.put("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID,
    data: TaskUpdate,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """更新任务 (人工审核编辑)."""
    task = await service.update_task(task_id, data)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.post("/{task_id}/confirm", response_model=TaskResponse)
async def confirm_task(
    task_id: UUID,
    data: TaskConfirm,
    service: TaskService = Depends(_get_service),
) -> TaskResponse:
    """确认下单 — 保存人工修正结果并创建订单."""
    task = await service.confirm_task(task_id, data)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskResponse.model_validate(task)
