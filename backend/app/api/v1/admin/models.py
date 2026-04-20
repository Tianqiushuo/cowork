from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.deps import require_admin, Principal
from app.schemas.model import ModelProviderResponse, ModelProviderCreateRequest, ModelProviderUpdateRequest, ModelEntryResponse, ModelEntryCreateRequest
from app.services.model_service import ModelService

router = APIRouter(prefix="/model-providers", tags=["admin-models"])


@router.get("", response_model=list[ModelProviderResponse])
async def list_providers(principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await ModelService(db).list_providers(principal.org_id)


@router.post("", response_model=ModelProviderResponse)
async def create_provider(data: ModelProviderCreateRequest, request: Request,
                          principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    router_svc = request.app.state.agent_router
    return await ModelService(db, router_svc).create_provider(principal.org_id, data)


@router.put("/{provider_id}", response_model=ModelProviderResponse)
async def update_provider(provider_id: int, data: ModelProviderUpdateRequest, request: Request,
                          principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    router_svc = request.app.state.agent_router
    return await ModelService(db, router_svc).update_provider(provider_id, data)


@router.delete("/{provider_id}")
async def delete_provider(provider_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await ModelService(db).delete_provider(provider_id)
    return {"message": "ok"}


@router.post("/{provider_id}/test")
async def test_provider(provider_id: int, request: Request,
                        principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    router_svc = request.app.state.agent_router
    return await ModelService(db, router_svc).test_provider(provider_id)


# Model entries
model_entries_router = APIRouter(prefix="/model-entries", tags=["admin-models"])


@model_entries_router.get("", response_model=list[ModelEntryResponse])
async def list_entries(provider_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await ModelService(db).list_entries(provider_id)


@model_entries_router.post("", response_model=ModelEntryResponse)
async def create_entry(provider_id: int, data: ModelEntryCreateRequest, request: Request,
                       principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    router_svc = request.app.state.agent_router
    return await ModelService(db, router_svc).create_entry(provider_id, data)


@model_entries_router.delete("/{entry_id}")
async def delete_entry(entry_id: int, principal: Principal = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await ModelService(db).delete_entry(entry_id)
    return {"message": "ok"}
