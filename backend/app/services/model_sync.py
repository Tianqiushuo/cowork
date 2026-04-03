"""模型配置同步服务：管理页面 → CoPaw"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models import ModelProvider, ModelEntry
from app.services.copaw_client import CoPawApiClient
from app.core.security import decrypt_aes

logger = logging.getLogger(__name__)


async def _get_copaw_providers(copaw: CoPawApiClient) -> dict:
    """从 CoPaw 动态获取所有 provider 的字典 {id: provider_info}"""
    try:
        providers_list = await copaw._request("GET", "/api/models")
        return {p["id"]: p for p in providers_list}
    except Exception as e:
        logger.warning(f"Failed to fetch CoPaw providers: {e}")
        return {}


async def sync_all_models_to_copaw(db: AsyncSession, copaw: CoPawApiClient):
    """启动时同步所有 provider 和模型到 CoPaw"""
    try:
        # 动态从 CoPaw 获取实际 provider 列表，用于区分内置和自定义
        copaw_providers = await _get_copaw_providers(copaw)

        result = await db.execute(
            select(ModelProvider).where(ModelProvider.status == 'active')
        )
        for provider in result.scalars().all():
            await sync_provider_to_copaw(db, copaw, provider, copaw_providers)

    except Exception as e:
        logger.error(f"Sync all models failed: {e}")
        raise


async def sync_provider_to_copaw(db: AsyncSession, copaw: CoPawApiClient,
                                  provider: ModelProvider, copaw_providers: dict = None):
    """同步单个 provider 到 CoPaw"""
    try:
        # 获取该 provider 的所有活跃模型
        result = await db.execute(
            select(ModelEntry).where(
                ModelEntry.provider_id == provider.id,
                ModelEntry.status == 'active'
            )
        )
        models = [{"id": e.model_key, "name": e.display_name} for e in result.scalars().all()]

        # 动态获取 CoPaw provider 列表（如果未传入）
        if copaw_providers is None:
            copaw_providers = await _get_copaw_providers(copaw)

        existing = copaw_providers.get(provider.provider_key)

        if existing is not None and not existing.get("is_custom", False):
            # CoPaw 内置 provider：只配置 API Key（模型列表由 CoPaw 内置定义，不可修改）
            config_payload = {
                "base_url": provider.api_endpoint or "",
            }
            if provider.api_key_encrypted:
                api_key = decrypt_aes(provider.api_key_encrypted)
                config_payload["api_key"] = api_key
            if provider.generate_kwargs:
                config_payload["generate_kwargs"] = provider.generate_kwargs
            if config_payload:
                await copaw.set_provider_config(provider.provider_key, config_payload)
            logger.info(f"Synced builtin provider: {provider.provider_key}")
        else:
            # 自定义 provider：若已存在则先删除再重建（确保模型列表最新）
            if existing and existing.get("is_custom", False):
                try:
                    await copaw._request(
                        "DELETE", f"/api/models/custom-providers/{provider.provider_key}"
                    )
                except Exception:
                    pass

            custom_provider_payload: dict = {
                "id": provider.provider_key,
                "name": provider.display_name,
                "default_base_url": provider.api_endpoint or "",
                "chat_model": provider.chat_model or "OpenAIChatModel",
                "models": models,
            }
            if provider.generate_kwargs:
                custom_provider_payload["generate_kwargs"] = provider.generate_kwargs
            await copaw._request("POST", "/api/models/custom-providers", json=custom_provider_payload)

            config_payload = {
                "base_url": provider.api_endpoint or "",
            }
            if provider.api_key_encrypted:
                api_key = decrypt_aes(provider.api_key_encrypted)
                config_payload["api_key"] = api_key
            if provider.generate_kwargs:
                config_payload["generate_kwargs"] = provider.generate_kwargs
            if config_payload:
                await copaw.set_provider_config(provider.provider_key, config_payload)

            logger.info(f"Synced custom provider: {provider.provider_key} with {len(models)} models")

    except Exception as e:
        logger.warning(f"Failed to sync provider {provider.provider_key}: {e}")
