from pydantic import BaseModel
from datetime import datetime


class ModelProviderResponse(BaseModel):
    id: int
    org_id: int
    provider_key: str
    display_name: str
    api_endpoint: str | None
    api_key_encrypted: str | None = None
    chat_model: str = "OpenAIChatModel"
    generate_kwargs: dict | None = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class ModelProviderCreateRequest(BaseModel):
    provider_key: str
    display_name: str
    api_endpoint: str | None = None
    api_key: str | None = None
    chat_model: str = "OpenAIChatModel"
    generate_kwargs: dict | None = None


class ModelProviderUpdateRequest(BaseModel):
    display_name: str | None = None
    api_endpoint: str | None = None
    api_key: str | None = None
    chat_model: str | None = None
    generate_kwargs: dict | None = None


class ModelEntryResponse(BaseModel):
    id: int
    provider_id: int
    model_key: str
    display_name: str
    tags: str | None
    context_length: int | None
    is_default: bool
    is_restricted: bool
    status: str

    class Config:
        from_attributes = True


class ModelEntryCreateRequest(BaseModel):
    model_key: str
    display_name: str
    tags: str | None = None
    context_length: int | None = None
    is_default: bool = False
    is_restricted: bool = False


class ActiveModelRequest(BaseModel):
    model_entry_id: int
