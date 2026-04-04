from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from app.models import User
from app.schemas.user_mgmt import UserResponse
from app.services.hrm_sys_user_service import HrmSysUserService
from app.schemas.common import PaginatedData
from app.core.exceptions import NotFoundException, BadRequestException


class UserService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_users(
        self,
        org_id: int,
        page: int = 1,
        page_size: int = 20,
        role: str | None = None,
        keyword: str | None = None,
    ) -> PaginatedData:
        query = select(User).where(User.org_id == org_id, User.status != 'disabled')
        if role:
            query = query.where(User.role == role)
        kw = (keyword or "").strip()
        if kw:
            like = f"%{kw}%"
            query = query.where(or_(User.user_code.like(like), User.name.like(like)))
        count_query = select(func.count()).select_from(query.subquery())
        total = await self.db.scalar(count_query)
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        items = []
        hrm_svc = HrmSysUserService(self.db)
        for user in result.scalars().all():
            hrm = await hrm_svc.get_by_code(user.user_code or "")
            resp = UserResponse.model_validate(user)
            resp.dept_hierarchy = hrm_svc.dept_hierarchy_from_row(hrm)
            items.append(resp)
        return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)

    async def update_user_role(self, org_id: int, user_id: int, role: str) -> UserResponse:
        result = await self.db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user or user.org_id != org_id:
            raise NotFoundException("用户不存在")
        if user.status != 'active':
            raise BadRequestException("仅可对启用状态用户修改角色")
        if role == 'user' and user.role == 'admin':
            admin_count = await self.db.scalar(
                select(func.count()).select_from(User).where(
                    User.org_id == org_id,
                    User.role == 'admin',
                    User.status == 'active',
                )
            )
            if (admin_count or 0) <= 1:
                raise BadRequestException("至少需要保留一名管理员")
        user.role = role
        await self.db.commit()
        await self.db.refresh(user)
        from app.deps import invalidate_auth_cache
        await invalidate_auth_cache(user.id)
        hrm_svc = HrmSysUserService(self.db)
        hrm = await hrm_svc.get_by_code(user.user_code or "")
        resp = UserResponse.model_validate(user)
        resp.dept_hierarchy = hrm_svc.dept_hierarchy_from_row(hrm)
        return resp

    async def disable_user(self, user_id: int):
        result = await self.db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")
        user.status = 'disabled'
        await self.db.commit()
        from app.deps import invalidate_auth_cache
        await invalidate_auth_cache(user.id)
