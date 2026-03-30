from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, Boolean, SmallInteger
from datetime import datetime
from app.database import Base


class Notification(Base):
    __tablename__ = "notification"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    type = Column(Enum('template_expiring', 'template_offline', 'review_approved', 'review_rejected', 'skill_update_available', 'system'), nullable=False)
    title = Column(String(200), nullable=False)
    content = Column(Text)
    ref_type = Column(String(50))
    ref_id = Column(BigInteger)
    is_read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class TemplateRating(Base):
    __tablename__ = "template_rating"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    template_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(BigInteger, nullable=False)
    score = Column(SmallInteger, nullable=False)
    comment = Column(Text)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
