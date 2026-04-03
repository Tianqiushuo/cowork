from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime
from app.models import ModelProvider, ModelEntry
from app.schemas.model import ModelProviderResponse, ModelProviderCreateRequest, ModelProviderUpdateRequest, ModelEntryResponse, ModelEntryCreateRequest
from app.schemas.common import PaginatedData
from app.core.security import encrypt_aes, decrypt_aes
from app.core.exceptions import NotFoundException
from app.services.copaw_client import CoPawApiClient
from app.services.model_sync import sync_provider_to_copaw


class ModelService:
    def __init__(self, db: AsyncSession, copaw_client: CoPawApiClient = None):
        self.db = db
        self.copaw = copaw_client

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

        # 同步到 CoPaw
        if self.copaw:
            try:
                await sync_provider_to_copaw(self.db, self.copaw, provider)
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

        # 同步到 CoPaw
        if self.copaw:
            try:
                await sync_provider_to_copaw(self.db, self.copaw, provider)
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
        if not self.copaw:
            return {"success": False, "message": "CoPaw 未连接"}
        try:
            # 通过 CoPaw 测试连通性
            await self.copaw.set_provider_config(provider.provider_key, {
                "base_url": provider.api_endpoint or ""
            })
            return {"success": True, "message": "连接成功"}
        except Exception as e:
            return {"success": False, "message": str(e)}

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

        # 同步到 CoPaw：重新同步整个 provider（包含所有模型）
        if self.copaw:
            try:
                provider_result = await self.db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
                provider = provider_result.scalar_one_or_none()
                if provider:
                    await sync_provider_to_copaw(self.db, self.copaw, provider)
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

    async def list_all_active_entries(self, org_id: int) -> list[ModelEntryResponse]:
        """列出所有活跃模型（用户可选）"""
        result = await self.db.execute(
            select(ModelEntry).join(ModelProvider, ModelEntry.provider_id == ModelProvider.id)
            .where(ModelProvider.org_id == org_id, ModelProvider.status == 'active',
                   ModelEntry.status == 'active', ModelEntry.is_restricted == False)
        )
        return [ModelEntryResponse.model_validate(e) for e in result.scalars().all()]
