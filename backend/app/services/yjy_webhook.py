import asyncio
import logging
import base64
import re
import time
import uuid

import httpx
from sqlalchemy import select

from app.database import async_session_factory
from app.models.merchant import GroupBinding
from app.api.webhook import notify_wechat_group

logger = logging.getLogger(__name__)

# ── Image URL extraction ──────────────────────────────────────────────

def _extract_image_url(msg: dict) -> str | None:
    """Extract image URL from YJY message payload.

    YJY sends two events per image:
      1. type="chat.message" msgType=3  → picThumbnail + XML content w/ CDN URLs
      2. type="message.image" msgType=3 → pic (full-image direct URL)

    Priority: pic > picThumbnail > XML cdnmidimgurl > XML cdnthumburl > content starts with http
    """
    # 1. Direct pic URL (from message.image — full resolution)
    url = msg.get("pic")
    if url and isinstance(url, str) and url.startswith("http"):
        return url.strip()

    # 2. Thumbnail URL (from chat.message)
    url = msg.get("picThumbnail")
    if url and isinstance(url, str) and url.startswith("http"):
        return url.strip()

    # 3. Parse XML content for CDN URLs
    content = msg.get("content", "")
    if isinstance(content, str) and "<img" in content:
        for attr in ("cdnmidimgurl", "cdnthumburl"):
            m = re.search(rf'{attr}="([^"]+)"', content)
            if m:
                cdn_url = m.group(1)
                if cdn_url.startswith("http"):
                    return cdn_url.strip()

    # 4. Fallback: content itself is a URL
    if isinstance(content, str) and content.strip().startswith("http"):
        return content.strip()

    return None


# ── Deduplication (chat.message + message.image for same photo) ───────

_recent_image_ids: dict[str, float] = {}  # msgSvrID -> timestamp


def _is_duplicate_image(msg: dict) -> bool:
    """Return True if this msgSvrID was already seen within the last 60 s."""
    msg_svr_id = str(msg.get("msgSvrID", ""))
    if not msg_svr_id:
        return False

    now = time.time()
    # Evict stale entries
    stale = [k for k, v in _recent_image_ids.items() if now - v > 60]
    for k in stale:
        del _recent_image_ids[k]

    if msg_svr_id in _recent_image_ids:
        return True
    _recent_image_ids[msg_svr_id] = now
    return False


async def handle_yjy_message(msg: dict, robot_key: str = "") -> None:
    """Handle incoming message from Youjiyun WebSocket.
    
    Args:
        msg: The raw JSON message dict from WebSocket.
        robot_key: The robot's key (used to identify which merchant this belongs to).
    """
    msg_type = msg.get("type")
    
    # We only care about chat.message or message.image (if they use that)
    if msg_type not in ("chat.message", "message.image"):
        return
        
    
    # Check if it's a group message
    is_room = msg.get("isChatRoomMessage", 0)
    
    # In Youjiyun, senderWxid for groups is the group's wxid.
    # The actual sender's wxid is in chatRoomRealUser.
    # For private messages, senderWxid is the friend's wxid.
    group_id = str(msg.get("senderWxid", "")).strip() if is_room else ""
    user_id = str(msg.get("chatRoomRealUser", "")).strip() if is_room else str(msg.get("senderWxid", "")).strip()
    
    if is_room and not group_id:
        group_id = str(msg.get("chatroom", "")).strip() or str(msg.get("chatUser", "")).strip()
        
    if not is_room:
        group_id = user_id
        
    if not group_id:
        return

    # Skip bot's own messages
    if msg.get("isSendFromSelf", 0) == 1:
        return

    content_type = int(msg.get("msgType", 1))  # 1=text, 3=image
    
    logger.info("YJY WS message received: type=%s, msgType=%s, group='%s', user='%s', content='%s'", msg_type, content_type, group_id, user_id, msg.get("content", ""))
    
    async with async_session_factory() as db:
        # Check if group is bound to a merchant
        binding_result = await db.execute(
            select(GroupBinding).where(GroupBinding.wx_group_id == group_id)
        )
        binding = binding_result.scalars().first()
        
        if not binding:
            logger.info("Unbound YJY group '%s', ignoring message.", group_id)
            return
            
        merchant_id = binding.merchant_id
        logger.info("Found binding for group '%s' -> merchant_id: %s", group_id, merchant_id)

        # Text Message
        if content_type == 1:
            content = str(msg.get("content", "")).strip()
            if not content:
                logger.info("Text message has no content, ignoring")
                return
            
            logger.info("Saving message to context and calling agent...")

            from app.services.context_service import save_message
            await save_message(db, group_id, user_id, "user", content)

            from app.services.agent_service import agent_handle_message
            reply = await agent_handle_message(db, group_id, user_id, content, merchant_id=merchant_id)

            if reply:
                asyncio.create_task(
                    notify_wechat_group(
                        session=group_id,
                        content=reply,
                        at=[user_id] if user_id else None,
                        merchant_id=str(merchant_id),
                    )
                )

        # Image Message (msgType = 3 or type="message.image")
        elif content_type == 3 or msg_type == "message.image":
            img_url = _extract_image_url(msg)

            if not img_url:
                # Don't mark as seen — the companion message.image may carry a valid URL
                logger.info("No image URL in this YJY message (type=%s, msgSvrID=%s), waiting for companion event",
                            msg_type, msg.get("msgSvrID"))
                return

            # Deduplicate AFTER we know we have a usable URL.
            # YJY sends both chat.message and message.image for the same photo;
            # only process whichever arrives first WITH a URL.
            if _is_duplicate_image(msg):
                logger.info("Duplicate image (msgSvrID=%s), skipping", msg.get("msgSvrID"))
                return

            from app.services.context_service import save_message
            await save_message(db, group_id, user_id, "user", "[图片消息]")

            logger.info("Extracted image URL: %s", img_url)

            # Fire off background task to download and parse image
            asyncio.create_task(
                _process_yjy_image_order(group_id, user_id, img_url, str(merchant_id))
            )

        else:
            logger.debug("Unsupported YJY msgType: %s", content_type)


async def _process_yjy_image_order(group_id: str, user_id: str, img_url: str, merchant_id: str = "") -> None:
    """Download the image URL from Youjiyun and run it through the AI pipeline."""
    try:
        # 1. Download image
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(img_url)
            resp.raise_for_status()
            img_bytes = resp.content
            content_type = resp.headers.get("Content-Type", "image/jpeg")

        async with async_session_factory() as db:
            from app.services.ai_service import _classify_image, _call_llm_with_image
            from app.services.context_service import get_recent_chat
            
            chat_history = await get_recent_chat(db, group_id, user_id, limit=5)
            chat_context = None
            if chat_history:
                chat_context = "\n".join(
                    f"{m['role']}: {m['content']}" for m in chat_history[-5:]
                )

            # Classify
            is_order, reason = await _classify_image(img_bytes, content_type, chat_context)
            if not is_order:
                logger.info("YJY image is not an order, ignoring. Reason: %s", reason)
                return

            # Extract order
            from app.services.context_service import get_order_habits, format_order_habits
            habits = await get_order_habits(db, group_id)
            habits_str = format_order_habits(habits)

            llm_result = await _call_llm_with_image(
                img_bytes,
                content_type,
                chat_context=chat_context,
                order_habits=habits_str if habits_str else None,
            )

            if not llm_result:
                logger.info("No result from YJY image LLM.")
                return

            # Flatten date_groups into top-level items if needed
            all_items = list(llm_result.get("items") or [])
            date_groups = llm_result.get("date_groups") or []
            if not all_items and isinstance(date_groups, list):
                for g in date_groups:
                    store = g.get("store_name", "默认") or "默认"
                    for item in (g.get("items") or []):
                        item.setdefault("store_name", store)
                        all_items.append(item)

            if not all_items:
                logger.info("No items extracted from YJY image.")
                return

            logger.info("Extracted %d items from YJY image (date_groups=%d)", len(all_items), len(date_groups))

            # Create Order
            from app.services.agent_service import _handle_create_order
            
            items_for_agent = []
            for item in all_items:
                items_for_agent.append({
                    "raw_name": item.get("raw_name", ""),
                    "quantity": item.get("quantity"),
                    "unit": item.get("unit"),
                    "note": item.get("note"),
                    "store_name": item.get("store_name", "默认") or "默认",
                })

            agent_args = {
                "items": items_for_agent,
                "receive_date": llm_result.get("receive_date"),
                "remark": llm_result.get("remark"),
            }

            reply = await _handle_create_order(
                db, group_id, user_id, agent_args, content="[图片订单]"
            )

            from app.services.context_service import save_message as save_msg
            await save_msg(db, group_id, user_id, "assistant", reply)

            await notify_wechat_group(
                session=group_id,
                content=reply,
                at=[user_id] if user_id else None,
                merchant_id=merchant_id,
            )

    except Exception as e:
        logger.exception("Failed to process YJY image order for %s/%s: %s", group_id, user_id, e)
