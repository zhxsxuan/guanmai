"""Dify conversation history client.

Fetches a user's recent chat history from the Dify WeChat chatbot
so that our order-parsing LLM can reference prior context.

Architecture:
    Dify (WeChat chatbot)  ──GET /v1/conversations──►  This client
                           ──GET /v1/messages──────►  returns recent messages
                                                       ↓
                                              ai_service._call_llm()
                                              uses history as context
"""

import logging
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class DifyHistoryClient:
    """Fetches per-user chat history from a Dify Chatflow app."""

    def __init__(self, api_base: str, api_key: str):
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key

    @property
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"}

    # ── Public API ───────────────────────────────────────────────────

    async def get_user_context(
        self, user_id: str, max_messages: int = 20,
        group_id: str = "",
    ) -> list[dict]:
        """Fetch recent chat history for a user from Dify.

        Returns a list of messages in chronological order::

            [
                {"role": "user",      "content": "有没有有机白菜？"},
                {"role": "assistant", "content": "有的，我们有机白菜..."},
                {"role": "user",      "content": "白菜5斤 萝卜3斤"},
                ...
            ]

        Each user's conversations are isolated by the ``user`` parameter
        in the Dify API — different user IDs never see each other's data.
        """
        # Build the same user format as operator:
        #   "wxbot:{session}::{sender}"
        if group_id:
            dify_user = f"wxbot:{group_id}::{user_id}"
        else:
            dify_user = f"wxbot::{user_id}"

        # 1. Find the user's most recent conversation
        conv_id = await self._get_latest_conversation_id(dify_user)
        if not conv_id:
            logger.info("No Dify conversation found for user %s", dify_user)
            return []

        # 2. Fetch messages from that conversation
        messages = await self._get_messages(conv_id, dify_user, max_messages)
        logger.info(
            "Fetched %d Dify messages for user %s (conv=%s)",
            len(messages),
            dify_user,
            conv_id[:8],
        )
        return messages

    # ── Internal helpers ─────────────────────────────────────────────

    async def _get_latest_conversation_id(
        self, dify_user: str
    ) -> Optional[str]:
        """GET /v1/conversations — find the user's latest conversation."""
        try:
            async with httpx.AsyncClient(
                timeout=10.0, trust_env=False
            ) as client:
                resp = await client.get(
                    f"{self.api_base}/conversations",
                    headers=self._headers,
                    params={
                        "user": dify_user,
                        "limit": 1,
                        "sort_by": "-updated_at",
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            conversations = data.get("data", [])
            if not conversations:
                return None
            return conversations[0].get("id")

        except Exception:
            logger.exception("Failed to fetch Dify conversations for %s", dify_user)
            return None

    async def _get_messages(
        self, conversation_id: str, dify_user: str, limit: int = 20
    ) -> list[dict]:
        """GET /v1/messages — fetch messages from a conversation.

        Dify returns messages in reverse chronological order (newest first),
        so we reverse to get chronological order.
        """
        try:
            async with httpx.AsyncClient(
                timeout=10.0, trust_env=False
            ) as client:
                resp = await client.get(
                    f"{self.api_base}/messages",
                    headers=self._headers,
                    params={
                        "conversation_id": conversation_id,
                        "user": dify_user,
                        "limit": limit,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            raw_messages = data.get("data", [])

            # Convert to simple role/content format, chronological order
            result = []
            for msg in reversed(raw_messages):
                query = (msg.get("query") or "").strip()
                answer = (msg.get("answer") or "").strip()
                if query:
                    result.append({"role": "user", "content": query})
                if answer:
                    result.append({"role": "assistant", "content": answer})

            return result

        except Exception:
            logger.exception(
                "Failed to fetch Dify messages for conv %s", conversation_id
            )
            return []


# ── Singleton ────────────────────────────────────────────────────────

_client: Optional[DifyHistoryClient] = None


def get_dify_client() -> DifyHistoryClient:
    """Get or create the singleton DifyHistoryClient."""
    global _client
    if _client is None:
        _client = DifyHistoryClient(
            api_base=settings.dify_api_base_url,
            api_key=settings.dify_api_key,
        )
    return _client
