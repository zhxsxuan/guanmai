import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable

import httpx
import websockets

from app.config import settings

logger = logging.getLogger(__name__)

class YoujiyunClient:
    """Client for Youjiyun WeChat Bot API (HTTP + WebSocket)."""

    def __init__(self):
        self._access_key = settings.yjy_access_key
        self._access_secret = settings.yjy_access_secret
        self._robot_key = settings.yjy_robot_key
        self._api_url = settings.yjy_api_url.rstrip("/")
        
        self._access_token: str = ""
        self._token_expires: float = 0.0
        
        self._ws: websockets.WebSocketClientProtocol | None = None
        self._ws_task: asyncio.Task | None = None
        self._heartbeat_task: asyncio.Task | None = None
        
        self._message_handler: Callable[[dict], Awaitable[None]] | None = None
        self._is_running = False

    @property
    def is_configured(self) -> bool:
        return bool(self._access_key and self._access_secret and self._robot_key)

    def set_message_handler(self, handler: Callable[[dict], Awaitable[None]]):
        """Set the async callback for incoming WebSocket messages."""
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
            "accessSecret": self._access_secret
        }
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            
            if str(data.get("code")) != "0":
                raise RuntimeError(f"Youjiyun auth failed: {data.get('msg')}")
                
            self._access_token = data.get("accessToken", "")
            # Token expires in expireMinutes (usually minutes, fallback to 1 hour if missing)
            expire_minutes = int(data.get("expireMinutes", 60))
            # Refresh 5 minutes early
            self._token_expires = time.time() + (expire_minutes * 60) - 300
            
            logger.info("Youjiyun access token refreshed, expires in ~%d minutes", expire_minutes)
            return self._access_token

    async def _ws_heartbeat_loop(self):
        """Send chat.heart every 30 seconds."""
        counter = 1
        while self._is_running:
            try:
                if self._ws and self._ws.open:
                    heartbeat = {
                        "type": "chat.heart",
                        "messageId": f"hb_{int(time.time())}_{counter}",
                        "counter": counter
                    }
                    await self._ws.send(json.dumps(heartbeat))
                    counter += 1
            except Exception as e:
                logger.debug("Youjiyun WS heartbeat failed: %s", e)
            await asyncio.sleep(30)

    async def _ws_connect_and_listen(self):
        """Maintain WebSocket connection and listen for messages."""
        reconnect_delay = 5.0
        
        while self._is_running:
            try:
                token = await self._authenticate()
                # WebSocket URL from docs: wss://www.yjiyun.com/chat?name={accessKey}&token={token}
                ws_url = f"{self._api_url.replace('http', 'ws')}/chat?name={self._access_key}&token={token}"
                
                logger.info("Connecting to Youjiyun WebSocket...")
                async with websockets.connect(ws_url, ping_interval=None) as ws:
                    self._ws = ws
                    logger.info("Youjiyun WebSocket connected.")
                    
                    # Connection established, reset retry delay
                    reconnect_delay = 5.0
                    
                    async for messageText in ws:
                        if not self._is_running:
                            break
                        try:
                            msg = json.loads(messageText)
                            msg_type = msg.get("type")
                            
                            # Ignore heartbeat acks
                            if msg_type == "chat.heart":
                                continue
                                
                            if self._message_handler:
                                asyncio.create_task(self._message_handler(msg))
                        except json.JSONDecodeError:
                            logger.error("Failed to decode Youjiyun WS message: %s", messageText)
                        except Exception as e:
                            logger.error("Error handling Youjiyun message: %s", e)
                            
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._ws = None
                logger.error("Youjiyun WS disconnected: %s. Reconnecting in %.1fs", e, reconnect_delay)
                await asyncio.sleep(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 60.0)

    async def start(self):
        """Start the WebSocket client in the background."""
        if not self.is_configured:
            logger.warning("Youjiyun API not configured, skipping WebSocket starting.")
            return

        self._is_running = True
        
        # Hook up the message handler
        from app.services.yjy_webhook import handle_yjy_message
        self.set_message_handler(handle_yjy_message)
        
        self._ws_task = asyncio.create_task(self._ws_connect_and_listen())
        self._heartbeat_task = asyncio.create_task(self._ws_heartbeat_loop())
        logger.info("Youjiyun WebSocket client started.")

    async def stop(self):
        """Stop the WebSocket client and cleanup."""
        self._is_running = False
        if self._ws_task:
            self._ws_task.cancel()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        if self._ws and self._ws.open:
            await self._ws.close()
        self._ws = None
        logger.info("Youjiyun WebSocket client stopped.")

    async def send_text(self, friends: list[str], content: str, at_user_list: list[str] | None = None) -> bool:
        """Send a text message via WebSocket."""
        if not self._ws or not self._ws.open:
            logger.error("Cannot send text message: Youjiyun WS is not connected.")
            return False

        try:
            token = await self._authenticate()
            msg_id = f"tx_{int(time.time()*1000)}"
            payload = {
                "type": "robot.text.send",
                "robotKey": self._robot_key,
                "token": token,
                "messageId": msg_id,
                "friends": friends,
                "content": content
            }
            if at_user_list:
                payload["atUserList"] = ",".join(at_user_list)
                
            await self._ws.send(json.dumps(payload))
            logger.debug("Sent text message via Youjiyun WS: %s", msg_id)
            return True
        except Exception as e:
            logger.error("Failed to send text message via Youjiyun: %s", e)
            return False

    async def send_image(self, friends: list[str], pic_url: str) -> bool:
        """Send an image message via WebSocket."""
        if not self._ws or not self._ws.open:
            logger.error("Cannot send image message: Youjiyun WS is not connected.")
            return False

        try:
            token = await self._authenticate()
            msg_id = f"img_{int(time.time()*1000)}"
            payload = {
                "type": "robot.image.send",
                "robotKey": self._robot_key,
                "token": token,
                "messageId": msg_id,
                "friends": friends,
                "pic": pic_url
            }
            await self._ws.send(json.dumps(payload))
            logger.debug("Sent image message via Youjiyun WS: %s", msg_id)
            return True
        except Exception as e:
            logger.error("Failed to send image message via Youjiyun: %s", e)
            return False

# Global singleton instance
yjy_client = YoujiyunClient()
