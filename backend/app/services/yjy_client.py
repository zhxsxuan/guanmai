"""Youjiyun WeChat Bot API Client — single global connection."""

import asyncio
import json
import logging
import time
from typing import Awaitable, Callable

import httpx
import websockets

from app.config import settings

logger = logging.getLogger(__name__)


class YoujiyunGlobalClient:
    """Client for the global Youjiyun account, managing all robots via one WebSocket."""

    def __init__(self, access_key: str, access_secret: str, api_url: str = "https://www.yjiyun.com"):
        self._access_key = access_key
        self._access_secret = access_secret
        self._api_url = api_url.rstrip("/")

        self._access_token: str = ""
        self._token_expires: float = 0.0

        self._ws: websockets.WebSocketClientProtocol | None = None
        self._ws_task: asyncio.Task | None = None
        self._heartbeat_task: asyncio.Task | None = None

        self._message_handler: Callable[[dict, str], Awaitable[None]] | None = None
        self._is_running = False

    @property
    def is_configured(self) -> bool:
        return bool(self._access_key and self._access_secret)

    def set_message_handler(self, handler: Callable[[dict, str], Awaitable[None]]):
        """Set the async callback for incoming WebSocket messages.
        
        Handler signature: async def handler(msg: dict, robot_key: str) -> None
        """
        self._message_handler = handler

    async def _authenticate(self) -> str:
        """Fetch or refresh the access token via HTTP POST."""
        if self._access_token and time.time() < self._token_expires:
            return self._access_token

        if not self.is_configured:
            raise RuntimeError("Global Youjiyun API credentials not configured.")

        url = f"{self._api_url}/robotapi/client/auth"
        payload = {
            "accessKey": self._access_key,
            "accessSecret": self._access_secret,
        }

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()

            if str(data.get("code")) != "0":
                raise RuntimeError(f"Youjiyun auth failed: {data.get('msg')}")

            # API returns token nested: {"code":"0", "data": {"accessToken":"...", "expireMinutes":...}}
            inner = data.get("data") or data
            self._access_token = inner.get("accessToken", "")
            expire_minutes = int(inner.get("expireMinutes", 60))
            self._token_expires = time.time() + (expire_minutes * 60) - 300

            logger.info("Global Youjiyun token refreshed, expires in ~%d min", expire_minutes)
            return self._access_token

    async def _ws_heartbeat_loop(self):
        counter = 1
        while self._is_running:
            try:
                if self._ws:
                    heartbeat = {
                        "type": "chat.heart",
                        "messageId": f"hb_{int(time.time())}_{counter}",
                        "counter": counter,
                    }
                    await self._ws.send(json.dumps(heartbeat))
                    counter += 1
            except Exception as e:
                logger.debug("YJY global heartbeat failed: %s", e)
            await asyncio.sleep(30)

    async def _ws_connect_and_listen(self):
        reconnect_delay = 5.0

        while self._is_running:
            try:
                token = await self._authenticate()
                ws_url = f"{self._api_url.replace('http', 'ws')}/chat?name={self._access_key}&token={token}"

                logger.info("Connecting YJY Global WebSocket ...")
                async with websockets.connect(ws_url, ping_interval=None) as ws:
                    self._ws = ws
                    logger.info("YJY Global WebSocket connected.")
                    reconnect_delay = 5.0

                    async for message_text in ws:
                        if not self._is_running:
                            break
                        try:
                            msg = json.loads(message_text)
                            if msg.get("type") == "chat.heart":
                                continue
                            if self._message_handler:
                                robot_key = str(msg.get("robotKey", ""))
                                asyncio.create_task(self._message_handler(msg, robot_key))
                        except json.JSONDecodeError:
                            logger.error("Bad YJY WS JSON: %s", message_text[:200])
                        except Exception as e:
                            logger.error("Error handling YJY message: %s", e)

            except asyncio.CancelledError:
                break
            except Exception as e:
                self._ws = None
                logger.error("YJY Global WS disconnected: %s. Retry in %.0fs", e, reconnect_delay)
                await asyncio.sleep(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 60.0)

    async def start(self):
        if not self.is_configured:
            logger.info("Global Youjiyun not configured (missing yjy_access_key/secret), skipping start.")
            return
        self._is_running = True
        self._ws_task = asyncio.create_task(self._ws_connect_and_listen())
        self._heartbeat_task = asyncio.create_task(self._ws_heartbeat_loop())
        logger.info("YJY Global client started.")

    async def stop(self):
        self._is_running = False
        if self._ws_task:
            self._ws_task.cancel()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        if self._ws:
            await self._ws.close()
        self._ws = None
        logger.info("YJY Global client stopped.")

    async def send_text(self, robot_key: str, friends: list[str], content: str,
                        at_user_list: list[str] | None = None) -> bool:
        if not self._ws:
            logger.error("Cannot send text: YJY WS not connected (robot=%s)", robot_key[:8])
            return False
        try:
            token = await self._authenticate()
            payload = {
                "type": "robot.text.send",
                "robotKey": robot_key,
                "token": token,
                "messageId": f"tx_{int(time.time()*1000)}",
                "friends": friends,
                "content": content,
            }
            if at_user_list:
                payload["atUserList"] = ",".join(at_user_list)
            await self._ws.send(json.dumps(payload))
            return True
        except Exception as e:
            logger.error("Failed to send text via YJY: %s", e)
            return False

    async def send_image(self, robot_key: str, friends: list[str], pic_url: str) -> bool:
        if not self._ws:
            logger.error("Cannot send image: YJY WS not connected (robot=%s)", robot_key[:8])
            return False
        try:
            token = await self._authenticate()
            payload = {
                "type": "robot.image.send",
                "robotKey": robot_key,
                "token": token,
                "messageId": f"img_{int(time.time()*1000)}",
                "friends": friends,
                "pic": pic_url,
            }
            await self._ws.send(json.dumps(payload))
            return True
        except Exception as e:
            logger.error("Failed to send image via YJY: %s", e)
            return False

    # ── HTTP helpers ──────────────────────────────────────────────────

    async def get_robot_list(self) -> list[dict]:
        token = await self._authenticate()
        url = f"{self._api_url}/robotapi/robot/list"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers={"token": token})
            resp.raise_for_status()
            return resp.json().get("model", [])

    async def get_group_list(self, robot_key: str, n: int = 200, offset: int = 0) -> list[dict]:
        token = await self._authenticate()
        url = f"{self._api_url}/robotapi/group/list"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                data={"r": robot_key, "n": str(n), "offset": str(offset)},
                headers={"token": token},
            )
            resp.raise_for_status()
            return resp.json().get("model", [])


# ═══════════════════════════════════════════════════════════════════════
# Multi-tenant mapping manager
# ═══════════════════════════════════════════════════════════════════════

class YoujiyunClientManager:
    """Manages the global YJY client and merchant routing."""

    def __init__(self):
        self.global_client = YoujiyunGlobalClient(
            access_key=settings.yjy_access_key,
            access_secret=settings.yjy_access_secret,
            api_url=settings.yjy_api_url,
        )
        self._robot_to_merchant: dict[str, str] = {}     # robot_key -> merchant_id (str)

    async def start_all(self):
        """Start the global client and load robot mappings from DB."""
        await self.reload_merchant_mappings()
        
        # Only start the global client once
        if getattr(self, "_started", False):
            return
            
        from app.services.yjy_webhook import handle_yjy_message
        self.global_client.set_message_handler(handle_yjy_message)
        await self.global_client.start()
        self._started = True
        logger.info("YJY Global Client Manager started.")

    async def reload_merchant_mappings(self):
        """Reload the robot_key <-> merchant mapping from the DB."""
        from app.database import async_session_factory
        from sqlalchemy import select
        from app.models.merchant import Merchant

        async with async_session_factory() as db:
            result = await db.execute(
                select(Merchant).where(
                    Merchant.yjy_robot_key.isnot(None),
                    Merchant.yjy_robot_key != "",
                    Merchant.is_active == True,  # noqa: E712
                )
            )
            merchants = result.scalars().all()

        self._robot_to_merchant.clear()
        for m in merchants:
            if m.yjy_robot_key:
                self._robot_to_merchant[m.yjy_robot_key] = str(m.id)

        logger.info("Reloaded YJY mapping: %d robots mapped to merchants.", len(self._robot_to_merchant))

    async def stop_all(self):
        await self.global_client.stop()
        self._robot_to_merchant.clear()
        self._started = False
        logger.info("YJY Global Client Manager stopped.")

    @property
    def is_global_configured(self) -> bool:
        return self.global_client.is_configured

    def get_merchant_id_for_robot(self, robot_key: str) -> str | None:
        """Find which merchant_id corresponds to a given robot_key."""
        return self._robot_to_merchant.get(robot_key)

    def get_robot_key_for_merchant(self, merchant_id: str) -> str | None:
        """Find which robot_key is used by a given merchant."""
        for rk, mid in self._robot_to_merchant.items():
            if mid == merchant_id:
                return rk
        return None

    def get_client(self) -> YoujiyunGlobalClient | None:
        """Return the global client if it is configured."""
        if self.global_client.is_configured:
            return self.global_client
        return None


# Global manager singleton
yjy_manager = YoujiyunClientManager()
