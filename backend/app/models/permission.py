from sqlalchemy import Column, BigInteger, String, DateTime, Enum
from datetime import datetime
from app.database import Base


class Permission(Base):
    __tablename__ = "permission"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    asset_type = Column(Enum('template', 'skill', 'mcp', 'model_entry'), nullable=False)
    asset_id = Column(BigInteger, nullable=False)
    grantee_type = Column(Enum('all', 'department', 'user'), nullable=False)
    grantee_id = Column(String(50), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
