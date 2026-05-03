from pydantic import BaseModel
from datetime import datetime


class TemplateCreateRequest(BaseModel):
    name: str
    description: str | None = None
    usage_mode: str = "both"
    config_snapshot: dict
    skill_bindings: list[dict] = []
    mcp_bindings: list[dict] = []
    permissions: list[dict] = [{"grantee_type": "all", "grantee_id": "__ALL__"}]
    display_category: str
    display_tags: list[str]
    display_icon_url: str
    display_order: int | None = None
    display_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None


class TemplateUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    display_category: str | None = None
    display_tags: list[str] | None = None
    display_icon_url: str | None = None
    display_order: int | None = None
    display_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None
    # 传入时：先删后插 permission（与审核通过按部门授权一致）
    department_ids: list[str] | None = None
    user_ids: list[str] | None = None


class TemplateResponse(BaseModel):
    id: int
    name: str
    description: str | None
    status: str
    usage_mode: str
    current_version: int
    creator_id: int
    creator_type: str
    display_category: str | None
    display_category_name: str | None = None
    display_tags: list[str] | None
    display_tags_name: list[str] | None = None
    display_icon_url: str | None
    display_order: int | None
    display_link: str | None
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


class PlazaTemplateWecomResponse(BaseModel):
    bot_id: str | None = None
    secret_configured: bool = False
    gateway_copaw_agent_id: str | None = None
    filter_tool_messages: bool = True
    filter_thinking: bool = True


class PlazaTemplateWecomUpdateRequest(BaseModel):
    bot_id: str
    secret: str | None = None
    filter_tool_messages: bool = True
    filter_thinking: bool = True


class PublishVersionRequest(BaseModel):
    version_label: str | None = None
    changelog: str
    config_snapshot: dict
    skill_bindings: list[dict] = []
    mcp_bindings: list[dict] = []
