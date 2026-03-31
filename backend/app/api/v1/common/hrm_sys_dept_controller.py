from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.hrm_dept import HrmDeptOrgNodeResponse
from app.services.hrm_sys_dept_service import HrmSysDeptService

router = APIRouter(prefix="/hrm-sys-dept", tags=["user-hrm-sys-dept"])


@router.get("/org-tree", response_model=list[HrmDeptOrgNodeResponse])
async def get_hrm_org_tree_for_user(
    _principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """HRM 部门组织树（只读），供分享工作区等场景选择部门。"""
    tree = await HrmSysDeptService(db).get_org_tree()
    return [HrmDeptOrgNodeResponse.model_validate(n) for n in tree]

