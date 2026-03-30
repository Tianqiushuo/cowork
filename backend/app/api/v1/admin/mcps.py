from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.mcp import McpResponse, McpCreateRequest
from app.services.mcp_service import McpService

router = APIRouter(prefix="/mcps", tags=["admin-mcps"])


@router.get("", response_model=list[McpResponse])
async def list_mcps(principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await McpService(db).list_mcps(principal.org_id)


@router.post("", response_model=McpResponse)
async def create_mcp(data: McpCreateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await McpService(db).create_mcp(principal.org_id, data)


@router.put("/{mcp_id}", response_model=McpResponse)
async def update_mcp(mcp_id: int, data: McpCreateRequest, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await McpService(db).update_mcp(mcp_id, data)


@router.delete("/{mcp_id}")
async def delete_mcp(mcp_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await McpService(db).delete_mcp(mcp_id)
    return {"message": "ok"}


@router.post("/{mcp_id}/test")
async def test_mcp(mcp_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await McpService(db).test_mcp(mcp_id)
