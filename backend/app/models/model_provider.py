from sqlalchemy import Column, BigInteger, String, Integer, Boolean, DateTime, Enum, JSON
from datetime import datetime
from app.database import Base


class ModelProvider(Base):
    __tablename__ = "model_provider"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    provider_key = Column(String(100), nullable=False)
    display_name = Column(String(200), nullable=False)
    api_endpoint = Column(String(500))
    api_key_encrypted = Column(String(500))
    chat_model = Column(String(50), nullable=False, default='OpenAIChatModel')
    generate_kwargs = Column(JSON, nullable=True)
    status = Column(Enum('active', 'disabled'), nullable=False, default='active')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ModelEntry(Base):
    __tablename__ = "model_entry"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provider_id = Column(BigInteger, nullable=False, index=True)
    model_key = Column(String(200), nullable=False)
    display_name = Column(String(200), nullable=False)
    tags = Column(String(500))
    context_length = Column(Integer)
    is_default = Column(Boolean, nullable=False, default=False)
    is_restricted = Column(Boolean, nullable=False, default=False)
    status = Column(Enum('active', 'disabled'), nullable=False, default='active')
