from typing import Literal

from pydantic import BaseModel, Field
from datetime import datetime


class UserRoleUpdateRequest(BaseModel):
    role: Literal['admin', 'user'] = Field(description="平台角色")


class UserResponse(BaseModel):
    id: int
    org_id: int
    user_code: str | None = None
    email: str | None
    phone: str | None
    name: str
    role: str
    status: str
    created_at: datetime
    last_login_at: datetime | None
    dept_hierarchy: list[str] = []

    class Config:
        from_attributes = True
