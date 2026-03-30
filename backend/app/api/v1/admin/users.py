from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.user_mgmt import UserResponse, UserCreateRequest, UserUpdateRequest
from app.schemas.common import PaginatedData
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["admin-users"])


@router.get("", response_model=PaginatedData[UserResponse])
async def list_users(page: int = 1, page_size: int = 20, role: str = None,
                     principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await UserService(db).list_users(principal.org_id, page, page_size, role)


@router.post("", response_model=UserResponse)
async def create_user(request: UserCreateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await UserService(db).create_user(principal.org_id, request)


@router.put("/{user_id}", response_model=UserResponse)
async def update_user(user_id: int, request: UserUpdateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await UserService(db).update_user(user_id, request)


@router.put("/{user_id}/disable")
async def disable_user(user_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await UserService(db).disable_user(user_id)
    return {"message": "ok"}
