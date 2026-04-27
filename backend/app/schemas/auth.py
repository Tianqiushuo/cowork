from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class BindQwTokenRequest(BaseModel):
    qw_token: str


class UserInfoResponse(BaseModel):
    id: int
    org_id: int
    user_code: str | None = None
    name: str
    email: str | None
    role: str
    dept_hierarchy: list[str] = []
    dept_id: str | None = None
    dept_name: str | None = None
