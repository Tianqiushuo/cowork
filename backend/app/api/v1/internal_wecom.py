"""Internal APIs for WeCom ↔ 数字同事平台用户映射与 IM JWT（CoPaw 调用）."""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import UnauthorizedException
from app.core.security import create_access_token
from app.database import get_db
from app.models.user import User
from app.models.workspace import BusinessWorkspace
from app.services.dc_platform_auth_file import (
    remove_dc_platform_authorization_file,
    write_dc_platform_authorization_file,
)

router = APIRouter(prefix="/internal/wecom", tags=["internal-wecom"])


class WecomUserResolveRequest(BaseModel):
    wecom_userid: str = Field(
        default="",
        description="企微消息 from.userid，对应平台 user.user_code",
    )


class WecomUserResolveResponse(BaseModel):
    status: Literal["ok", "not_found", "ambiguous"]


class WecomImAuthResponse(BaseModel):
    """纯企微 IM：与 Web chat 一致签发 access JWT 并写入工作区 .dc_platform_authorization。"""

    status: Literal[
        "ok",
        "not_found",
        "ambiguous",
        "org_mismatch",
        "workspace_not_found",
        "user_inactive",
    ]
    authorization: Optional[str] = Field(
        None,
        description="完整 Authorization 头，如 Bearer <jwt>，仅 status=ok 时返回",
    )


def _check_service_secret(x_service_secret: str) -> None:
    if (
        not settings.COPAW_SERVICE_SECRET
        or x_service_secret != settings.COPAW_SERVICE_SECRET
    ):
        raise UnauthorizedException("Invalid service secret")


async def _workspace_by_agent(
    db: AsyncSession,
    x_agent_id: str,
) -> Optional[BusinessWorkspace]:
    if not (x_agent_id or "").strip():
        return None
    result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.copaw_agent_id == x_agent_id.strip(),
            BusinessWorkspace.status == "active",
        ),
    )
    return result.scalar_one_or_none()


@router.post("/im-auth", response_model=WecomImAuthResponse)
async def wecom_im_auth(
    body: WecomUserResolveRequest,
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    x_agent_id: str = Header(..., alias="X-Agent-Id"),
    db: AsyncSession = Depends(get_db),
) -> WecomImAuthResponse:
    """企微 userid → user_code，校验通过后签发与 Web 一致的 access token 并写入临时文件。"""
    _check_service_secret(x_service_secret)

    workspace = await _workspace_by_agent(db, x_agent_id)
    if not workspace:
        return WecomImAuthResponse(status="workspace_not_found")

    uid = (body.wecom_userid or "").strip()
    if not uid:
        return WecomImAuthResponse(status="not_found")

    result = await db.execute(select(User).where(User.user_code == uid))
    users = list(result.scalars().all())
    if len(users) == 0:
        return WecomImAuthResponse(status="not_found")
    if len(users) > 1:
        return WecomImAuthResponse(status="ambiguous")

    user = users[0]
    st = getattr(user, "status", None)
    st_val = getattr(st, "value", st)
    if st_val is not None and st_val != "active":
        return WecomImAuthResponse(status="user_inactive")
    if user.org_id != workspace.org_id:
        return WecomImAuthResponse(status="org_mismatch")

    role_val = getattr(user.role, "value", user.role)
    token = create_access_token(
        {
            "user_id": user.id,
            "org_id": user.org_id,
            "role": role_val,
        },
    )
    auth_header = f"Bearer {token}"
    write_dc_platform_authorization_file(
        workspace.org_id,
        workspace.id,
        auth_header,
    )
    return WecomImAuthResponse(status="ok", authorization=auth_header)


@router.post("/clear-im-auth")
async def wecom_clear_im_auth(
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    x_agent_id: str = Header(..., alias="X-Agent-Id"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Agent 回合结束后由 CoPaw 调用，删除 .dc_platform_authorization（与 Web SSE finally 一致）。"""
    _check_service_secret(x_service_secret)
    workspace = await _workspace_by_agent(db, x_agent_id)
    if not workspace:
        return {"ok": False, "reason": "workspace_not_found"}
    remove_dc_platform_authorization_file(workspace.org_id, workspace.id)
    return {"ok": True}


@router.post("/resolve-user", response_model=WecomUserResolveResponse)
async def resolve_wecom_user(
    body: WecomUserResolveRequest,
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    db: AsyncSession = Depends(get_db),
) -> WecomUserResolveResponse:
    _check_service_secret(x_service_secret)

    uid = (body.wecom_userid or "").strip()
    if not uid:
        return WecomUserResolveResponse(status="not_found")

    cnt = await db.scalar(
        select(func.count()).select_from(User).where(User.user_code == uid),
    )
    if cnt is None or cnt == 0:
        return WecomUserResolveResponse(status="not_found")
    if cnt > 1:
        return WecomUserResolveResponse(status="ambiguous")
    return WecomUserResolveResponse(status="ok")
