from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.models import User, Organization
from app.services.hrm_sys_user_service import HrmSysUserService
from app.schemas.auth import TokenResponse, UserInfoResponse
from app.core.security import verify_password, hash_password, create_access_token, create_refresh_token, decode_token
from app.core.exceptions import UnauthorizedException, NotFoundException, ConflictException, ForbiddenException, BadRequestException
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
        subject = {
            "user_id": user.id,
            "org_id": user.org_id,
            "role": user.role,
            "user_code": user.user_code,
        }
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
        user.last_login_at = datetime.utcnow()
        await self.db.commit()
        return self._issue_tokens(user)

    async def complete_idt_login(self, user_info: dict) -> TokenResponse:
        """
        处理 IDTrust `get_user_info` 返回的 JSON。

        - 工号映射：IdP 的 `sub_account` **对应本系统 `user.user_code`**（按 `user.user_code == sub_account` 查找老用户）。
        - `sso_subject` 可存同值以便与会话/审计中 IdP subject 对齐，业务主匹配字段为 **`user_code`**。
        - 已存在且启用：只更新 `last_login_at`，签发 JWT。
        - 已存在且禁用：401，避免静默建新号。
        - 不存在：在默认组织下新建 `user`，`password_hash` 为空（不能走 /auth/login，仅 SSO）。
          新建时写入 `user_code=sub_account`，并用工号反查 HRM `sys_user.code` 取姓名、邮箱与 HRM `user_id`；
          查无 HRM 行或字段为空时再按需要由调用方扩展兜底（当前仍写入 HRM 或 IdP 侧拿到的字段）。
        """
        sub = user_info.get("sub_account")
        if sub is None or str(sub).strip() == "":
            raise BadRequestException("IDTrust 用户信息缺少 sub_account")

        sub_str = str(sub).strip()
        result = await self.db.execute(select(User).where(User.user_code == sub_str))
        user = result.scalar_one_or_none()
        now = datetime.utcnow()

        if user:
            if user.status != "active":
                raise UnauthorizedException("用户已禁用")
            user.last_login_at = now
            await self.db.commit()
            await self.db.refresh(user)
            return self._issue_tokens(user)

        await self._ensure_default_org()

        # hrm_user_id 为 HRM sys_user.user_id（字符串主键），勿赋给本地 User.id（BigInteger 自增）
        hrm_email, hrm_name, _hrm_user_id = await self._idt_hrm_name_email(sub_str)
        user = User(
            id=_hrm_user_id,
            org_id=settings.DEFAULT_ORG_ID,
            user_code=sub_str,
            email=hrm_email,
            name=hrm_name,
            role="user",
            status="active",
            password_hash=None,
            sso_subject=sub_str,
            created_at=now,
            last_login_at=now,
        )
        self.db.add(user)
        try:
            await self.db.commit()
            await self.db.refresh(user)
        except IntegrityError:
            await self.db.rollback()
            result = await self.db.execute(
                select(User).where(User.user_code == sub_str)
            )
            user = result.scalar_one_or_none()
            if not user:
                raise BadRequestException("用户创建失败，请重试")
            user.last_login_at = now
            await self.db.commit()
        return self._issue_tokens(user)

    async def _idt_hrm_name_email(self, sub_str: str) -> tuple[str | None, str | None, str | None]:
        """
        用工号匹配 sys_user.code，得到 (邮箱偏好, 姓名, HRM user_id)。
        邮箱优先业务邮箱 email，其次 internal_email。
        姓名优先 name，其次 nick_name，再次 username。
        无行或均为空则返回 (None, None, None)，由 IdP 信息兜底。
        """
        hrm = await HrmSysUserService(self.db).get_by_code(sub_str)
        if not hrm:
            return None, None, None

        raw_mail = (hrm.email or "").strip() or (hrm.internal_email or "").strip()
        email_pref = raw_mail if raw_mail else None

        raw_name = (
            (hrm.name or "").strip()
            or (hrm.nick_name or "").strip()
            or (hrm.username or "").strip()
        )
        name_pref = raw_name if raw_name else None
        user_id_pref = (hrm.user_id or "").strip() or None
        return email_pref, name_pref, user_id_pref

    def _truncate_email(self, email: str, max_len: int = 200) -> str:
        # user.email 字段长度 200，超长时截断本地部分，避免写入失败
        if len(email) <= max_len:
            return email
        local, _, domain = email.rpartition("@")
        if not domain:
            return email[:max_len]
        keep_local = max_len - len(domain) - 1
        if keep_local < 1:
            return email[:max_len]
        return f"{local[:keep_local]}@{domain}"

    async def _resolve_idt_email(self, sub_str: str, preferred: str | None) -> str:
        # 占位邮箱域名仅用于 SSO 用户；不与真实企业邮冲突时可保持 {sub}@idt.sso
        placeholder = f"{sub_str}@idt.sso"
        if preferred:
            preferred = str(preferred).strip()
            if not preferred:
                return await self._ensure_unique_email(placeholder)
            result = await self.db.execute(select(User).where(User.email == preferred))
            existing = result.scalar_one_or_none()
            if existing is None:
                return preferred
            if existing.sso_subject == sub_str:
                return preferred
        return await self._ensure_unique_email(placeholder)

    async def _ensure_unique_email(self, email: str) -> str:
        # 简单递增后缀直到找不到占用（并发下仍可能撞唯一约束，概率极低）
        candidate = email
        suffix = 0
        while True:
            result = await self.db.execute(select(User).where(User.email == candidate))
            if result.scalar_one_or_none() is None:
                return candidate
            suffix += 1
            base, _, domain = email.partition("@")
            dom = domain or "idt.sso"
            candidate = f"{base}.{suffix}@{dom}"

    async def get_user_info(self, user_id: int) -> UserInfoResponse:
        result = await self.db.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")

        hrm_svc = HrmSysUserService(self.db)
        hrm = await hrm_svc.get_by_code(user.user_code or "")
        dept_hierarchy = hrm_svc.dept_hierarchy_from_row(hrm)
        if hrm:
            dept_id = (hrm.dept_id or "").strip() or None
            dept_name = (hrm.dept_name or "").strip() or None
        else:
            dept_id, dept_name = None, None

        return UserInfoResponse(
            id=user.id,
            org_id=user.org_id,
            user_code=user.user_code,
            name=user.name,
            email=user.email,
            role=user.role,
            dept_hierarchy=dept_hierarchy,
            dept_id=dept_id,
            dept_name=dept_name,
        )
