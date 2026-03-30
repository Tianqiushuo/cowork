from pydantic import BaseModel
from datetime import datetime


class ChatRequest(BaseModel):
    workspace_id: int
    session_id: int
    input: list[dict]


class ChatStopRequest(BaseModel):
    workspace_id: int
    session_id: int


class SessionResponse(BaseModel):
    id: int
    workspace_id: int
    copaw_session_id: str
    copaw_chat_id: str
    copaw_user_id: str
    session_source_type: str
    is_channel_fixed: bool
    channel_enabled: bool
    title: str | None
    status: str
    created_at: datetime
    last_active_at: datetime | None

    class Config:
        from_attributes = True


class ChatHistoryResponse(BaseModel):
    messages: list[dict]
    status: str
