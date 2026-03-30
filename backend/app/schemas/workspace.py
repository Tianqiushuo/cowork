from pydantic import BaseModel, Field
from datetime import datetime


class WorkspaceResponse(BaseModel):
    id: int
    type: str
    name: str | None
    description: str | None
    source_template_id: int | None
    template_name: str | None = None
    copaw_agent_id: str
    sync_status: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class UseTemplateResponse(BaseModel):
    workspace_id: int
    copaw_agent_id: str
    is_new: bool


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
