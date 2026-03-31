from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.common import PaginatedData
from app.schemas.user_mgmt import UserResponse, UserRoleUpdateRequest
from app.services.user_service import UserService

router = APIRouter(prefix="/hrm-sys-user", tags=["admin-hrm-sys-user"])


@router.get("", response_model=PaginatedData[UserResponse])
async def list_users(
    page: int = 1,
    page_size: int = 20,
    role: str = None,
    keyword: str | None = None,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """用户由 IDTrust 登录自动落库；keyword 对工号 user_code、姓名 name 模糊匹配。"""
    return await UserService(db).list_users(principal.org_id, page, page_size, role, keyword)


@router.put("/{user_id}/role", response_model=UserResponse)
async def update_user_role(
    user_id: int,
    request: UserRoleUpdateRequest,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await UserService(db).update_user_role(principal.org_id, user_id, request.role)


@router.put("/{user_id}/disable")
async def disable_user(
    user_id: int,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await UserService(db).disable_user(user_id)
    return {"message": "ok"}

