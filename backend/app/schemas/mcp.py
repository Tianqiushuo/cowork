from pydantic import BaseModel
from datetime import datetime


class McpResponse(BaseModel):
    id: int
    org_id: int
    owner_type: str
    owner_id: int | None
    name: str
    description: str | None
    transport: str
    config: dict | None = None
    status: str
    creator_id: int | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class McpCreateRequest(BaseModel):
    name: str
    description: str | None = None
    transport: str = "stdio"
    config: dict = {}


class McpUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    config: dict | None = None
