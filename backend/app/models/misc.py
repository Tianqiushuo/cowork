from sqlalchemy import Column, BigInteger, String, DateTime, Enum, Integer
from datetime import datetime
from app.database import Base


class ApiKey(Base):
    __tablename__ = "api_key"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    name = Column(String(200), nullable=False)
    key_hash = Column(String(255), nullable=False, unique=True)
    key_prefix = Column(String(10), nullable=False)
    secret_encrypted = Column(String(500), nullable=False)
    created_by = Column(BigInteger, nullable=False)
    expires_at = Column(DateTime)
    status = Column(Enum('active', 'revoked'), nullable=False, default='active')
    last_used_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class WebhookSubscription(Base):
    __tablename__ = "webhook_subscription"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    url = Column(String(500), nullable=False)
    secret = Column(String(255), nullable=False)
    events = Column(String(1000), nullable=False)
    status = Column(Enum('active', 'disabled'), nullable=False, default='active')
    last_triggered_at = Column(DateTime)
    failure_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class TranscriptionConfig(Base):
    __tablename__ = "transcription_config"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, unique=True)
    provider_type = Column(Enum('disabled', 'whisper_api', 'local_whisper'), nullable=False, default='disabled')
    provider_id = Column(String(100))
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
