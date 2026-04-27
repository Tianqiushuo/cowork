"""Internal APIs for WeCom ↔ 数字同事平台用户映射与 IM JWT（wecom_gateway / CoPaw 调用）."""

import logging
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.core.security import create_access_token
from app.database import get_db
from app.models.template import PlazaTemplate
from app.models.user import User
from app.models.workspace import BusinessWorkspace, Session
from app.services.dc_platform_auth_file import (
    remove_dc_platform_authorization_file,
    write_dc_platform_authorization_file,
)
from app.services.plaza_wecom_service import get_template_by_wecom_gateway_agent
from app.services.workspace_service import WorkspaceService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/wecom", tags=["internal-wecom"])

def _user_not_bound_msg(wecom_userid: str) -> str:
    return (
        "因企业微信安全信息管控，首次使用企业微信智能机器人需要进行身份绑定认证，"
        "请前往认证界面完成认证，认证链接："
        f"https://agent-sundray.atrust.sangfor.com?qw_token={wecom_userid}"
    )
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
    session_id: Optional[int] = Field(
        None,
        description="自动创建/获取的 session ID，仅 status=ok 时返回",
    )
    workspace_id: Optional[int] = Field(
        None,
        description="workspace ID，仅 status=ok 时返回",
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


async def _ensure_wecom_session(
    db: AsyncSession,
    workspace: BusinessWorkspace,
    wecom_userid: str,
) -> Session:
    """获取或创建企微 session，利用唯一约束防并发。"""
    copaw_session_id = f"wecom:{wecom_userid}"
    result = await db.execute(
        select(Session).where(
            Session.workspace_id == workspace.id,
            Session.copaw_session_id == copaw_session_id,
            Session.status == "active",
        ),
    )
    session = result.scalar_one_or_none()
    if session:
        session.last_active_at = datetime.utcnow()
        await db.commit()
        return session

    session = Session(
        workspace_id=workspace.id,
        copaw_session_id=copaw_session_id,
        copaw_user_id="default",
        session_source_type="wecom",
        is_channel_fixed=True,
        channel_enabled=True,
        title=f"企微会话",
        status="active",
        created_at=datetime.utcnow(),
        last_active_at=datetime.utcnow(),
    )
    db.add(session)
    try:
        await db.commit()
        await db.refresh(session)
    except Exception:
        await db.rollback()
        # 唯一约束冲突，并发创建，重新查询
        result = await db.execute(
            select(Session).where(
                Session.workspace_id == workspace.id,
                Session.copaw_session_id == copaw_session_id,
                Session.status == "active",
            ),
        )
        session = result.scalar_one_or_none()
        if session:
            session.last_active_at = datetime.utcnow()
            await db.commit()
    return session


async def _resolve_plaza_template(
    db: AsyncSession,
    x_bot_id: Optional[str],
    x_agent_id: Optional[str],
) -> Optional[PlazaTemplate]:
    """通过 bot_id 或 agent_id（兼容旧版）查找广场模板。"""
    bot_id = (x_bot_id or "").strip()
    if bot_id:
        result = await db.execute(
            select(PlazaTemplate).where(
                PlazaTemplate.wecom_bot_id == bot_id,
                PlazaTemplate.status == "published",
            ),
        )
        return result.scalar_one_or_none()

    # 兼容旧版 X-Agent-Id
    agent_id = (x_agent_id or "").strip()
    if agent_id:
        return await get_template_by_wecom_gateway_agent(db, agent_id)

    return None


async def _resolve_personal_workspace(
    db: AsyncSession,
    x_bot_id: Optional[str],
    x_agent_id: Optional[str],
) -> Optional[BusinessWorkspace]:
    """通过 bot_id 或 agent_id（兼容旧版）查找个人模式 workspace。"""
    bot_id = (x_bot_id or "").strip()
    if bot_id:
        result = await db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.wecom_bot_id == bot_id,
                BusinessWorkspace.wecom_enabled == True,
                BusinessWorkspace.status == "active",
            ),
        )
        return result.scalar_one_or_none()

    # 兼容旧版 X-Agent-Id
    return await _workspace_by_agent(db, x_agent_id or "")


@router.post("/im-auth", response_model=WecomImAuthResponse)
async def wecom_im_auth(
    body: WecomUserResolveRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    x_agent_id: Optional[str] = Header(None, alias="X-Agent-Id"),
    x_bot_id: Optional[str] = Header(None, alias="X-Bot-Id"),
    db: AsyncSession = Depends(get_db),
) -> WecomImAuthResponse:
    """企微 userid → user_code；广场网关则懒创建 template_direct 并路由到用户 agent。
    支持新版 X-Bot-Id（wecom_gateway）和旧版 X-Agent-Id（CoPaw）。
    """
    _check_service_secret(x_service_secret)

    uid = (body.wecom_userid or "").strip()
    if not uid:
        return WecomImAuthResponse(
            status="not_found", user_message=_user_not_bound_msg(""),
        )

    # --- 广场模式判断 ---
    plaza_tpl = await _resolve_plaza_template(db, x_bot_id, x_agent_id)
    if plaza_tpl is not None:
        if plaza_tpl.status != "published":
            return WecomImAuthResponse(
                status="template_unavailable",
                user_message=TEMPLATE_UNAVAILABLE_MSG,
            )
        result = await db.execute(select(User).where(User.qw_token == uid))
        users = list(result.scalars().all())
        if len(users) == 0:
            return WecomImAuthResponse(
                status="not_found",
                user_message=_user_not_bound_msg(uid),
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

        user.last_login_at = datetime.utcnow()
        await db.commit()

        router_svc = request.app.state.agent_router
        ws_service = WorkspaceService(db, router_svc)
        try:
            ut = await ws_service.use_template(
                user.id,
                plaza_tpl.org_id,
                plaza_tpl.id,
                background_tasks.add_task,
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

        session = await _ensure_wecom_session(db, ws_row, uid)
        return WecomImAuthResponse(
            status="ok",
            authorization=auth_header,
            target_agent_id=(ut.copaw_agent_id or "").strip() or None,
            session_id=session.id if session else None,
            workspace_id=ws_row.id,
        )

    # --- 个人模式 ---
    workspace = await _resolve_personal_workspace(db, x_bot_id, x_agent_id)
    if not workspace:
        return WecomImAuthResponse(status="workspace_not_found")

    result = await db.execute(select(User).where(User.qw_token == uid))
    users = list(result.scalars().all())
    if len(users) == 0:
        return WecomImAuthResponse(
            status="not_found",
            user_message=_user_not_bound_msg(uid),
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

    session = await _ensure_wecom_session(db, workspace, uid)
    return WecomImAuthResponse(
        status="ok",
        authorization=auth_header,
        session_id=session.id if session else None,
        workspace_id=workspace.id,
    )


@router.post("/clear-im-auth")
async def wecom_clear_im_auth(
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    x_agent_id: Optional[str] = Header(None, alias="X-Agent-Id"),
    x_target_agent_id: Optional[str] = Header(None, alias="X-Target-Agent-Id"),
    x_workspace_id: Optional[int] = Header(None, alias="X-Workspace-Id"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """删除 .dc_platform_authorization。
    新版：X-Workspace-Id 直接定位。
    旧版兼容：X-Agent-Id / X-Target-Agent-Id。
    """
    _check_service_secret(x_service_secret)

    workspace = None
    if x_workspace_id:
        workspace = await db.get(BusinessWorkspace, x_workspace_id)
        if workspace and workspace.status != "active":
            workspace = None
    else:
        target = (x_target_agent_id or "").strip()
        if target:
            workspace = await _workspace_by_copaw_agent_id(db, target)
        else:
            workspace = await _workspace_by_agent(db, x_agent_id or "")

    if not workspace:
        return {"ok": False, "reason": "workspace_not_found"}
    remove_dc_platform_authorization_file(workspace.org_id, workspace.id)
    return {"ok": True}


@router.get("/agents")
async def list_wecom_agents(
    x_service_secret: str = Header(..., alias="X-Service-Secret"),
    db: AsyncSession = Depends(get_db),
) -> list:
    """返回所有启用企微的连接配置，供 wecom_gateway 拉取。"""
    _check_service_secret(x_service_secret)

    from app.services.plaza_wecom_service import decrypt_wecom_secret

    agents: list[dict] = []

    # 广场模板
    tpl_result = await db.execute(
        select(PlazaTemplate).where(
            PlazaTemplate.wecom_bot_id.isnot(None),
            PlazaTemplate.status == "published",
        ),
    )
    for tpl in tpl_result.scalars().all():
        secret = decrypt_wecom_secret(tpl.wecom_secret_encrypted)
        if not secret:
            continue
        agents.append({
            "bot_id": tpl.wecom_bot_id,
            "secret": secret,
            "mode": "plaza",
            "agent_id": tpl.wecom_gateway_copaw_agent_id or "",
            "template_id": tpl.id,
            "filter_tool_messages": bool(getattr(tpl, "wecom_filter_tool_messages", True)),
            "filter_thinking": bool(getattr(tpl, "wecom_filter_thinking", True)),
        })

    # 个人模式 workspace
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.wecom_enabled == True,
            BusinessWorkspace.wecom_bot_id.isnot(None),
            BusinessWorkspace.status == "active",
        ),
    )
    for ws in ws_result.scalars().all():
        secret = decrypt_wecom_secret(ws.wecom_secret_encrypted)
        if not secret:
            continue
        agents.append({
            "bot_id": ws.wecom_bot_id,
            "secret": secret,
            "mode": "personal",
            "agent_id": ws.copaw_agent_id or "",
            "workspace_id": ws.id,
            "filter_tool_messages": bool(ws.wecom_filter_tool_messages),
            "filter_thinking": bool(ws.wecom_filter_thinking),
        })

    return agents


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
        select(func.count()).select_from(User).where(User.qw_token == uid),
    )
    if cnt is None or cnt == 0:
        return WecomUserResolveResponse(status="not_found")
    if cnt > 1:
        return WecomUserResolveResponse(status="ambiguous")
    return WecomUserResolveResponse(status="ok")
