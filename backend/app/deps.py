from dataclasses import dataclass, asdict
import json
from datetime import datetime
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
    dept_hierarchy: list[str]
    dept_id: str | None = None
    dept_name: str | None = None
    source: str = 'web'


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in _get_db():
        yield session


async def get_redis():
    return await _get_redis()


def get_settings() -> Settings:
    return _settings


AUTH_CACHE_TTL = 300  # 5 minutes


async def invalidate_auth_cache(user_id: int):
    """清除指定用户的鉴权缓存（角色变更/禁用时调用）"""
    redis_client = await _get_redis()
    await redis_client.delete(f"auth:principal:{user_id}")


async def get_current_user(
    authorization: str = Header(None),
    db: AsyncSession = Depends(get_db),
) -> Principal:
    from app.core.security import decode_token
    from app.models import User
    from sqlalchemy import select
    from app.services.hrm_sys_user_service import HrmSysUserService

    if not authorization:
        raise UnauthorizedException("缺少认证令牌")

    if not authorization.startswith("Bearer "):
        raise UnauthorizedException("无效的认证令牌格式")

    token = authorization.replace("Bearer ", "")
    payload = decode_token(token)

    if not payload or payload.get("type") != "access":
        raise UnauthorizedException("无效的访问令牌")

    user_id = payload.get("user_id")

    # 先查 Redis 缓存
    redis_client = await _get_redis()
    cache_key = f"auth:principal:{user_id}"
    cached = await redis_client.get(cache_key)
    if cached:
        return Principal(**json.loads(cached))

    # 缓存未命中：查 DB
    result = await db.execute(select(User).where(User.id == user_id, User.status == 'active'))
    user = result.scalar_one_or_none()
    if not user:
        raise UnauthorizedException("用户不存在或已禁用")

    # 更新最后活跃时间（缓存未命中时写，按 AUTH_CACHE_TTL 节流，约每 5 分钟一次）
    user.last_login_at = datetime.utcnow()
    await db.commit()

    hrm_svc = HrmSysUserService(db)
    hrm = await hrm_svc.get_by_code(user.user_code or "")
    dept_hierarchy = hrm_svc.dept_hierarchy_from_row(hrm)
    if hrm:
        dept_id = (hrm.dept_id or "").strip() or None
        dept_name = (hrm.dept_name or "").strip() or None
    else:
        dept_id, dept_name = None, None

    principal = Principal(
        user_id=user.id,
        org_id=user.org_id,
        role=user.role,
        dept_hierarchy=dept_hierarchy,
        dept_id=dept_id,
        dept_name=dept_name,
        source='web',
    )

    # 写入缓存
    await redis_client.setex(cache_key, AUTH_CACHE_TTL, json.dumps(asdict(principal)))
    return principal


async def require_admin(principal: Principal = Depends(get_current_user)) -> Principal:
    from app.core.exceptions import ForbiddenException
    if principal.role != "admin":
        raise ForbiddenException(message="仅管理员可操作", code=40304)
    return principal
