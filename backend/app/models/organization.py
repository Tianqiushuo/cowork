from sqlalchemy import Column, BigInteger, String, DateTime, Enum
from datetime import datetime
from app.database import Base


class Organization(Base):
    __tablename__ = "organization"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    status = Column(Enum('active', 'suspended'), nullable=False, default='active')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
