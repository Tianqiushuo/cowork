from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.models import User, UserDepartment, Organization
from app.schemas.auth import TokenResponse, UserInfoResponse
from app.core.security import verify_password, hash_password, create_access_token, create_refresh_token, decode_token
from app.core.exceptions import UnauthorizedException, NotFoundException, ConflictException, ForbiddenException
from app.config import settings
from datetime import datetime


class IdentityService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _ensure_default_org(self):
        """确保默认组织存在"""
        result = await self.db.execute(
            select(Organization).where(Organization.id == settings.DEFAULT_ORG_ID)
        )
        if not result.scalar_one_or_none():
            self.db.add(Organization(
                id=settings.DEFAULT_ORG_ID,
                name="默认组织",
                status="active",
                created_at=datetime.utcnow(),
            ))
            await self.db.flush()

    async def _create_user(self, email: str, password: str, role: str) -> User:
        """创建用户并返回"""
        await self._ensure_default_org()
        user = User(
            org_id=settings.DEFAULT_ORG_ID,
            email=email,
            name=email.split('@')[0],
            role=role,
            status='active',
            password_hash=hash_password(password),
            created_at=datetime.utcnow(),
        )
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)
        return user

    def _issue_tokens(self, user: User) -> TokenResponse:
        """签发 JWT tokens"""
        subject = {"user_id": user.id, "org_id": user.org_id, "role": user.role}
        return TokenResponse(
            access_token=create_access_token(subject),
            refresh_token=create_refresh_token(subject),
        )

    async def _check_duplicate_email(self, email: str):
        result = await self.db.execute(select(User).where(User.email == email))
        if result.scalar_one_or_none():
            raise ConflictException(message="该邮箱已被注册")

    # ── 用户登录（仅 user 角色）──────────────────────────

    async def login(self, email: str, password: str) -> TokenResponse:
        result = await self.db.execute(
            select(User).where(User.email == email, User.status == 'active')
        )
        user = result.scalar_one_or_none()
        if not user or not user.password_hash:
            raise UnauthorizedException("邮箱或密码错误")
        if user.role != 'user':
            raise UnauthorizedException("请使用管理员登录入口")
        if not verify_password(password, user.password_hash):
            raise UnauthorizedException("邮箱或密码错误")

        user.last_login_at = datetime.utcnow()
        await self.db.commit()
        return self._issue_tokens(user)

    # ── 用户注册（始终 user 角色）─────────────────────────

    async def register(self, email: str, password: str) -> TokenResponse:
        await self._check_duplicate_email(email)
        user = await self._create_user(email, password, 'user')
        return self._issue_tokens(user)

    # ── 管理员登录（仅 admin 角色）────────────────────────

    async def admin_login(self, email: str, password: str) -> TokenResponse:
        result = await self.db.execute(
            select(User).where(User.email == email, User.status == 'active')
        )
        user = result.scalar_one_or_none()
        if not user or not user.password_hash:
            raise UnauthorizedException("邮箱或密码错误")
        if user.role != 'admin':
            raise UnauthorizedException("该账号不是管理员")
        if not verify_password(password, user.password_hash):
            raise UnauthorizedException("邮箱或密码错误")

        user.last_login_at = datetime.utcnow()
        await self.db.commit()
        return self._issue_tokens(user)

    # ── 管理员注册（仅当无 admin 时可用）──────────────────

    async def admin_register(self, email: str, password: str) -> TokenResponse:
        # 检查是否已有 admin
        if not await self.can_admin_register():
            raise ForbiddenException(message="管理员账号已存在，无法注册")
        await self._check_duplicate_email(email)
        user = await self._create_user(email, password, 'admin')
        return self._issue_tokens(user)

    async def can_admin_register(self) -> bool:
        """是否可以注册管理员（无 admin 用户时返回 True）"""
        result = await self.db.execute(
            select(func.count()).select_from(User).where(User.role == 'admin')
        )
        return result.scalar() == 0

    # ── 通用 ─────────────────────────────────────────────

    async def refresh_token(self, refresh_token: str) -> TokenResponse:
        payload = decode_token(refresh_token)
        if not payload or payload.get("type") != "refresh":
            raise UnauthorizedException("无效的刷新令牌")

        user_id = payload.get("user_id")
        result = await self.db.execute(
            select(User).where(User.id == user_id, User.status == 'active')
        )
        user = result.scalar_one_or_none()
        if not user:
            raise UnauthorizedException("用户不存在或已禁用")
        return self._issue_tokens(user)

    async def get_user_info(self, user_id: int) -> UserInfoResponse:
        result = await self.db.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")

        dept_result = await self.db.execute(
            select(UserDepartment.department_id).where(UserDepartment.user_id == user_id)
        )
        department_ids = [row[0] for row in dept_result.all()]

        return UserInfoResponse(
            id=user.id,
            org_id=user.org_id,
            name=user.name,
            email=user.email,
            role=user.role,
            department_ids=department_ids,
        )
