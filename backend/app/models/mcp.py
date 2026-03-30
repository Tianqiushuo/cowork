from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, JSON
from datetime import datetime
from app.database import Base


class Mcp(Base):
    __tablename__ = "mcp"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    owner_type = Column(Enum('global', 'user'), nullable=False)
    owner_id = Column(BigInteger)
    name = Column(String(200), nullable=False)
    description = Column(Text)
    transport = Column(Enum('stdio', 'streamable_http', 'sse'), nullable=False, default='stdio')
    config = Column(JSON)
    config_encrypted = Column(Text)
    status = Column(Enum('active', 'disabled', 'deleted'), nullable=False, default='active')
    creator_id = Column(BigInteger)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
