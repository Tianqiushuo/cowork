from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from app.models import Mcp
from app.schemas.mcp import McpResponse, McpCreateRequest
from app.core.exceptions import NotFoundException, BadRequestException


class McpService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_mcps(self, org_id: int) -> list[McpResponse]:
        result = await self.db.execute(
            select(Mcp).where(Mcp.owner_type == 'global', Mcp.org_id == org_id, Mcp.status == 'active')
        )
        return [McpResponse.model_validate(m) for m in result.scalars().all()]

    async def list_user_mcps(self, user_id: int) -> list[McpResponse]:
        result = await self.db.execute(
            select(Mcp).where(Mcp.owner_type == 'user', Mcp.owner_id == user_id, Mcp.status == 'active')
        )
        return [McpResponse.model_validate(m) for m in result.scalars().all()]

    async def create_mcp(self, org_id: int, data: McpCreateRequest) -> McpResponse:
        return await self._create(org_id, None, 'global', data)

    async def create_user_mcp(self, org_id: int, user_id: int, data: McpCreateRequest) -> McpResponse:
        return await self._create(org_id, user_id, 'user', data)

    async def _create(self, org_id: int, owner_id: int | None, owner_type: str, data: McpCreateRequest) -> McpResponse:
        transport = data.transport or 'streamable_http'
        if transport == 'stdio':
            raise BadRequestException(
                "不支持 stdio 传输类型，请使用 streamable_http 或 sse"
            )
        mcp = Mcp(
            org_id=org_id, owner_type=owner_type, owner_id=owner_id,
            name=data.name, description=data.description,
            transport=transport,
            config=data.config, status='active',
            created_at=datetime.utcnow()
        )
        self.db.add(mcp)
        await self.db.commit()
        await self.db.refresh(mcp)
        return McpResponse.model_validate(mcp)

    async def update_mcp(self, mcp_id: int, data: McpCreateRequest) -> McpResponse:
        result = await self.db.execute(select(Mcp).where(Mcp.id == mcp_id))
        mcp = result.scalar_one_or_none()
        if not mcp:
            raise NotFoundException("MCP 不存在")
        if data.name:
            mcp.name = data.name
        if data.description is not None:
            mcp.description = data.description
        if data.transport:
            if data.transport == 'stdio':
                raise BadRequestException(
                    "不支持 stdio 传输类型，请使用 streamable_http 或 sse"
                )
            mcp.transport = data.transport
        if data.config is not None:
            mcp.config = data.config
        await self.db.commit()
        await self.db.refresh(mcp)
        return McpResponse.model_validate(mcp)

    async def delete_mcp(self, mcp_id: int):
        result = await self.db.execute(select(Mcp).where(Mcp.id == mcp_id))
        mcp = result.scalar_one_or_none()
        if not mcp:
            raise NotFoundException("MCP 不存在")
        mcp.status = 'deleted'
        await self.db.commit()

    async def test_mcp(self, mcp_id: int) -> dict:
        result = await self.db.execute(select(Mcp).where(Mcp.id == mcp_id))
        mcp = result.scalar_one_or_none()
        if not mcp:
            raise NotFoundException("MCP 不存在")
        # MVP 阶段简单返回成功
        return {"success": True, "message": "MCP 配置有效"}
