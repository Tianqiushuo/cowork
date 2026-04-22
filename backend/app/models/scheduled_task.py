from sqlalchemy import Column, BigInteger, String, DateTime, Enum, JSON, Text, Integer, ForeignKey
from datetime import datetime
from app.database import Base


class ScheduledTask(Base):
    __tablename__ = "scheduled_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id = Column(BigInteger, nullable=False, index=True)
    target_session_id = Column(BigInteger, nullable=False)
    task_name = Column(String(200), nullable=False)
    task_description = Column(Text, nullable=False)
    schedule_type = Column(Enum('once', 'daily', 'interval', 'weekly', 'monthly'), nullable=False)
    schedule_config = Column(JSON, nullable=False)
    cron_expr = Column(String(100), nullable=False)
    next_run_at = Column(DateTime, nullable=True)
    status = Column(Enum('active', 'paused', 'completed', 'deleted'), nullable=False, default='active')
    source = Column(Enum('ui', 'skill', 'api'), nullable=False, default='ui')
    trigger_token = Column(String(64), nullable=False, unique=True)
    created_by = Column(BigInteger, nullable=True)
    last_run_at = Column(DateTime, nullable=True)
    last_run_status = Column(Enum('success', 'failed'), nullable=True)
    run_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    # AES-GCM 加密保存的 Authorization（创建/更新时快照，供定时触发写入工作区文件）
    platform_auth_encrypted = Column(Text, nullable=True)


class ScheduledTaskLog(Base):
    __tablename__ = "scheduled_task_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(BigInteger, ForeignKey('scheduled_task.id'), nullable=False, index=True)
    triggered_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    status = Column(Enum('success', 'failed'), nullable=False)
    error_message = Column(Text, nullable=True)
