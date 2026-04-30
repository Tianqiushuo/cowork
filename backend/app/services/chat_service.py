from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from datetime import datetime
import uuid
import logging
from app.models import BusinessWorkspace, Session
from app.schemas.chat import SessionResponse, ChatHistoryResponse
from app.services.agent_router import AgentRouter
from app.core.exceptions import NotFoundException, ForbiddenException

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(self, db: AsyncSession, agent_router: AgentRouter):
        self.db = db
        self.router = agent_router

    async def create_session(self, workspace_id: int, user_id: int) -> SessionResponse:
        """创建新会话（先 CoPaw 后平台）"""
        # 1. 查询 workspace 确认归属
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.id == workspace_id,
                BusinessWorkspace.user_id == user_id
            )
        )
        workspace = ws_result.scalar_one_or_none()
        if not workspace:
            raise NotFoundException("工作区不存在")

        # 2. 生成 copaw_session_id
        copaw_session_id = str(uuid.uuid4())
        copaw_user_id = f"platform_user_{user_id}"

        # 3. 先调用 CoPaw 创建 Chat
        worker = await self.router.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
        chat_result = await worker.client.create_chat(
            workspace.copaw_agent_id,
            copaw_session_id,
            copaw_user_id
        )

        # 4. CoPaw 成功后创建平台 Session
        session = Session(
            workspace_id=workspace_id,
            copaw_session_id=copaw_session_id,
            copaw_chat_id=chat_result["id"],
            session_source_type="web",
            copaw_user_id=copaw_user_id,
            is_channel_fixed=False,
            status="active",
            title="New Chat",
            created_at=datetime.utcnow(),
        )
        self.db.add(session)
        await self.db.commit()
        await self.db.refresh(session)

        return SessionResponse.model_validate(session)

    async def list_sessions(self, workspace_id: int, user_id: int) -> list[SessionResponse]:
        """列出 Workspace 下的所有会话（包括 IM 会话）"""
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.id == workspace_id,
                BusinessWorkspace.user_id == user_id
            )
        )
        workspace = ws_result.scalar_one_or_none()
        if not workspace:
            raise NotFoundException("工作区不存在")

        # 企微 enabled 状态从平台 DB 读取
        wecom_enabled = workspace.wecom_enabled

        # 从 CoPaw 拉取所有 chats
        if workspace.copaw_agent_id:
            try:
                worker = await self.router.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
                copaw_chats = await worker.client.list_chats(workspace.copaw_agent_id)
            except Exception:
                copaw_chats = []
        else:
            copaw_chats = []

        # 查询平台已有的 sessions
        result = await self.db.execute(
            select(Session).where(
                Session.workspace_id == workspace_id,
                Session.status == 'active'
            )
        )
        all_sessions = list(result.scalars().all())
        existing_sessions = {s.copaw_chat_id: s for s in all_sessions}
        existing_copaw_sids = {s.copaw_session_id for s in all_sessions if s.copaw_session_id}

        # 同步 CoPaw chats 到平台（仅 console 类型，IM session 由 im-auth 直接创建）
        for chat in copaw_chats:
            channel = chat.get("channel", "console")
            if chat["id"] not in existing_sessions:
                copaw_sid = chat.get("session_id", "")
                if channel not in ("feishu", "wecom", "dingtalk") and copaw_sid not in existing_copaw_sids:
                    session = Session(
                        workspace_id=workspace_id,
                        copaw_session_id=copaw_sid,
                        copaw_chat_id=chat["id"],
                        session_source_type=channel if channel != "console" else "web",
                        copaw_user_id=chat.get("user_id", ""),
                        is_channel_fixed=False,
                        title=chat.get("name") or "New Chat",
                        status="active",
                        created_at=datetime.utcnow(),
                    )
                    self.db.add(session)
                    existing_copaw_sids.add(copaw_sid)
                elif copaw_sid in existing_copaw_sids:
                    # 企微 session 已由 im-auth 创建，补填 copaw_chat_id
                    for s in all_sessions:
                        if s.copaw_session_id == copaw_sid and not s.copaw_chat_id:
                            s.copaw_chat_id = chat["id"]
                            break
            else:
                session = existing_sessions[chat["id"]]
                chat_name = chat.get("name")
                if chat_name and chat_name != "New Chat" and session.title != chat_name:
                    session.title = chat_name

        # 更新企微 session 的 channel_enabled 状态（从平台 DB 读取）
        for s in existing_sessions.values():
            if s.session_source_type == "wecom" and s.is_channel_fixed:
                if s.channel_enabled != wecom_enabled:
                    s.channel_enabled = wecom_enabled

        try:
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()

        result = await self.db.execute(
            select(Session).where(
                Session.workspace_id == workspace_id,
                Session.status == 'active'
            ).order_by(Session.created_at.desc())
        )
        return [SessionResponse.model_validate(s) for s in result.scalars().all()]

    async def get_chat_history(self, session_id: int, user_id: int) -> ChatHistoryResponse:
        """获取对话历史"""
        result = await self.db.execute(select(Session).where(Session.id == session_id))
        session = result.scalar_one_or_none()
        if not session:
            raise NotFoundException("会话不存在")

        # 验证归属
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.id == session.workspace_id,
                BusinessWorkspace.user_id == user_id
            )
        )
        workspace = ws_result.scalar_one_or_none()
        if not workspace:
            raise ForbiddenException(message="无权访问此会话")

        # 透传 CoPaw
        worker = await self.router.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
        history = await worker.client.get_chat_history(workspace.copaw_agent_id, session.copaw_chat_id)
        return ChatHistoryResponse(messages=history.get("messages", []), status=history.get("status", "idle"))

    async def delete_session(self, session_id: int, user_id: int):
        """删除会话（启用的 IM 会话不允许删除）"""
        result = await self.db.execute(select(Session).where(Session.id == session_id))
        session = result.scalar_one_or_none()
        if not session:
            raise NotFoundException("会话不存在")

        # 验证归属
        ws_result = await self.db.execute(
            select(BusinessWorkspace).where(
                BusinessWorkspace.id == session.workspace_id,
                BusinessWorkspace.user_id == user_id
            )
        )
        workspace = ws_result.scalar_one_or_none()
        if not workspace:
            raise ForbiddenException(message="无权访问此会话")

        # 检查是否为启用的 IM 固定会话
        if session.is_channel_fixed and session.channel_enabled:
            raise ForbiddenException(message="启用中的 IM 渠道会话不能删除，请先在配置中禁用该渠道")

        # CoPaw 删除（忽略 404 错误，chat 可能已经不存在）
        try:
            worker = await self.router.route(workspace.copaw_agent_id, workspace.copaw_instance_url)
            await worker.client.delete_chat(workspace.copaw_agent_id, session.copaw_chat_id)
        except Exception as e:
            if "404" in str(e) or "not found" in str(e).lower():
                logger.warning(f"Chat not found in CoPaw, continuing deletion: {e}")
            else:
                raise

        # 删除 session 文件（防止重新启用 IM 后历史记录还在）
        from pathlib import Path
        workspace_dir = Path(f"/data/workspaces/{workspace.org_id}/{workspace.id}")
        # 文件名格式：{user_id}_{session_id_with_--}.json
        # 例如：wecom:43658 -> 43658_wecom--43658.json
        session_id_parts = session.copaw_session_id.split(":")
        if len(session_id_parts) == 2:
            user_id = session_id_parts[1]
            session_filename = f"{user_id}_{session.copaw_session_id.replace(':', '--')}.json"
        else:
            session_filename = f"{session.copaw_session_id.replace(':', '--')}.json"

        session_file = workspace_dir / "sessions" / session_filename
        logger.info(f"Attempting to delete session file: {session_file}, exists: {session_file.exists()}")
        if session_file.exists():
            session_file.unlink()
            logger.info(f"Deleted session file: {session_file}")
        else:
            logger.warning(f"Session file not found: {session_file}")

        # 平台删除
        session.status = "deleted"
        await self.db.commit()
