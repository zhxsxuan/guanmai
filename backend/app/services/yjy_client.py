"""Youjiyun WeChat Bot API Client — per-merchant multi-tenant."""

import asyncio
import json
import logging
import time
from typing import Awaitable, Callable

import httpx
import websockets

from app.config import settings

logger = logging.getLogger(__name__)


class YoujiyunClient:
    """Client for a single Youjiyun account (one merchant's WeChat bot)."""

    def __init__(self, access_key: str, access_secret: str, robot_key: str,
                 api_url: str = "https://www.yjiyun.com"):
        self._access_key = access_key
        self._access_secret = access_secret
        self._robot_key = robot_key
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
        return bool(self._access_key and self._access_secret and self._robot_key)

    @property
    def robot_key(self) -> str:
        return self._robot_key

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
            raise RuntimeError("Youjiyun API credentials not configured.")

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

            logger.info("Youjiyun token refreshed for robot=%s, expires in ~%d min",
                        self._robot_key[:8], expire_minutes)
            return self._access_token

    async def _ws_heartbeat_loop(self):
        counter = 1
        while self._is_running:
            try:
                if self._ws and self._ws.open:
                    heartbeat = {
                        "type": "chat.heart",
                        "messageId": f"hb_{int(time.time())}_{counter}",
                        "counter": counter,
                    }
                    await self._ws.send(json.dumps(heartbeat))
                    counter += 1
            except Exception as e:
                logger.debug("YJY heartbeat failed (robot=%s): %s", self._robot_key[:8], e)
            await asyncio.sleep(30)

    async def _ws_connect_and_listen(self):
        reconnect_delay = 5.0

        while self._is_running:
            try:
                token = await self._authenticate()
                ws_url = f"{self._api_url.replace('http', 'ws')}/chat?name={self._access_key}&token={token}"

                logger.info("Connecting YJY WebSocket for robot=%s ...", self._robot_key[:8])
                async with websockets.connect(ws_url, ping_interval=None) as ws:
                    self._ws = ws
                    logger.info("YJY WebSocket connected (robot=%s).", self._robot_key[:8])
                    reconnect_delay = 5.0

                    async for message_text in ws:
                        if not self._is_running:
                            break
                        try:
                            msg = json.loads(message_text)
                            if msg.get("type") == "chat.heart":
                                continue
                            if self._message_handler:
                                asyncio.create_task(self._message_handler(msg, self._robot_key))
                        except json.JSONDecodeError:
                            logger.error("Bad YJY WS JSON: %s", message_text[:200])
                        except Exception as e:
                            logger.error("Error handling YJY message: %s", e)

            except asyncio.CancelledError:
                break
            except Exception as e:
                self._ws = None
                logger.error("YJY WS disconnected (robot=%s): %s. Retry in %.0fs",
                             self._robot_key[:8], e, reconnect_delay)
                await asyncio.sleep(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 60.0)

    async def start(self):
        if not self.is_configured:
            return
        self._is_running = True
        self._ws_task = asyncio.create_task(self._ws_connect_and_listen())
        self._heartbeat_task = asyncio.create_task(self._ws_heartbeat_loop())
        logger.info("YJY client started for robot=%s", self._robot_key[:8])

    async def stop(self):
        self._is_running = False
        if self._ws_task:
            self._ws_task.cancel()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        if self._ws and self._ws.open:
            await self._ws.close()
        self._ws = None
        logger.info("YJY client stopped for robot=%s", self._robot_key[:8])

    async def send_text(self, friends: list[str], content: str,
                        at_user_list: list[str] | None = None) -> bool:
        if not self._ws or not self._ws.open:
            logger.error("Cannot send text: YJY WS not connected (robot=%s)", self._robot_key[:8])
            return False
        try:
            token = await self._authenticate()
            payload = {
                "type": "robot.text.send",
                "robotKey": self._robot_key,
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

    async def send_image(self, friends: list[str], pic_url: str) -> bool:
        if not self._ws or not self._ws.open:
            logger.error("Cannot send image: YJY WS not connected (robot=%s)", self._robot_key[:8])
            return False
        try:
            token = await self._authenticate()
            payload = {
                "type": "robot.image.send",
                "robotKey": self._robot_key,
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

    async def get_group_list(self, robot_key: str | None = None,
                             n: int = 200, offset: int = 0) -> list[dict]:
        token = await self._authenticate()
        rk = robot_key or self._robot_key
        url = f"{self._api_url}/robotapi/group/list"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                data={"r": rk, "n": str(n), "offset": str(offset)},
                headers={"token": token},
            )
            resp.raise_for_status()
            return resp.json().get("model", [])


# ═══════════════════════════════════════════════════════════════════════
# Multi-tenant client manager
# ═══════════════════════════════════════════════════════════════════════

class YoujiyunClientManager:
    """Manages one YoujiyunClient per merchant. Started/stopped by FastAPI lifecycle."""

    def __init__(self):
        self._clients: dict[str, YoujiyunClient] = {}  # robot_key -> client
        self._robot_to_merchant: dict[str, str] = {}     # robot_key -> merchant_id (str)

    async def start_all(self):
        """Load all merchants with yjy credentials from DB and start their clients."""
        from app.database import async_session_factory
        from sqlalchemy import select
        from app.models.merchant import Merchant

        async with async_session_factory() as db:
            result = await db.execute(
                select(Merchant).where(
                    Merchant.yjy_access_key.isnot(None),
                    Merchant.yjy_access_key != "",
                    Merchant.yjy_robot_key.isnot(None),
                    Merchant.yjy_robot_key != "",
                    Merchant.is_active == True,  # noqa: E712
                )
            )
            merchants = result.scalars().all()

        if not merchants:
            logger.info("No merchants with Youjiyun credentials configured.")
            return

        from app.services.yjy_webhook import handle_yjy_message

        for m in merchants:
            client = YoujiyunClient(
                access_key=m.yjy_access_key,  # type: ignore
                access_secret=m.yjy_access_secret or "",
                robot_key=m.yjy_robot_key,  # type: ignore
                api_url=settings.yjy_api_url,
            )
            client.set_message_handler(handle_yjy_message)
            self._clients[m.yjy_robot_key] = client  # type: ignore
            self._robot_to_merchant[m.yjy_robot_key] = str(m.id)  # type: ignore
            await client.start()

        logger.info("Started %d Youjiyun client(s).", len(self._clients))

    async def stop_all(self):
        for client in self._clients.values():
            await client.stop()
        self._clients.clear()
        self._robot_to_merchant.clear()
        logger.info("All Youjiyun clients stopped.")

    def get_client_by_robot_key(self, robot_key: str) -> YoujiyunClient | None:
        return self._clients.get(robot_key)

    def get_client_for_merchant(self, merchant_id: str) -> YoujiyunClient | None:
        """Find the YJY client for a specific merchant."""
        for rk, mid in self._robot_to_merchant.items():
            if mid == merchant_id:
                return self._clients.get(rk)
        return None

    def get_any_configured_client(self) -> YoujiyunClient | None:
        """Return the first available client (for admin-level operations like listing groups)."""
        for client in self._clients.values():
            if client.is_configured:
                return client
        return None


# Global manager singleton
yjy_manager = YoujiyunClientManager()
