from sqlalchemy import Column, BigInteger, Integer, DateTime, Enum, JSON
from datetime import datetime
from app.database import Base


class InstanceSkillBinding(Base):
    __tablename__ = "instance_skill_binding"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id = Column(BigInteger, nullable=False, index=True)
    relation_type = Column(Enum('template_bundled', 'user_installed', 'user_created'), nullable=False)
    skill_id = Column(BigInteger, nullable=False)
    installed_version = Column(Integer, nullable=False)
    status = Column(Enum('active', 'detached', 'deleted'), nullable=False, default='active')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class InstanceMcpBinding(Base):
    __tablename__ = "instance_mcp_binding"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id = Column(BigInteger, nullable=False, index=True)
    relation_type = Column(Enum('template_bundled', 'user_installed', 'user_created'), nullable=False)
    mcp_id = Column(BigInteger, nullable=False)
    config_snapshot = Column(JSON)
    source_mcp_id = Column(BigInteger)
    status = Column(Enum('active', 'detached', 'deleted'), nullable=False, default='active')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
