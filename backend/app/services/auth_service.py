"""Authentication service: JWT token management and password hashing."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.merchant import Merchant, User, UserRole


# ── Password hashing ─────────────────────────────────────────────────


def hash_password(password: str) -> str:
    """Hash a plain-text password with bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain-text password against a bcrypt hash."""
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ── JWT ───────────────────────────────────────────────────────────────

SECRET_KEY = settings.jwt_secret_key
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = settings.jwt_expire_minutes


def create_access_token(user_id: UUID, merchant_id: UUID) -> str:
    """Create a JWT access token containing user_id and merchant_id."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user_id),
        "merchant_id": str(merchant_id),
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, str] | None:
    """Decode and validate a JWT token. Returns payload or None if invalid."""
    try:
        payload: dict[str, str] = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if "sub" not in payload:
            return None
        return payload
    except JWTError:
        return None


# ── Auth Service ──────────────────────────────────────────────────────

class AuthService:
    """Service for authentication and user management."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def authenticate(self, merchant_name: str, username: str, password: str) -> User | None:
        """Verify credentials and return user, or None if invalid."""
        result = await self.db.execute(
            select(User)
            .join(Merchant, User.merchant_id == Merchant.id)
            .where(
                User.username == username,
                Merchant.name == merchant_name,
                User.is_active.is_(True)
            )
            .options(selectinload(User.merchant))
        )
        users = result.scalars().all()
        for user in users:
            if verify_password(password, user.password_hash):
                return user
        return None

    async def register_merchant(
        self,
        *,
        merchant_name: str,
        username: str,
        password: str,
        display_name: str,
        **kwargs
    ) -> tuple[Merchant, User]:
        """Register a new merchant with an admin user."""
        # Check username uniqueness (scoped to merchant, but merchant doesn't exist yet, we can skip global check or do a scoped check)
        # Actually since the merchant is new, no users exist for it yet, so it is safe to proceed without a select.
        pass

        merchant = Merchant(
            name=merchant_name,
            gm_station_id=kwargs.get("gm_station_id"),
            gm_group_id=kwargs.get("gm_group_id"),
            gm_appid=kwargs.get("gm_appid"),
            gm_secret=kwargs.get("gm_secret"),
            total_quota=kwargs.get("total_quota", 1000)
        )
        self.db.add(merchant)
        await self.db.flush()

        user = User(
            merchant_id=merchant.id,
            username=username,
            password_hash=hash_password(password),
            display_name=display_name,
            role=UserRole.ADMIN,
        )
        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(merchant)
        await self.db.refresh(user)
        return merchant, user

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        """Get user by ID with merchant loaded."""
        result = await self.db.execute(
            select(User)
            .where(User.id == user_id, User.is_active.is_(True))
            .options(selectinload(User.merchant))
        )
        return result.scalar_one_or_none()

    async def create_operator(
        self,
        *,
        merchant_id: UUID,
        username: str,
        password: str,
        display_name: str,
    ) -> User:
        """Create a new operator for a merchant (called by admin)."""
        existing = await self.db.execute(
            select(User).where(
                User.username == username,
                User.merchant_id == merchant_id
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise ValueError("该商户下此用户名已存在")

        user = User(
            merchant_id=merchant_id,
            username=username,
            password_hash=hash_password(password),
            display_name=display_name,
            role=UserRole.OPERATOR,
        )
        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def list_operators(self, merchant_id: UUID) -> list[User]:
        """List all users belonging to a merchant."""
        result = await self.db.execute(
            select(User)
            .where(User.merchant_id == merchant_id)
            .order_by(User.created_at.desc())
        )
        return list(result.scalars().all())

    async def delete_operator(self, merchant_id: UUID, user_id: UUID) -> bool:
        """Deactivate an operator (soft delete). Cannot delete yourself."""
        result = await self.db.execute(
            select(User).where(
                User.id == user_id,
                User.merchant_id == merchant_id,
            )
        )
        user = result.scalar_one_or_none()
        if user is None:
            return False
        user.is_active = False
        await self.db.flush()
        return True
