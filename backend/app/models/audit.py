from sqlalchemy import Column, BigInteger, String, Text, DateTime, JSON
from datetime import datetime
from app.database import Base


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(BigInteger)
    action = Column(String(100), nullable=False)
    target_type = Column(String(50))
    target_id = Column(BigInteger)
    detail = Column(JSON)
    ip_address = Column(String(50))
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
