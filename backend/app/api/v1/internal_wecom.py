"""Internal APIs for WeCom ↔ 数字同事平台用户映射与 IM JWT（CoPaw 调用）."""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.core.security import create_access_token
from app.database import get_db
from app.models.template import PlazaTemplate
from app.models.user import User
from app.models.workspace import BusinessWorkspace
from app.services.dc_platform_auth_file import (
    remove_dc_platform_authorization_file,
    write_dc_platform_authorization_file,
)
from app.services.plaza_wecom_service import get_template_by_wecom_gateway_agent
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/internal/wecom", tags=["internal-wecom"])

USER_NOT_SYNCED_MSG = "暂无同步该用户信息，请联系管理员"
TEMPLATE_UNAVAILABLE_MSG = "当前广场应用未发布或已下线，暂无法使用企微对话。"
PROVISION_FAILED_MSG = "创建工作区失败，请稍后重试或联系管理员。"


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
        "template_unavailable",
        "provision_failed",
    ]
    authorization: Optional[str] = Field(
        None,
        description="完整 Authorization 头，如 Bearer <jwt>，仅 status=ok 时返回",
    )
    user_message: Optional[str] = Field(
        None,
        description="非 ok 时可直接展示给终端用户的说明",
    )
    target_agent_id: Optional[str] = Field(
        None,
        description="广场企微：对话应路由到的用户 CoPaw agent id（网关模式）",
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


async def _workspace_by_copaw_agent_id(
    db: AsyncSession,
    copaw_agent_id: str,
) -> Optional[BusinessWorkspace]:
    if not (copaw_agent_id or "").strip():
        return None
    result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.copaw_agent_id == copaw_agent_id.strip(),
            BusinessWorkspace.status == "active",
        ),
    )
    return result.scalar_one_or_none()


@router.post("/im-auth", response_model=WecomImAuthResponse)
async def wecom_im_auth(
    body: WecomUserResolveRequest,
    request: Request,
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    x_agent_id: str = Header(..., alias="X-Agent-Id"),
    db: AsyncSession = Depends(get_db),
) -> WecomImAuthResponse:
    """企微 userid → user_code；广场网关则懒创建 template_direct 并路由到用户 agent。"""
    _check_service_secret(x_service_secret)

    uid = (body.wecom_userid or "").strip()
    if not uid:
        return WecomImAuthResponse(status="not_found", user_message=USER_NOT_SYNCED_MSG)

    plaza_tpl = await get_template_by_wecom_gateway_agent(db, x_agent_id)
    if plaza_tpl is not None:
        if plaza_tpl.status != "published":
            return WecomImAuthResponse(
                status="template_unavailable",
                user_message=TEMPLATE_UNAVAILABLE_MSG,
            )
        result = await db.execute(select(User).where(User.user_code == uid))
        users = list(result.scalars().all())
        if len(users) == 0:
            return WecomImAuthResponse(
                status="not_found",
                user_message=USER_NOT_SYNCED_MSG,
            )
        if len(users) > 1:
            return WecomImAuthResponse(status="ambiguous")
        user = users[0]
        st = getattr(user, "status", None)
        st_val = getattr(st, "value", st)
        if st_val is not None and st_val != "active":
            return WecomImAuthResponse(status="user_inactive")
        if user.org_id != plaza_tpl.org_id:
            return WecomImAuthResponse(status="org_mismatch")

        # 更新企微活跃时间
        from datetime import datetime

        user.last_login_at = datetime.utcnow()
        await db.commit()

        router_svc = request.app.state.agent_router
        ws_service = WorkspaceService(db, router_svc)
        try:
            ut = await ws_service.use_template(
                user.id,
                plaza_tpl.org_id,
                plaza_tpl.id,
            )
        except NotFoundException:
            return WecomImAuthResponse(
                status="template_unavailable",
                user_message=TEMPLATE_UNAVAILABLE_MSG,
            )
        except Exception:
            return WecomImAuthResponse(
                status="provision_failed",
                user_message=PROVISION_FAILED_MSG,
            )

        ws_row = await db.get(BusinessWorkspace, ut.workspace_id)
        if not ws_row:
            return WecomImAuthResponse(
                status="provision_failed",
                user_message=PROVISION_FAILED_MSG,
            )

        role_val = getattr(user.role, "value", user.role)
        token = create_access_token(
            {
                "user_id": user.id,
                "org_id": user.org_id,
                "role": role_val,
                "user_code": user.user_code,
            },
        )
        auth_header = f"Bearer {token}"
        write_dc_platform_authorization_file(
            ws_row.org_id,
            ws_row.id,
            auth_header,
        )
        return WecomImAuthResponse(
            status="ok",
            authorization=auth_header,
            target_agent_id=(ut.copaw_agent_id or "").strip() or None,
        )

    # 非广场网关：原逻辑（单工作区绑定该 copaw_agent_id）
    workspace = await _workspace_by_agent(db, x_agent_id)
    if not workspace:
        return WecomImAuthResponse(status="workspace_not_found")

    result = await db.execute(select(User).where(User.user_code == uid))
    users = list(result.scalars().all())
    if len(users) == 0:
        return WecomImAuthResponse(
            status="not_found",
            user_message=USER_NOT_SYNCED_MSG,
        )
    if len(users) > 1:
        return WecomImAuthResponse(status="ambiguous")

    user = users[0]
    st = getattr(user, "status", None)
    st_val = getattr(st, "value", st)
    if st_val is not None and st_val != "active":
        return WecomImAuthResponse(status="user_inactive")
    if user.org_id != workspace.org_id:
        return WecomImAuthResponse(status="org_mismatch")

    # 更新企微活跃时间
    from datetime import datetime

    user.last_login_at = datetime.utcnow()
    await db.commit()

    role_val = getattr(user.role, "value", user.role)
    token = create_access_token(
        {
            "user_id": user.id,
            "org_id": user.org_id,
            "role": role_val,
            "user_code": user.user_code,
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
    x_target_agent_id: Optional[str] = Header(None, alias="X-Target-Agent-Id"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """删除 .dc_platform_authorization。广场模式用 X-Target-Agent-Id 指向用户 workspace agent。"""
    _check_service_secret(x_service_secret)
    target = (x_target_agent_id or "").strip()
    if target:
        workspace = await _workspace_by_copaw_agent_id(db, target)
    else:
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
