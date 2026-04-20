from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import (
    select,
    exists,
    false,
    func,
    literal,
    true,
    or_,
    and_,
)
from datetime import datetime
from app.deps import Principal
from app.models import ModelProvider, ModelEntry, Permission
from app.schemas.model import ModelProviderResponse, ModelProviderCreateRequest, ModelProviderUpdateRequest, ModelEntryResponse, ModelEntryCreateRequest
from app.schemas.common import PaginatedData
from app.core.security import encrypt_aes, decrypt_aes
from app.core.exceptions import NotFoundException
from app.services.copaw_client import CoPawApiClient
from app.services.model_sync import sync_provider_to_copaw
from app.services.agent_router import AgentRouter


class ModelService:
    def __init__(self, db: AsyncSession, agent_router: AgentRouter = None):
        self.db = db
        self.router = agent_router

    @staticmethod
    def _entry_visibility_sql(principal: Principal):
        """模型条目可见性：无 permission 记录=全员；有记录时 all/部门/用户并集。

        管理员在前台不受条目级 ACL 限制（仍受 is_restricted 约束，由查询侧过滤）。
        """
        if principal.role == "admin":
            return true()

        org_id = principal.org_id
        viewer_uid = str(principal.user_id).strip()
        dept_ids = [
            str(d).strip()
            for d in (principal.dept_hierarchy or [])
            if d is not None and str(d).strip()
        ]
        p = Permission
        gid = func.trim(p.grantee_id)
        base_perm = (
            p.org_id == org_id,
            p.asset_type == "model_entry",
            p.asset_id == ModelEntry.id,
        )
        # 任一匹配即命中：all / 当前用户 / 当前部门链（并集）
        grant_match = or_(
            p.grantee_type == "all",
            and_(p.grantee_type == "user", gid == viewer_uid),
            and_(p.grantee_type == "department", gid.in_(dept_ids))
            if dept_ids
            else false(),
        )
        defined = exists(
            select(literal(1))
            .select_from(p)
            .where(*base_perm)
            .correlate(ModelEntry)
        )
        hit = exists(
            select(literal(1))
            .select_from(p)
            .where(*base_perm, grant_match)
            .correlate(ModelEntry)
        )
        # 无 permission 行 = 不限制；有行则须命中其一
        return ~defined | hit

    async def list_providers(self, org_id: int) -> list[ModelProviderResponse]:
        result = await self.db.execute(
            select(ModelProvider).where(ModelProvider.org_id == org_id, ModelProvider.status == 'active')
        )
        return [ModelProviderResponse.model_validate(p) for p in result.scalars().all()]

    # CoPaw 内置 provider 列表
    COPAW_BUILTIN_PROVIDERS = {
        'openai', 'dashscope', 'anthropic', 'gemini', 'deepseek',
        'kimi', 'minimax', 'zhipuai', 'ollama', 'llamacpp', 'mlx',
    }

    async def create_provider(self, org_id: int, data: ModelProviderCreateRequest) -> ModelProviderResponse:
        provider = ModelProvider(
            org_id=org_id, provider_key=data.provider_key, display_name=data.display_name,
            api_endpoint=data.api_endpoint,
            api_key_encrypted=encrypt_aes(data.api_key) if data.api_key else None,
            chat_model=data.chat_model,
            generate_kwargs=data.generate_kwargs,
            status='active', created_at=datetime.utcnow()
        )
        self.db.add(provider)
        await self.db.commit()
        await self.db.refresh(provider)

        # 同步到 CoPaw（广播到所有 worker）
        if self.router:
            try:
                for worker in self.router.healthy_workers():
                    await sync_provider_to_copaw(self.db, worker.client, provider)
            except Exception as e:
                pass

        return ModelProviderResponse.model_validate(provider)

    async def update_provider(self, provider_id: int, data: ModelProviderUpdateRequest) -> ModelProviderResponse:
        result = await self.db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
        provider = result.scalar_one_or_none()
        if not provider:
            raise NotFoundException("供应商不存在")
        if data.display_name is not None:
            provider.display_name = data.display_name
        if data.api_endpoint is not None:
            provider.api_endpoint = data.api_endpoint
        if data.api_key is not None:
            provider.api_key_encrypted = encrypt_aes(data.api_key)
        if data.chat_model is not None:
            provider.chat_model = data.chat_model
        if data.generate_kwargs is not None:
            provider.generate_kwargs = data.generate_kwargs
        await self.db.commit()
        await self.db.refresh(provider)

        # 同步到 CoPaw（广播到所有 worker）
        if self.router:
            try:
                for worker in self.router.healthy_workers():
                    await sync_provider_to_copaw(self.db, worker.client, provider)
            except Exception:
                pass

        return ModelProviderResponse.model_validate(provider)

    async def delete_provider(self, provider_id: int):
        result = await self.db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
        provider = result.scalar_one_or_none()
        if not provider:
            raise NotFoundException("供应商不存在")
        provider.status = 'disabled'
        await self.db.commit()

    async def test_provider(self, provider_id: int) -> dict:
        result = await self.db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
        provider = result.scalar_one_or_none()
        if not provider:
            raise NotFoundException("供应商不存在")
        if not self.router:
            return {"success": False, "message": "CoPaw 未连接"}
        # 广播测试到所有 worker
        errors = []
        for worker in self.router.healthy_workers():
            try:
                await worker.client.set_provider_config(provider.provider_key, {
                    "base_url": provider.api_endpoint or ""
                })
            except Exception as e:
                errors.append(f"{worker.url}: {e}")
        if errors:
            return {"success": False, "message": "; ".join(errors)}
        return {"success": True, "message": "连接成功"}

    async def list_entries(self, provider_id: int) -> list[ModelEntryResponse]:
        result = await self.db.execute(select(ModelEntry).where(ModelEntry.provider_id == provider_id, ModelEntry.status == 'active'))
        return [ModelEntryResponse.model_validate(e) for e in result.scalars().all()]

    async def create_entry(self, provider_id: int, data: ModelEntryCreateRequest) -> ModelEntryResponse:
        entry = ModelEntry(
            provider_id=provider_id, model_key=data.model_key, display_name=data.display_name,
            tags=data.tags, context_length=data.context_length, is_default=data.is_default,
            is_restricted=data.is_restricted, status='active'
        )
        self.db.add(entry)
        await self.db.commit()
        await self.db.refresh(entry)

        # 同步到 CoPaw：重新同步整个 provider（广播到所有 worker）
        if self.router:
            try:
                provider_result = await self.db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
                provider = provider_result.scalar_one_or_none()
                if provider:
                    for worker in self.router.healthy_workers():
                        await sync_provider_to_copaw(self.db, worker.client, provider)
            except Exception:
                pass

        return ModelEntryResponse.model_validate(entry)

    async def delete_entry(self, entry_id: int):
        result = await self.db.execute(select(ModelEntry).where(ModelEntry.id == entry_id))
        entry = result.scalar_one_or_none()
        if not entry:
            raise NotFoundException("模型不存在")
        entry.status = 'disabled'
        await self.db.commit()

    async def list_all_active_entries(
        self, org_id: int, principal: Principal
    ) -> list[ModelEntryResponse]:
        """列出当前用户可见的活跃模型（permission + is_restricted）。"""
        vis = self._entry_visibility_sql(principal)
        result = await self.db.execute(
            select(ModelEntry)
            .join(ModelProvider, ModelEntry.provider_id == ModelProvider.id)
            .where(
                ModelProvider.org_id == org_id,
                ModelProvider.status == "active",
                ModelEntry.status == "active",
                ModelEntry.is_restricted == False,
                vis,
            )
        )
        return [ModelEntryResponse.model_validate(e) for e in result.scalars().all()]

    async def can_activate_entry(self, org_id: int, principal: Principal, entry_id: int) -> bool:
        """切换模型前校验：归属租户、可用且对当前主体可见。"""
        vis = self._entry_visibility_sql(principal)
        result = await self.db.execute(
            select(ModelEntry.id)
            .join(ModelProvider, ModelEntry.provider_id == ModelProvider.id)
            .where(
                ModelEntry.id == entry_id,
                ModelProvider.org_id == org_id,
                ModelProvider.status == "active",
                ModelEntry.status == "active",
                ModelEntry.is_restricted == False,
                vis,
            )
        )
        return result.scalar_one_or_none() is not None

    async def pick_default_visible_entry(
        self, org_id: int, principal: Principal
    ) -> tuple[ModelEntry, ModelProvider] | None:
        """新建工作区时：在可见模型中选 is_default 优先的一条。"""
        vis = self._entry_visibility_sql(principal)
        result = await self.db.execute(
            select(ModelEntry, ModelProvider)
            .join(ModelProvider, ModelEntry.provider_id == ModelProvider.id)
            .where(
                ModelProvider.org_id == org_id,
                ModelProvider.status == "active",
                ModelEntry.status == "active",
                ModelEntry.is_restricted == False,
                vis,
            )
            .order_by(ModelEntry.is_default.desc(), ModelEntry.id.asc())
            .limit(1)
        )
        row = result.first()
        if not row:
            return None
        return row[0], row[1]
