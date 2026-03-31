from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sys_user import SysUser


class HrmSysUserService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def get_by_code(self, code: str) -> SysUser | None:
        c = (code or "").strip()
        if not c:
            return None
        result = await self._db.execute(select(SysUser).where(SysUser.code == c).limit(1))
        return result.scalars().first()
