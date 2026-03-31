from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.hrm_dept import HrmDeptOrgNodeResponse
from app.services.hrm_sys_dept_service import HrmSysDeptService

router = APIRouter(prefix="/hrm-sys-dept", tags=["admin-hrm-sys-dept"])


@router.get("/org-tree", response_model=list[HrmDeptOrgNodeResponse])
async def get_hrm_org_tree(
    _principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """HRM 部门组织基础关系（树形），数据只读，来源 sys_dept。"""
    tree = await HrmSysDeptService(db).get_org_tree()
    return [HrmDeptOrgNodeResponse.model_validate(n) for n in tree]
