from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sys_user import SysUser

_DEPT_HIERARCHY_FIELDS = (
    "com_id",
    "dept_first_id",
    "dept_second_id",
    "dept_third_id",
    "dept_fourth_id",
    "dept_fifth_id",
    "dept_sixth_id",
)


class HrmSysUserService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def get_by_code(self, code: str) -> SysUser | None:
        c = (code or "").strip()
        if not c:
            return None
        result = await self._db.execute(select(SysUser).where(SysUser.code == c).limit(1))
        return result.scalars().first()

    def dept_hierarchy_from_row(self, hrm: SysUser | None) -> list[str]:
        """按 com_id → 一至六级部门 id 顺序取值，去掉空值。"""
        if not hrm:
            return []
        out: list[str] = []
        for attr in _DEPT_HIERARCHY_FIELDS:
            val = getattr(hrm, attr, None)
            s = str(val).strip() if val is not None else ""
            if s:
                out.append(s)
        return out

    async def get_dept_hierarchy_by_code(self, code: str | None) -> list[str]:
        hrm = await self.get_by_code(code or "")
        return self.dept_hierarchy_from_row(hrm)
