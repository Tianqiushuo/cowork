from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.services.permission_service import PermissionService
from app.schemas.review import PermissionGrantRequest, PermissionResponse

router = APIRouter(prefix="/permissions", tags=["admin-permissions"])


@router.get("", response_model=list[PermissionResponse])
async def query_permissions(
    asset_type: str | None = Query(None),
    asset_id: int | None = Query(None),
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await PermissionService(db).query(
        principal.org_id, asset_type=asset_type, asset_id=asset_id
    )


@router.post("", response_model=PermissionResponse)
async def grant_permission(
    data: PermissionGrantRequest,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    return await PermissionService(db).grant(principal.org_id, data)


@router.delete("/{perm_id}")
async def revoke_permission(
    perm_id: int,
    principal: Principal = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await PermissionService(db).revoke(perm_id)
    return {"message": "ok"}
