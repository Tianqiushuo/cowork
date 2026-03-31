from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from app.models import Permission
from app.schemas.review import PermissionGrantRequest, PermissionResponse
from app.core.exceptions import NotFoundException


class PermissionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def grant(self, org_id: int, data: PermissionGrantRequest) -> PermissionResponse:
        perm = Permission(
            org_id=org_id, asset_type=data.asset_type, asset_id=data.asset_id,
            grantee_type=data.grantee_type, grantee_id=data.grantee_id,
            created_at=datetime.utcnow()
        )
        self.db.add(perm)
        await self.db.commit()
        await self.db.refresh(perm)
        return PermissionResponse.model_validate(perm)

    async def revoke(self, perm_id: int):
        result = await self.db.execute(select(Permission).where(Permission.id == perm_id))
        perm = result.scalar_one_or_none()
        if not perm:
            raise NotFoundException("权限记录不存在")
        await self.db.delete(perm)
        await self.db.commit()

    async def query(self, org_id: int, asset_type: str = None, asset_id: int = None) -> list[PermissionResponse]:
        query = select(Permission).where(Permission.org_id == org_id)
        if asset_type:
            query = query.where(Permission.asset_type == asset_type)
        if asset_id:
            query = query.where(Permission.asset_id == asset_id)
        result = await self.db.execute(query)
        return [PermissionResponse.model_validate(p) for p in result.scalars().all()]

    async def check_permission(
        self,
        org_id: int,
        user_id: int,
        dept_hierarchy: list[str],
        asset_type: str,
        asset_id: int,
    ) -> bool:
        result = await self.db.execute(
            select(Permission).where(Permission.org_id == org_id, Permission.asset_type == asset_type, Permission.asset_id == asset_id)
        )
        for perm in result.scalars().all():
            if perm.grantee_type == 'all':
                return True
            if perm.grantee_type == 'user' and perm.grantee_id == str(user_id):
                return True
            if perm.grantee_type == 'department' and perm.grantee_id in dept_hierarchy:
                return True
        return False
