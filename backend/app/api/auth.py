"""Authentication and registration API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database import get_db
from app.models.merchant import User
from app.schemas.auth import (
    LoginRequest,
    MerchantRegisterRequest,
    TokenResponse,
    UserInfo,
)
from app.services.auth_service import AuthService, create_access_token

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_merchant(
    data: MerchantRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Register a new merchant with an admin account."""
    service = AuthService(db)
    try:
        merchant, user = await service.register_merchant(
            merchant_name=data.merchant_name,
            username=data.username,
            password=data.password,
            display_name=data.display_name,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    token = create_access_token(user.id, merchant.id)
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
async def login(
    data: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Login with username and password, receive JWT token."""
    service = AuthService(db)
    user = await service.authenticate(data.username, data.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )
    token = create_access_token(user.id, user.merchant_id)
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserInfo)
async def get_me(
    current_user: User = Depends(get_current_user),
) -> UserInfo:
    """Get current user info."""
    return UserInfo(
        id=current_user.id,
        merchant_id=current_user.merchant_id,
        merchant_name=current_user.merchant.name,
        username=current_user.username,
        display_name=current_user.display_name,
        role=current_user.role.value,
    )
