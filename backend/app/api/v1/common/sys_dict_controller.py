from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestException
from app.database import get_db
from app.deps import Principal, get_current_user
from app.schemas.sys_dict import SysDictItemResponse
from app.services.sys_dict_service import SysDictService

router = APIRouter(prefix="/sys-dict", tags=["sys-dict"])


@router.get("", response_model=list[SysDictItemResponse])
async def list_sys_dict_by_type_name(
    type_name: str = Query(..., description="字典类型名称"),
    _principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tn = (type_name or "").strip()
    if not tn:
        raise BadRequestException("type_name 不能为空")
    return await SysDictService(db).list_by_type_name(tn)
