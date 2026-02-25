"""Models package — export all ORM models so Alembic can discover them."""

from app.models.order_task import Base, OrderTask, TaskStatus
from app.models.merchant import GroupBinding, Merchant, User, UserRole
from app.models.sku import SKUCache
from app.models.chat_message import ChatMessage

__all__ = ["Base", "ChatMessage", "GroupBinding", "Merchant", "OrderTask", "SKUCache", "TaskStatus", "User", "UserRole"]
