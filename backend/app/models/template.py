from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, Integer, JSON, Boolean
from datetime import datetime
from app.database import Base


class PlazaTemplate(Base):
    __tablename__ = "plaza_template"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text)
    creator_id = Column(BigInteger, nullable=False)
    creator_type = Column(Enum('admin', 'user'), nullable=False)
    status = Column(Enum('draft', 'published', 'offline', 'deleted'), nullable=False)
    usage_mode = Column(Enum('direct_only', 'collectible', 'both'), nullable=False, default='both')
    current_version = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime)
    display_category = Column(String(50))
    display_tags = Column(JSON)
    display_icon_url = Column(String(500))
    display_order = Column(Integer)
    display_link = Column(String(500))
    welcome_content = Column(Text)
    example_questions = Column(JSON)
    wecom_bot_id = Column(String(128), nullable=True)
    wecom_secret_encrypted = Column(Text, nullable=True)
    wecom_gateway_copaw_agent_id = Column(String(128), nullable=True)
    wecom_filter_tool_messages = Column(Boolean, nullable=False, default=True)
    wecom_filter_thinking = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class TemplateVersion(Base):
    __tablename__ = "template_version"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    template_id = Column(BigInteger, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    version_label = Column(String(50))
    changelog = Column(Text)
    config_snapshot = Column(JSON, nullable=False)
    published_at = Column(DateTime)
    publisher_id = Column(BigInteger, nullable=False)


class TemplateSkillBinding(Base):
    __tablename__ = "template_skill_binding"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    template_version_id = Column(BigInteger, nullable=False, index=True)
    skill_id = Column(BigInteger, nullable=False)
    skill_version = Column(Integer, nullable=False)


class TemplateMcpBinding(Base):
    __tablename__ = "template_mcp_binding"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    template_version_id = Column(BigInteger, nullable=False, index=True)
    mcp_id = Column(BigInteger, nullable=False)
    config_snapshot = Column(JSON, nullable=False)


class PlazaTemplateLog(Base):
    """广场卡片「进入」流水：按行聚合得次数与去重人数。"""

    __tablename__ = "plaza_template_logs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    template_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(BigInteger, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
