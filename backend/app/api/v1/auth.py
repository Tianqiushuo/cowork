from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, RefreshRequest, UserInfoResponse
from app.services.identity_service import IdentityService
from app.deps import get_current_user, Principal

router = APIRouter(prefix="/auth", tags=["auth"])


# ── 用户登录/注册 ────────────────────────────────

@router.post("/login", response_model=TokenResponse)
async def login(request: LoginRequest, db: AsyncSession = Depends(get_db)):
    """用户登录（仅 user 角色）"""
    service = IdentityService(db)
    return await service.login(request.email, request.password)


@router.post("/register", response_model=TokenResponse)
async def register(request: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """用户注册（始终 user 角色）"""
    service = IdentityService(db)
    return await service.register(request.email, request.password)


# ── 管理员登录/注册 ──────────────────────────────

@router.post("/admin/login", response_model=TokenResponse)
async def admin_login(request: LoginRequest, db: AsyncSession = Depends(get_db)):
    """管理员登录（仅 admin 角色）"""
    service = IdentityService(db)
    return await service.admin_login(request.email, request.password)


@router.post("/admin/register", response_model=TokenResponse)
async def admin_register(request: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """管理员注册（仅当无 admin 用户时可用）"""
    service = IdentityService(db)
    return await service.admin_register(request.email, request.password)


@router.get("/admin/can-register")
async def can_admin_register(db: AsyncSession = Depends(get_db)):
    """查询是否可注册管理员"""
    service = IdentityService(db)
    return {"can_register": await service.can_admin_register()}


# ── 通用 ─────────────────────────────────────────

@router.post("/refresh", response_model=TokenResponse)
async def refresh(request: RefreshRequest, db: AsyncSession = Depends(get_db)):
    service = IdentityService(db)
    return await service.refresh_token(request.refresh_token)


@router.get("/me", response_model=UserInfoResponse)
async def get_me(principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = IdentityService(db)
    return await service.get_user_info(principal.user_id)


@router.post("/logout")
async def logout():
    return {"message": "ok"}
