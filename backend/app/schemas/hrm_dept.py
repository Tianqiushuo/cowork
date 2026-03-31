from __future__ import annotations

from pydantic import BaseModel, Field


class HrmDeptOrgNodeResponse(BaseModel):
    """HRM 部门组织树节点（与 sys_dept 主键一致，字符串 ID）。"""

    dept_id: str
    name: str | None = None
    parent_id: str | None = None
    parent_name: str | None = None
    children: list[HrmDeptOrgNodeResponse] = Field(default_factory=list)
