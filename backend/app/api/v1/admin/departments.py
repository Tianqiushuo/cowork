from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.user_mgmt import DepartmentResponse, DepartmentCreateRequest, DepartmentUpdateRequest
from app.services.user_service import DepartmentService

router = APIRouter(prefix="/departments", tags=["admin-departments"])


@router.get("", response_model=list[DepartmentResponse])
async def get_department_tree(principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await DepartmentService(db).get_tree(principal.org_id)


@router.post("", response_model=DepartmentResponse)
async def create_department(request: DepartmentCreateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await DepartmentService(db).create_department(principal.org_id, request)


@router.put("/{dept_id}", response_model=DepartmentResponse)
async def update_department(dept_id: int, request: DepartmentUpdateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await DepartmentService(db).update_department(dept_id, request)


@router.delete("/{dept_id}")
async def delete_department(dept_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await DepartmentService(db).delete_department(dept_id)
    return {"message": "ok"}
