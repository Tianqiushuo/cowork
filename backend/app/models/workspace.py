from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, Integer, JSON, Boolean
from datetime import datetime
from app.database import Base


class BusinessWorkspace(Base):
    __tablename__ = "business_workspace"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    copaw_agent_id = Column(String(50), nullable=False, unique=True)
    type = Column(Enum('template_direct', 'personal_instance'), nullable=False)
    source_template_id = Column(BigInteger)
    name = Column(String(200))
    description = Column(Text)
    avatar_url = Column(String(500))
    instance_config = Column(JSON)
    origin_template_id = Column(BigInteger)
    origin_version = Column(Integer)
    copaw_instance_url = Column(String(500))
    default_model_id = Column(BigInteger)
    sync_status = Column(Enum('synced', 'syncing', 'sync_failed'), nullable=False, default='synced')
    sync_retry_count = Column(Integer, nullable=False, default=0)
    last_sync_error = Column(Text)
    status = Column(Enum('active', 'suspended', 'deleted'), nullable=False, default='active')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class Session(Base):
    __tablename__ = "session"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id = Column(BigInteger, nullable=False, index=True)
    copaw_session_id = Column(String(200))
    copaw_chat_id = Column(String(100))
    session_source_type = Column(Enum('web', 'wecom', 'feishu', 'dingtalk', 'api', 'system'), nullable=False)
    copaw_user_id = Column(String(100))
    is_channel_fixed = Column(Boolean, nullable=False, default=False)
    channel_enabled = Column(Boolean, nullable=False, default=True)
    title = Column(String(200))
    status = Column(Enum('active', 'archived', 'deleted'), nullable=False, default='active')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_active_at = Column(DateTime)
