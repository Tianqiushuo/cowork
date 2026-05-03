from sqlalchemy import Column, BigInteger, String, Text, DateTime, Enum, JSON, Integer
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
    suggested_user_ids = Column(JSON)
    status = Column(Enum('pending', 'approved', 'rejected'), nullable=False, default='pending')
    reviewer_id = Column(BigInteger)
    review_comment = Column(Text)
    result_template_id = Column(BigInteger)
    reviewed_at = Column(DateTime)
    name = Column(String(200))
    description = Column(Text)
    display_category = Column(String(50))
    display_tags = Column(JSON)
    display_icon_url = Column(String(500))
    display_order = Column(Integer)
    display_link = Column(String(500))
    welcome_content = Column(Text)
    example_questions = Column(JSON)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
