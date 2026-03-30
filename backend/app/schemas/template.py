from pydantic import BaseModel
from datetime import datetime


class TemplateCreateRequest(BaseModel):
    name: str
    description: str | None = None
    avatar_url: str | None = None
    category: str | None = None
    usage_mode: str = "both"
    config_snapshot: dict
    skill_bindings: list[dict] = []
    mcp_bindings: list[dict] = []
    permissions: list[dict] = [{"grantee_type": "all", "grantee_id": "__ALL__"}]


class TemplateUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    avatar_url: str | None = None


class TemplateResponse(BaseModel):
    id: int
    name: str
    description: str | None
    avatar_url: str | None
    category: str | None
    status: str
    usage_mode: str
    current_version: int
    creator_id: int
    creator_type: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TemplateDetailResponse(TemplateResponse):
    config_snapshot: dict
    skill_bindings: list[dict]
    mcp_bindings: list[dict]
    permissions: list[dict]


class PublishVersionRequest(BaseModel):
    version_label: str | None = None
    changelog: str
    config_snapshot: dict
    skill_bindings: list[dict] = []
    mcp_bindings: list[dict] = []
