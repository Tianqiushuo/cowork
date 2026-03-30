from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, Integer
from datetime import datetime
from app.database import Base


class Skill(Base):
    __tablename__ = "skill"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    owner_type = Column(Enum('global', 'user'), nullable=False)
    owner_id = Column(BigInteger)
    name = Column(String(200), nullable=False)
    description = Column(Text)
    current_version = Column(Integer, nullable=False, default=1)
    latest_package_path = Column(String(500))  # nullable, set after first version published
    status = Column(Enum('active', 'disabled', 'deleted'), nullable=False, default='active')
    creator_id = Column(BigInteger, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class SkillVersion(Base):
    __tablename__ = "skill_version"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    skill_id = Column(BigInteger, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    changelog = Column(Text, nullable=False)
    package_path = Column(String(500), nullable=False)
    publisher_id = Column(BigInteger)  # nullable, optional
    published_at = Column(DateTime, nullable=False, default=datetime.utcnow)
