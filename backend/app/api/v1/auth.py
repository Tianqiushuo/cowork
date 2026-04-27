import logging
import urllib.parse

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.deps import Principal, get_current_user
from app.schemas.auth import (
    BindQwTokenRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserInfoResponse,
)
from app.services.identity_service import IdentityService

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)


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


# ── IDTrust：授权码模式，浏览器两次请求同一 GET（无 code → 去 IdP；有 code → 换票并落库）──


@router.get("/login_idt")
async def login_idt(
    code: str | None = None,
    state: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """
    IDTrust OAuth2 单点登录。

    流程简述：
    1. 首次访问无 code：302 到 IDTrust 授权页，并带上 redirect_uri（本接口完整 URL，须与控制台一致）。
    2. 用户授权后 IdP 302 回本接口并携带 code（及回显 state）；用 code 换 access_token，再请求用户信息。
    3. `IdentityService.complete_idt_login`：按 `sub_account` 对应 **`user.user_code`** 查找，无则插入 user（并写 `user_code=sub_account`）。
    4. 成功后 302 到相对路径 `/?`+token（与本次回调同 origin，要求 IdP 的 redirect_uri 与前端同站）。前端 AuthGuard 写本地并拉 `/auth/me`。
    """
    if not settings.IDT_CLIENT_ID or not settings.IDT_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="IDTrust SSO 未配置（IDT_CLIENT_ID / IDT_CLIENT_SECRET）")

    # OAuth 要求：authorize 与 token 两步使用的 redirect_uri 必须逐字符相同
    state_str = (state or "").strip()
    if state_str:
        # 与 monkeyking 一致：state 传「本 API 站点根」，用于多环境拼出正确的 callback
        redirect_uri = f"{state_str.rstrip('/')}/api/v1/auth/login_idt"
    else:
        redirect_uri = f"{settings.IDT_PUBLIC_API_BASE.rstrip('/')}/api/v1/auth/login_idt"

    logger.info("IDTrust SSO: redirect_uri=%s, code=%s", redirect_uri, code)

    if not code:
        # 第一步：引导用户去 IdP 登录/授权
        params = {
            "response_type": "code",
            "client_id": settings.IDT_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "state": state_str,
        }
        query_string = urllib.parse.urlencode(params)
        auth_url = f"{settings.IDT_AUTH_URL}?{query_string}"
        logger.info("Redirecting to IDTrust: %s", auth_url)
        return RedirectResponse(url=auth_url)

    try:
        async with httpx.AsyncClient() as client:
            # 第二步：authorization_code → IdP access_token（与参考实现对齐，使用 GET + query）
            token_params = {
                "grant_type": "authorization_code",
                "client_id": settings.IDT_CLIENT_ID,
                "client_secret": settings.IDT_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "code": code,
            }
            logger.info("Exchanging code for token: %s", settings.IDT_TOKEN_URL)
            token_response = await client.get(settings.IDT_TOKEN_URL, params=token_params)
            token_response.raise_for_status()
            token_data = token_response.json()

            access_token = token_data.get("access_token")
            if not access_token:
                return JSONResponse(
                    status_code=400,
                    content={"error": "无法获取 access_token", "details": token_data},
                )

            user_info_response = await client.get(
                settings.IDT_USER_INFO_URL,
                params={"access_token": access_token},
            )
            user_info_response.raise_for_status()
            user_info = user_info_response.json()
            logger.info("IDTrust user info: %s", user_info)

            # 若为新用户则写库；始终返回本平台 JWT（与邮箱密码登录一致的 subject 结构）
            service = IdentityService(db)
            tokens = await service.complete_idt_login(user_info)

            expires_in = settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60
            q = urllib.parse.urlencode(
                {
                    "accessToken": tokens.access_token,
                    "refreshToken": tokens.refresh_token,
                    "expiresIn": str(expires_in),
                    "idtAccessToken": access_token,
                }
            )
            redirect_to = f"/?{q}"
            logger.info("IDTrust login success, redirect to: %s", redirect_to)
            return RedirectResponse(url=redirect_to)

    except httpx.HTTPStatusError as e:
        logger.error("IDTrust HTTP error: %s", e.response.text)
        return JSONResponse(
            status_code=502,
            content={"error": "IDTrust 请求失败", "details": e.response.text},
        )


@router.post("/bind_qw_token")
async def bind_qw_token(
    request: BindQwTokenRequest,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.user import User
    from sqlalchemy import update

    await db.execute(
        update(User)
        .where(User.id == principal.user_id)
        .values(qw_token=request.qw_token)
    )
    await db.commit()
    return {"message": "ok"}


@router.get("/me", response_model=UserInfoResponse)
async def get_me(principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = IdentityService(db)
    return await service.get_user_info(principal.user_id)


@router.post("/logout")
async def logout():
    return {"message": "ok"}
