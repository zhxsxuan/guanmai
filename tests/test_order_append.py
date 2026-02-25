"""Test automatic order appending (Scheme B) via TaskService.confirm_task."""

import asyncio
import os
import sys
import uuid
import datetime
from unittest.mock import AsyncMock, patch

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.database import async_session_factory
from app.models.merchant import Merchant, User, UserRole, GroupBinding
from app.models.order_task import OrderTask, TaskStatus
from app.schemas.task import TaskConfirm, HumanEditResult, HumanEditItem
from app.services.task_service import TaskService


async def setup_test_data() -> tuple[str, str, str, str]:
    """Setup test merchant, binding, and task."""
    async with async_session_factory() as db:
        m_id = uuid.uuid4()
        merchant = Merchant(id=m_id, name="Test Append Merchant", is_active=True)
        db.add(merchant)

        group_id = f"test_group_{m_id.hex[:6]}"
        binding = GroupBinding(
            merchant_id=m_id,
            wx_group_id=group_id,
            wx_group_name="Test Group",
            gm_customer_id="S003386",
        )
        db.add(binding)

        task_id = uuid.uuid4()
        task = OrderTask(
            id=task_id,
            source_event_id=uuid.uuid4(),
            merchant_id=m_id,
            group_id=group_id,
            user_id="test_user",
            message_type="text",
            status=TaskStatus.REVIEWING,
        )
        db.add(task)

        await db.commit()
        return str(m_id), group_id, str(task_id)


from sqlalchemy import delete

async def cleanup_test_data(merchant_id: str):
    async with async_session_factory() as db:
        m_uuid = uuid.UUID(merchant_id)
        await db.execute(delete(OrderTask).where(OrderTask.merchant_id == m_uuid))
        await db.execute(delete(GroupBinding).where(GroupBinding.merchant_id == m_uuid))
        await db.execute(delete(Merchant).where(Merchant.id == m_uuid))
        await db.commit()


async def run_test():
    m_id, group_id, task_id = await setup_test_data()

    try:
        # Mock the GuanmaiClient
        with patch("app.services.guanmai_client.get_guanmai_client") as mock_get_client, \
             patch("app.api.webhook.notify_wechat_group", new_callable=AsyncMock) as mock_notify:

            mock_client = AsyncMock()
            mock_client.is_configured = True
            mock_get_client.return_value = mock_client

            # Scenario 1: No active orders exist -> Should call create_order
            mock_client.list_active_orders.return_value = []
            mock_client.create_order.return_value = {"data": {"id": "PL_NEW_123"}}

            async with async_session_factory() as db:
                service = TaskService(db, uuid.UUID(m_id))
                confirm_data = TaskConfirm(
                    human_result=HumanEditResult(
                        items=[
                            HumanEditItem(sku_id="SKU_1", sku_name="白菜", quantity=50, unit="斤")
                        ]
                    )
                )
                print("\\n--- Scenario 1: First Order of the Day ---")
                task1 = await service.confirm_task(uuid.UUID(task_id), confirm_data)
                
                print(f"Task status: {task1.status}")
                print(f"Recorded Order ID: {task1.openapi_order_id}")
                
                mock_client.list_active_orders.assert_called_once()
                mock_client.create_order.assert_called_once()
                mock_client.update_order_sku.assert_not_called()
                mock_client.add_order_sku.assert_not_called()

            # Scenario 2: Active order exists -> Should append/update
            mock_client.reset_mock()
            mock_client.is_configured = True
            
            # Pretend there is already an order "PL_OLD_456" with SKU_1 (qty 50)
            mock_client.list_active_orders.return_value = [{"id": "PL_OLD_456"}]
            mock_client.get_order_detail.return_value = {
                "details": [
                    {"sku_id": "SKU_1", "quantity": 50}
                ]
            }

            # Now the user wants to add 10 more SKU_1, and 5 of SKU_2
            async with async_session_factory() as db:
                # Create another task
                task2_id = uuid.uuid4()
                task2 = OrderTask(
                    id=task2_id,
                    source_event_id=uuid.uuid4(),
                    merchant_id=uuid.UUID(m_id),
                    group_id=group_id,
                    user_id="test_user",
                    message_type="text",
                    status=TaskStatus.REVIEWING,
                )
                db.add(task2)
                await db.commit()

                service = TaskService(db, uuid.UUID(m_id))
                confirm_data2 = TaskConfirm(
                    human_result=HumanEditResult(
                        items=[
                            HumanEditItem(sku_id="SKU_1", sku_name="白菜", quantity=10, unit="斤"),
                            HumanEditItem(sku_id="SKU_2", sku_name="土豆", quantity=5, unit="斤")
                        ]
                    )
                )

                print("\\n--- Scenario 2: Second Order of the Day (Append) ---")
                task_res2 = await service.confirm_task(task2_id, confirm_data2)
                
                print(f"Task 2 status: {task_res2.status}")
                print(f"Task 2 Order ID: {task_res2.openapi_order_id}")

                mock_client.list_active_orders.assert_called_once()
                mock_client.get_order_detail.assert_called_once_with("PL_OLD_456")
                
                # Should update SKU_1 from 50 -> 60
                mock_client.update_order_sku.assert_called_once_with(
                    "PL_OLD_456", 
                    [{"sku_id": "SKU_1", "count": 60.0}]
                )
                
                # Should add SKU_2 (5)
                mock_client.add_order_sku.assert_called_once_with(
                    "PL_OLD_456", 
                    [{"sku_id": "SKU_2", "count": 5.0}]
                )
                
                # Should NOT create a new order
                mock_client.create_order.assert_not_called()

                print("\\nAll assertions passed! The Smart Append logic works beautifully.")

    finally:
        await cleanup_test_data(m_id)

if __name__ == "__main__":
    asyncio.run(run_test())
