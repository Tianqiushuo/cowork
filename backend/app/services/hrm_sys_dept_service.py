"""HRM 部门组织基础关系查询（sys_dept + 两家公司虚拟根节点）。"""

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession


def _norm_sid(v: object | None) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


def build_hrm_dept_org_tree(flat_rows: list[dict]) -> list[dict]:
    """将 list_org_base_relation 的扁平结果转为森林（按查询行顺序挂接子节点）。"""
    by_id: dict[str, dict] = {}
    for r in flat_rows:
        did = _norm_sid(r.get("dept_id"))
        if not did:
            continue
        by_id[did] = {
            "dept_id": did,
            "name": r.get("name"),
            "parent_id": _norm_sid(r.get("parent_id")),
            "parent_name": r.get("parent_name"),
            "children": [],
        }
    roots: list[dict] = []
    for r in flat_rows:
        did = _norm_sid(r.get("dept_id"))
        if not did or did not in by_id:
            continue
        node = by_id[did]
        pid = _norm_sid(r.get("parent_id"))
        if pid is None or pid == "0":
            roots.append(node)
        elif pid in by_id:
            by_id[pid]["children"].append(node)
        else:
            roots.append(node)
    return roots

# 固定两家公司：51 信锐网科、49 深信服科技（com_id 与 HRM 一致，不再参数化）
# 需 MySQL 8+：NOT EXISTS 内递归沿 parent_id 向上，若任一祖先 status=0 则整支子部门不返回（即使子级 status=1）
_ORG_BASE_RELATION_SQL = """
SELECT d.dept_id, d.name, d.parent_id, d.parent_name FROM (
    SELECT '51' AS dept_id, '信锐网科' AS name, '0' AS parent_id, NULL AS parent_name,
           '51' AS com_id, 0 AS order_num, 0 AS dep_grade
    UNION ALL
    SELECT '49' AS dept_id, '深信服科技' AS name, '0' AS parent_id, NULL AS parent_name,
           '49' AS com_id, 0 AS order_num, 0 AS dep_grade
    UNION ALL
    SELECT d.dept_id, d.name, IFNULL(d.parent_id, d.com_id) AS parent_id,
        IFNULL(d.parent_name, IF(d.com_id = '51', '信锐网科', '深信服科技')) AS parent_name,
        d.com_id, d.order_num, d.dep_grade
    FROM sys_dept d
    WHERE d.status = 1
      AND d.com_id IN ('51', '49')
      AND NOT EXISTS (
        WITH RECURSIVE dept_walk AS (
          SELECT parent_id AS aid FROM sys_dept WHERE dept_id = d.dept_id
          UNION ALL
          SELECT p.parent_id
          FROM sys_dept p
          INNER JOIN dept_walk w ON p.dept_id = w.aid
          WHERE w.aid IS NOT NULL
        )
        SELECT 1
        FROM dept_walk w
        INNER JOIN sys_dept x ON x.dept_id = w.aid AND x.status = 0
        LIMIT 1
      )
) d
ORDER BY d.com_id DESC, d.dep_grade, d.parent_id, d.order_num
"""

_ROOT_COMPANY_BY_IDS_SQL = text(
    """
SELECT d.dept_id, d.name, d.parent_id, d.parent_name,
       d.com_id, d.order_num, d.dep_grade
FROM (
    SELECT '51' AS dept_id, '信锐网科' AS name, '0' AS parent_id, NULL AS parent_name,
           '51' AS com_id, 0 AS order_num, 0 AS dep_grade
    UNION ALL
    SELECT '49' AS dept_id, '深信服科技' AS name, '0' AS parent_id, NULL AS parent_name,
           '49' AS com_id, 0 AS order_num, 0 AS dep_grade
) d
WHERE d.dept_id IN :dept_ids
"""
).bindparams(bindparam("dept_ids", expanding=True))

_SYS_DEPT_BY_IDS_SQL = text(
    """
SELECT d.dept_id, d.name, IFNULL(d.parent_id, d.com_id) AS parent_id,
       IFNULL(d.parent_name, IF(d.com_id = '51', '信锐网科', '深信服科技')) AS parent_name,
       d.com_id, d.order_num, d.dep_grade
FROM sys_dept d
WHERE d.status = 1
  AND d.com_id IN ('51', '49')
  AND d.dept_id IN :dept_ids
"""
).bindparams(bindparam("dept_ids", expanding=True))


class HrmSysDeptService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def list_org_base_relation(self) -> list[dict]:
        """
        返回部门组织基础关系：含两家公司虚拟根 + 有效部门行；
        parent_id / parent_name 已按 HRM 规则补齐（无上级时挂到公司根）。
        若某部门任一上级 status=0，则该部门及其后代均不出现（仅 status=1 且上级链无停用）。
        """
        result = await self._db.execute(text(_ORG_BASE_RELATION_SQL))
        return [dict(row) for row in result.mappings().all()]

    async def get_org_tree(self) -> list[dict]:
        rows = await self.list_org_base_relation()
        return build_hrm_dept_org_tree(rows)

    async def get_dept_infos_by_ids(
        self, dept_ids: list[str | int]
    ) -> list[dict]:
        """
        按部门ID批量查询部门信息（公司根节点 + sys_dept）并合并结果。
        返回字段：dept_id, name, parent_id, parent_name, com_id, order_num, dep_grade
        """
        norm_ids = [
            sid
            for sid in (_norm_sid(x) for x in dept_ids or [])
            if sid is not None
        ]
        if not norm_ids:
            return []

        root_result = await self._db.execute(
            _ROOT_COMPANY_BY_IDS_SQL, {"dept_ids": norm_ids}
        )
        dept_result = await self._db.execute(
            _SYS_DEPT_BY_IDS_SQL, {"dept_ids": norm_ids}
        )

        merged_by_id: dict[str, dict] = {}
        for row in root_result.mappings().all():
            dept_id = _norm_sid(row.get("dept_id"))
            if not dept_id:
                continue
            merged_by_id[dept_id] = dict(row)

        for row in dept_result.mappings().all():
            dept_id = _norm_sid(row.get("dept_id"))
            if not dept_id:
                continue
            merged_by_id[dept_id] = dict(row)

        return [
            merged_by_id[did]
            for did in norm_ids
            if did in merged_by_id
        ]
