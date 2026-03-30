from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.deps import get_current_user, Principal
from app.models import Notification
from app.schemas.review import NotificationResponse
from app.schemas.common import PaginatedData

router = APIRouter(prefix="/notifications", tags=["user-notifications"])


@router.get("", response_model=PaginatedData[NotificationResponse])
async def list_notifications(page: int = 1, page_size: int = 20, is_read: bool = None,
                             principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    query = select(Notification).where(Notification.user_id == principal.user_id).order_by(Notification.created_at.desc())
    if is_read is not None:
        query = query.where(Notification.is_read == is_read)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    items = [NotificationResponse.model_validate(n) for n in result.scalars().all()]
    return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)


@router.put("/{notif_id}/read")
async def mark_read(notif_id: int, principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Notification).where(Notification.id == notif_id, Notification.user_id == principal.user_id))
    notif = result.scalar_one_or_none()
    if notif:
        notif.is_read = True
        await db.commit()
    return {"message": "ok"}


@router.get("/unread-count")
async def unread_count(principal: Principal = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    count = await db.scalar(select(func.count()).where(Notification.user_id == principal.user_id, Notification.is_read == False))
    return {"count": count or 0}
