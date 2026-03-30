from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.deps import require_admin, Principal
from app.models import User, BusinessWorkspace, PlazaTemplate, Session

router = APIRouter(prefix="/dashboard", tags=["admin-dashboard"])


@router.get("/overview")
async def dashboard_overview(principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    org_id = principal.org_id
    total_users = await db.scalar(select(func.count()).where(User.org_id == org_id, User.status == 'active'))
    total_templates = await db.scalar(select(func.count()).where(PlazaTemplate.org_id == org_id, PlazaTemplate.status == 'published'))
    total_workspaces = await db.scalar(select(func.count()).where(BusinessWorkspace.org_id == org_id, BusinessWorkspace.status == 'active'))
    total_sessions = await db.scalar(select(func.count()).select_from(Session).join(BusinessWorkspace, Session.workspace_id == BusinessWorkspace.id).where(BusinessWorkspace.org_id == org_id))
    return {
        "total_users": total_users or 0,
        "total_templates": total_templates or 0,
        "total_workspaces": total_workspaces or 0,
        "total_sessions": total_sessions or 0,
    }
