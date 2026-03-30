from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, JSON
from datetime import datetime
from app.database import Base


class TemplateReview(Base):
    __tablename__ = "template_review"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    org_id = Column(BigInteger, nullable=False, index=True)
    submitter_id = Column(BigInteger, nullable=False)
    source_workspace_id = Column(BigInteger, nullable=False)
    config_snapshot = Column(JSON, nullable=False)
    skill_snapshots = Column(JSON)
    mcp_snapshots = Column(JSON)
    suggested_scope_type = Column(Enum('all', 'department', 'users'), nullable=False, default='department')
    suggested_scope_ids = Column(JSON)
    status = Column(Enum('pending', 'approved', 'rejected'), nullable=False, default='pending')
    reviewer_id = Column(BigInteger)
    review_comment = Column(Text)
    result_template_id = Column(BigInteger)
    reviewed_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
