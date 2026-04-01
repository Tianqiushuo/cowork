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
    app_category: str
    app_tags: list[str]
    app_icon_url: str
    display_order: int | None = None
    app_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None


class TemplateUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    avatar_url: str | None = None
    app_category: str | None = None
    app_tags: list[str] | None = None
    app_icon_url: str | None = None
    display_order: int | None = None
    app_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None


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
    app_category: str | None
    app_tags: list[str] | None
    app_icon_url: str | None
    display_order: int | None
    app_link: str | None
    welcome_content: str | None
    example_questions: list[dict] | None
    is_collected: bool = False
    collected_workspace_id: int | None = None
    enter_click_count: int = 0
    users_count: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TemplateEnterClickResponse(BaseModel):
    enter_click_count: int
    users_count: int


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
