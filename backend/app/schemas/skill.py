from pydantic import BaseModel
from datetime import datetime


class SkillResponse(BaseModel):
    id: int
    org_id: int
    owner_type: str
    owner_id: int | None
    name: str
    description: str | None
    current_version: int
    latest_package_path: str | None
    status: str
    creator_id: int | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class SkillCreateRequest(BaseModel):
    name: str
    description: str | None = None


class SkillVersionRequest(BaseModel):
    changelog: str


class SkillVersionResponse(BaseModel):
    id: int
    skill_id: int
    version: int
    changelog: str
    package_path: str
    publisher_id: int | None = None
    published_at: datetime

    class Config:
        from_attributes = True
