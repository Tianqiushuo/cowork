from sqlalchemy import Column, BigInteger, String, DateTime, Enum
from datetime import datetime
from app.database import Base


class User(Base):
    __tablename__ = "user"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    user_code = Column(String(10), nullable=True)
    email = Column(String(200), unique=True)
    phone = Column(String(20))
    name = Column(String(100), nullable=False)
    role = Column(Enum('admin', 'user'), nullable=False, default='user')
    status = Column(Enum('active', 'disabled'), nullable=False, default='active')
    password_hash = Column(String(255))
    sso_subject = Column(String(255))
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_login_at = Column(DateTime)
    qw_token = Column(String(255), nullable=True)
