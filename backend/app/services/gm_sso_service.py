"""Guanmai ERP SSO validation service.

Handles the authentication flow when users jump from the Guanmai ERP backend
to our AI order management page via a `code` parameter.

Flow:
    1. Decode the base64url `code` to extract {session_id, group_id, cluster_id}
    2. Call GET {gm_account_api_url}/gm_account/info with these as cookies
    3. Parse the returned gUser JSON to get the user's group_id
    4. Look up the corresponding Merchant in our database by gm_group_id
    5. Find or create a User under that Merchant
    6. Return (user, merchant) for JWT issuance
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.merchant import Merchant, User, UserRole
from app.services.auth_service import hash_password

logger = logging.getLogger(__name__)


@dataclass
class GmUserInfo:
    """Parsed user info from Guanmai's /gm_account/info response."""

    user_id: int
    username: str
    name: str
    group_id: int
    station_id: str


def _decode_gm_code(code: str) -> tuple[str, str, str]:
    """Decode the base64url SSO code into (session_id, group_id, cluster_id).

    Raises HTTPException 401 on any parsing failure.
    """
    try:
        padded = code + "=" * (-len(code) % 4)
        decoded = base64.urlsafe_b64decode(padded).decode("utf-8")
        payload = json.loads(decoded)
        cookie_data = payload.get("cookie", {})
        session_id = cookie_data.get("session_id")
        group_id = cookie_data.get("group_id")
        cluster_id = cookie_data.get("cluster_id")

        if not all([session_id, group_id, cluster_id]):
            raise ValueError("Missing required cookie fields")

        return str(session_id), str(group_id), str(cluster_id)
    except Exception as e:
        logger.warning("Failed to decode GM SSO code: %s", e)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="认证码格式错误",
        )


async def _call_gm_account_info(
    session_id: str, group_id: str, cluster_id: str
) -> GmUserInfo:
    """Call Guanmai's /gm_account/info API and return parsed user info.

    Raises HTTPException 401 on any failure.
    """
    gm_url = settings.gm_account_api_url.rstrip("/")

    headers = {
        "x-guanmai-client": "GmStation/1.0.0",
        "accept": "application/json",
    }
    cookies = {
        "sessionid": session_id,
        "group_id": group_id,
        "cluster_id": cluster_id,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{gm_url}/gm_account/info",
                headers=headers,
                cookies=cookies,
            )

        if resp.status_code != 200:
            logger.warning("GM Account API returned status %d", resp.status_code)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="观麦平台认证失败",
            )

        data = resp.json()
        if data.get("code") != 0:
            logger.warning("GM Account API error: %s", data.get("msg"))
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"观麦平台认证失败: {data.get('msg', '未知错误')}",
            )

        guser_str = data.get("data", {}).get("gUser")
        if not guser_str:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="观麦平台返回数据格式错误",
            )

        guser = json.loads(guser_str)
        return GmUserInfo(
            user_id=guser.get("id", 0),
            username=guser.get("username", ""),
            name=guser.get("name", ""),
            group_id=guser.get("group_id", 0),
            station_id=guser.get("station_id", ""),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to call GM Account API: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="观麦平台通信失败",
        )


async def validate_gm_code(code: str, db: AsyncSession) -> tuple[User, Merchant]:
    """Validate a Guanmai SSO code and return the local (User, Merchant).

    Only pre-registered merchants (with matching gm_group_id) are allowed.
    If the merchant exists but no matching User, a new operator-level user
    is auto-created under that merchant.

    Returns:
        (user, merchant) tuple for JWT issuance.

    Raises:
        HTTPException 401 — invalid code or GM auth failure
        HTTPException 403 — merchant not registered in our system
    """
    # 1. Decode the code
    session_id, gm_gid, cluster_id = _decode_gm_code(code)

    # 2. Validate against Guanmai
    gm_user = await _call_gm_account_info(session_id, gm_gid, cluster_id)

    # 3. Look up Merchant by gm_group_id
    gm_group_str = str(gm_user.group_id)
    result = await db.execute(
        select(Merchant).where(
            Merchant.gm_group_id == gm_group_str,
            Merchant.is_active.is_(True),
        )
    )
    merchant = result.scalar_one_or_none()

    if merchant is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"商户 (观麦 group_id={gm_group_str}) 尚未注册，请联系管理员开通",
        )

    # 4. Find or create a local User for this GM username
    gm_username = f"gm_{gm_user.username}" if gm_user.username else f"gm_{gm_user.user_id}"
    user_result = await db.execute(
        select(User).where(
            User.merchant_id == merchant.id,
            User.username == gm_username,
        ).options(selectinload(User.merchant))
    )
    user = user_result.scalar_one_or_none()

    if user is None:
        # Auto-create an operator user for this GM account
        user = User(
            merchant_id=merchant.id,
            username=gm_username,
            password_hash=hash_password(f"gm_sso_{gm_user.user_id}"),  # not for manual login
            display_name=gm_user.name or gm_user.username,
            role=UserRole.OPERATOR,
        )
        db.add(user)
        await db.flush()
        await db.refresh(user, attribute_names=["merchant"])
        logger.info("Auto-created SSO user %s for merchant %s", gm_username, merchant.name)
    elif not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="该用户已被禁用",
        )

    # Ensure merchant relationship is loaded
    if not user.merchant:
        await db.refresh(user, attribute_names=["merchant"])

    return user, merchant
