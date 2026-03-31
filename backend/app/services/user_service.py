from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime
from app.models import User, Department, UserDepartment
from app.schemas.user_mgmt import UserResponse, UserCreateRequest, UserUpdateRequest, DepartmentResponse, DepartmentCreateRequest, DepartmentUpdateRequest
from app.schemas.common import PaginatedData
from app.core.security import hash_password
from app.core.exceptions import NotFoundException, ConflictException


def _normalize_user_code(code: str | None) -> str | None:
    if code is None:
        return None
    c = code.strip()
    return c[:10] if c else None


class UserService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_users(self, org_id: int, page: int = 1, page_size: int = 20, role: str = None) -> PaginatedData:
        query = select(User).where(User.org_id == org_id, User.status != 'disabled')
        if role:
            query = query.where(User.role == role)
        count_query = select(func.count()).select_from(query.subquery())
        total = await self.db.scalar(count_query)
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        items = []
        for user in result.scalars().all():
            dept_result = await self.db.execute(select(UserDepartment.department_id).where(UserDepartment.user_id == user.id))
            dept_ids = [r[0] for r in dept_result.all()]
            resp = UserResponse.model_validate(user)
            resp.department_ids = dept_ids
            items.append(resp)
        return PaginatedData(items=items, total=total or 0, page=page, page_size=page_size)

    async def create_user(self, org_id: int, data: UserCreateRequest) -> UserResponse:
        existing = await self.db.execute(select(User).where(User.org_id == org_id, User.email == data.email))
        if existing.scalar_one_or_none():
            raise ConflictException(message="该邮箱已存在")
        user = User(
            org_id=org_id,
            user_code=_normalize_user_code(data.user_code),
            email=data.email,
            name=data.name,
            role=data.role,
            phone=data.phone,
            password_hash=hash_password(data.password),
            status='active',
            created_at=datetime.utcnow(),
        )
        self.db.add(user)
        await self.db.flush()
        for dept_id in data.department_ids:
            self.db.add(UserDepartment(user_id=user.id, department_id=dept_id))
        await self.db.commit()
        await self.db.refresh(user)
        resp = UserResponse.model_validate(user)
        resp.department_ids = data.department_ids
        return resp

    async def update_user(self, user_id: int, data: UserUpdateRequest) -> UserResponse:
        result = await self.db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")
        if data.name is not None:
            user.name = data.name
        if data.user_code is not None:
            user.user_code = _normalize_user_code(data.user_code)
        if data.phone is not None:
            user.phone = data.phone
        if data.role is not None:
            user.role = data.role
        if data.department_ids is not None:
            await self.db.execute(UserDepartment.__table__.delete().where(UserDepartment.user_id == user_id))
            for dept_id in data.department_ids:
                self.db.add(UserDepartment(user_id=user_id, department_id=dept_id))
        await self.db.commit()
        await self.db.refresh(user)
        dept_result = await self.db.execute(select(UserDepartment.department_id).where(UserDepartment.user_id == user_id))
        resp = UserResponse.model_validate(user)
        resp.department_ids = [r[0] for r in dept_result.all()]
        return resp

    async def disable_user(self, user_id: int):
        result = await self.db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")
        user.status = 'disabled'
        await self.db.commit()


class DepartmentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_tree(self, org_id: int) -> list[DepartmentResponse]:
        result = await self.db.execute(select(Department).where(Department.org_id == org_id).order_by(Department.sort_order))
        all_depts = [DepartmentResponse.model_validate(d) for d in result.scalars().all()]
        dept_map = {d.id: d for d in all_depts}
        roots = []
        for d in all_depts:
            if d.parent_id and d.parent_id in dept_map:
                dept_map[d.parent_id].children.append(d)
            else:
                roots.append(d)
        return roots

    async def create_department(self, org_id: int, data: DepartmentCreateRequest) -> DepartmentResponse:
        dept = Department(org_id=org_id, name=data.name, parent_id=data.parent_id, sort_order=data.sort_order, created_at=datetime.utcnow())
        self.db.add(dept)
        await self.db.commit()
        await self.db.refresh(dept)
        return DepartmentResponse.model_validate(dept)

    async def update_department(self, dept_id: int, data: DepartmentUpdateRequest) -> DepartmentResponse:
        result = await self.db.execute(select(Department).where(Department.id == dept_id))
        dept = result.scalar_one_or_none()
        if not dept:
            raise NotFoundException("部门不存在")
        if data.name is not None:
            dept.name = data.name
        if data.parent_id is not None:
            dept.parent_id = data.parent_id
        if data.sort_order is not None:
            dept.sort_order = data.sort_order
        await self.db.commit()
        await self.db.refresh(dept)
        return DepartmentResponse.model_validate(dept)

    async def delete_department(self, dept_id: int):
        result = await self.db.execute(select(Department).where(Department.id == dept_id))
        dept = result.scalar_one_or_none()
        if not dept:
            raise NotFoundException("部门不存在")
        await self.db.delete(dept)
        await self.db.commit()
