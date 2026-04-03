from pydantic import BaseModel, Field
from datetime import datetime


class WorkspaceResponse(BaseModel):
    id: int
    type: str
    name: str | None
    description: str | None
    avatar_url: str | None = None
    instance_config: dict | None = None
    source_template_id: int | None
    template_name: str | None = None
    copaw_agent_id: str
    default_model_id: int | None = None
    sync_status: str
    status: str
    created_at: datetime
    # 聊天欢迎区（get 详情时由服务层解析：广场直链读 plaza_template，工作区读 business_workspace）
    chat_welcome_content: str | None = None
    chat_app_description: str | None = None
    chat_icon_url: str | None = None
    chat_example_questions: list[dict] | None = None

    class Config:
        from_attributes = True


class UseTemplateResponse(BaseModel):
    workspace_id: int
    copaw_agent_id: str
    is_new: bool


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    display_category: str = Field(..., min_length=1, max_length=50)
    display_tags: list[str] = Field(..., min_length=1)
    display_icon_url: str = Field(..., min_length=1, max_length=500)
    display_order: int | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None
