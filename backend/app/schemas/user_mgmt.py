from pydantic import BaseModel
from datetime import datetime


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
    department_ids: list[int] = []

    class Config:
        from_attributes = True


class UserCreateRequest(BaseModel):
    email: str
    name: str
    password: str
    role: str = "user"
    code: str | None = None
    phone: str | None = None
    department_ids: list[int] = []


class UserUpdateRequest(BaseModel):
    name: str | None = None
    user_code: str | None = None
    phone: str | None = None
    role: str | None = None
    department_ids: list[int] | None = None


class DepartmentResponse(BaseModel):
    id: int
    org_id: int
    parent_id: int | None
    name: str
    sort_order: int
    created_at: datetime
    children: list['DepartmentResponse'] = []

    class Config:
        from_attributes = True


class DepartmentCreateRequest(BaseModel):
    name: str
    parent_id: int | None = None
    sort_order: int = 0


class DepartmentUpdateRequest(BaseModel):
    name: str | None = None
    parent_id: int | None = None
    sort_order: int | None = None
