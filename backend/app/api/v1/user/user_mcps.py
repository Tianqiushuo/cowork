from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.mcp import McpResponse, McpCreateRequest
from app.services.mcp_service import McpService
from app.models import Mcp
from app.core.exceptions import ForbiddenException

router = APIRouter(prefix="/mcps", tags=["user-mcps"])


@router.get("", response_model=list[McpResponse])
async def list_my_mcps(principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await McpService(db).list_user_mcps(principal.user_id)


@router.post("", response_model=McpResponse)
async def create_mcp(data: McpCreateRequest, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await McpService(db).create_user_mcp(principal.org_id, principal.user_id, data)


@router.put("/{mcp_id}", response_model=McpResponse)
async def update_mcp(mcp_id: int, data: McpCreateRequest, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mcp_result = await db.execute(select(Mcp).where(Mcp.id == mcp_id))
    mcp = mcp_result.scalar_one_or_none()
    if mcp and mcp.creator_id != principal.user_id and not principal.is_admin:
        raise ForbiddenException("无权更新此 MCP")
    return await McpService(db).update_mcp(mcp_id, data)


@router.delete("/{mcp_id}")
async def delete_mcp(mcp_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mcp_result = await db.execute(select(Mcp).where(Mcp.id == mcp_id))
    mcp = mcp_result.scalar_one_or_none()
    if mcp and mcp.creator_id != principal.user_id and not principal.is_admin:
        raise ForbiddenException("无权删除此 MCP")
    await McpService(db).delete_mcp(mcp_id)
    return {"message": "ok"}
