from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import get_current_user, Principal
from app.schemas.mcp import McpResponse, McpCreateRequest
from app.services.mcp_service import McpService

router = APIRouter(prefix="/mcps", tags=["user-mcps"])


@router.get("", response_model=list[McpResponse])
async def list_my_mcps(principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await McpService(db).list_user_mcps(principal.user_id)


@router.post("", response_model=McpResponse)
async def create_mcp(data: McpCreateRequest, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await McpService(db).create_user_mcp(principal.org_id, principal.user_id, data)


@router.put("/{mcp_id}", response_model=McpResponse)
async def update_mcp(mcp_id: int, data: McpCreateRequest, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await McpService(db).update_mcp(mcp_id, data)


@router.delete("/{mcp_id}")
async def delete_mcp(mcp_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await McpService(db).delete_mcp(mcp_id)
    return {"message": "ok"}
