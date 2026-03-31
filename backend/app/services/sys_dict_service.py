"""数据字典（sys_dict）查询封装。"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


_QUERY_BY_TYPE_NAME_SQL = text(
    """
SELECT name, value, remark
FROM sys_dict
WHERE del_flag = 0
  AND status = 1
  AND type_name = :type_name
ORDER BY order_num
"""
)


class SysDictService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def list_by_type_name(self, type_name: str) -> list[dict]:
        tn = (type_name or "").strip()
        if not tn:
            return []
        result = await self._db.execute(_QUERY_BY_TYPE_NAME_SQL, {"type_name": tn})
        return [dict(row) for row in result.mappings().all()]

