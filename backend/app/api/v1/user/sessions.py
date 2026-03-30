from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.chat import ChatHistoryResponse
from app.services.chat_service import ChatService

router = APIRouter(tags=["user-sessions"])


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """删除会话"""
    copaw_client = request.app.state.copaw_client
    service = ChatService(db, copaw_client)
    await service.delete_session(session_id, principal.user_id)
    return {"message": "ok"}


@router.get("/sessions/{session_id}/history", response_model=ChatHistoryResponse)
async def get_session_history(
    session_id: int,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """对话历史"""
    copaw_client = request.app.state.copaw_client
    service = ChatService(db, copaw_client)
    return await service.get_chat_history(session_id, principal.user_id)
