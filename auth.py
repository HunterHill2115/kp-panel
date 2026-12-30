from datetime import datetime, timezone
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models import PanelUser

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


async def get_user_by_username(db: AsyncSession, username: str) -> PanelUser | None:
    result = await db.execute(select(PanelUser).where(PanelUser.username == username))
    return result.scalar_one_or_none()


async def authenticate_user(db: AsyncSession, username: str, password: str) -> PanelUser | None:
    user = await get_user_by_username(db, username)
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    user.last_login = datetime.now(timezone.utc)
    await db.commit()
    return user


async def seed_default_users(db: AsyncSession) -> None:
    """Tworzy konta komendant + podkomendant jeśli nie istnieją."""
    defaults = [
        {
            "username": "komendant",
            "password": "Willerscheid1!",
            "display_name": "Komendant",
            "discord_id": 1274748012396281887,
            "is_admin": True,
        },
        {
            "username": "podkomendant",
            "password": "AdministracyjnyPanel04",
            "display_name": "Podkomendant",
            "discord_id": 1563648831076438156,
            "is_admin": True,
        },
    ]
    for data in defaults:
        existing = await get_user_by_username(db, data["username"])
        if existing:
            continue
        user = PanelUser(
            username=data["username"],
            password_hash=hash_password(data["password"]),
            display_name=data["display_name"],
            discord_id=data["discord_id"],
            is_admin=data["is_admin"],
            is_active=True,
        )
        db.add(user)
    await db.commit()
