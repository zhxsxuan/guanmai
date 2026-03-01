"""Service for handling auto-confirm timeouts (debounce)."""

import asyncio
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models.order_task import OrderTask, TaskStatus
from app.api.webhook import notify_wechat_group

logger = logging.getLogger(__name__)

# Configurable timeout duration
AUTO_CONFIRM_SECONDS = 40

_active_timers = set()


async def _auto_confirm_countdown(
    task_id: str,
    trigger_updated_at: datetime,
    group_id: str,
    user_id: str,
) -> None:
    """Background task that waits and checks if the order should be auto-confirmed."""
    try:
        # 1. Wait out the debounce period
        logger.info("Auto-confirm timer started for task %s (waits %ds)", task_id, AUTO_CONFIRM_SECONDS)
        await asyncio.sleep(AUTO_CONFIRM_SECONDS)
        
        # 2. Check the task status using a fresh DB session
        async with async_session_factory() as db:
            result = await db.execute(select(OrderTask).where(OrderTask.id == task_id))
            task = result.scalar_one_or_none()
            
            if not task:
                logger.info("Auto-confirm aborted: task %s no longer exists", task_id)
                return
                
            if task.status != TaskStatus.REVIEWING:
                logger.info("Auto-confirm aborted: task %s status is %s (not REVIEWING)", task_id, task.status)
                return
                
            # Check if it was updated during our sleep (debounce logic)
            # SQLAlchemy might return timestamps with slight microsecond differences 
            # or different timezone info. We compare absolute unix timestamps with a 1-second margin.
            trigger_ts = trigger_updated_at.timestamp()
            current_ts = task.updated_at.timestamp()
            print(f"DEBUG DEBOUNCE task={task_id}, trigger_ts={trigger_ts}, current_ts={current_ts}, diff={current_ts - trigger_ts}")
            
            if current_ts - trigger_ts > 1.0:
                logger.info("Auto-confirm aborted: task %s was modified during the 40s wait", task_id)
                print(f"DEBUG DEBOUNCE ABORTED: modified during wait (diff {current_ts - trigger_ts})")
                return
                
            # 3. Passed all checks -> Notify "Submitted to Review Platform"
            logger.info("Auto-confirm executing for task %s after %ds silence (remains REVIEWING)", task_id, AUTO_CONFIRM_SECONDS)
            print("DEBUG DEBOUNCE EXECUTING AUTO-SUBMIT TO PLATFORM")
            
            # 4. Notify WeChat group
            message = "⏳ 超过40秒未收到修改指令，订单已为您生成至人工审核平台！请管理员审核无误后下单。"
            asyncio.create_task(
                notify_wechat_group(
                    session=group_id,
                    content=message,
                    at=[user_id] if user_id and user_id != "unknown" else None,
                )
            )

    except asyncio.CancelledError:
        logger.info("Auto-confirm timer for task %s was cancelled", task_id)
    except Exception as e:
        logger.exception("Error in auto-confirm countdown for task %s", task_id)


def schedule_auto_confirm(
    task_id: str,
    updated_at: datetime,
    group_id: str,
    user_id: str,
) -> None:
    """Schedule the 40s auto-confirm countdown.
    
    This is non-blocking and fires an asyncio Task in the background.
    """
    # Keep a strong reference to avoid garbage collection during sleep
    task = asyncio.create_task(
        _auto_confirm_countdown(str(task_id), updated_at, group_id, user_id)
    )
    _active_timers.add(task)
    task.add_done_callback(_active_timers.discard)
