from sqlalchemy import Column, BigInteger, String, DateTime, Enum, Integer, ForeignKey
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


class Department(Base):
    __tablename__ = "department"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    parent_id = Column(BigInteger)
    name = Column(String(200), nullable=False)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class UserDepartment(Base):
    __tablename__ = "user_department"

    user_id = Column(BigInteger, ForeignKey('user.id'), primary_key=True)
    department_id = Column(BigInteger, ForeignKey('department.id'), primary_key=True)
