from sqlalchemy import Column, BigInteger, String, DateTime, Enum, Boolean, Integer
from datetime import datetime
from app.database import Base


class UserCapability(Base):
    __tablename__ = "user_capability"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    target_type = Column(Enum('role', 'user'), nullable=False)
    target_id = Column(String(50), nullable=False)
    capability = Column(Enum('create_personal_instance', 'install_global_skill', 'create_user_skill', 'use_skill_builder', 'create_user_mcp', 'submit_for_review', 'view_others_chat_history'), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    max_count = Column(Integer)
