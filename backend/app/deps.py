from dataclasses import dataclass
from typing import AsyncGenerator
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db as _get_db
from app.redis_client import get_redis as _get_redis
from app.config import settings as _settings, Settings
from app.core.exceptions import UnauthorizedException


@dataclass
class Principal:
    user_id: int
    org_id: int
    role: str
    department_ids: list[int]
    source: str = 'web'


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in _get_db():
        yield session


async def get_redis():
    return await _get_redis()


def get_settings() -> Settings:
    return _settings


async def get_current_user(
    authorization: str = Header(None),
    db: AsyncSession = Depends(get_db),
) -> Principal:
    from app.core.security import decode_token
    from app.models import User, UserDepartment
    from sqlalchemy import select

    if not authorization:
        raise UnauthorizedException("缺少认证令牌")

    if not authorization.startswith("Bearer "):
        raise UnauthorizedException("无效的认证令牌格式")

    token = authorization.replace("Bearer ", "")
    payload = decode_token(token)

    if not payload or payload.get("type") != "access":
        raise UnauthorizedException("无效的访问令牌")

    user_id = payload.get("user_id")
    org_id = payload.get("org_id")
    role = payload.get("role")

    # Verify user still active
    result = await db.execute(select(User).where(User.id == user_id, User.status == 'active'))
    user = result.scalar_one_or_none()
    if not user:
        raise UnauthorizedException("用户不存在或已禁用")

    # Get departments
    dept_result = await db.execute(select(UserDepartment.department_id).where(UserDepartment.user_id == user_id))
    department_ids = [row[0] for row in dept_result.all()]

    return Principal(
        user_id=user_id,
        org_id=org_id,
        role=role,
        department_ids=department_ids,
        source='web'
    )


async def require_admin(principal: Principal = Depends(get_current_user)) -> Principal:
    from app.core.exceptions import ForbiddenException
    if principal.role != "admin":
        raise ForbiddenException(message="仅管理员可操作", code=40304)
    return principal
