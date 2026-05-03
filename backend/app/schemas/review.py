from pydantic import BaseModel
from datetime import datetime


class SubmitReviewRequest(BaseModel):
    workspace_id: int
    name: str
    description: str | None = None
    suggested_scope_type: str = 'department'  # 'all' | 'department' | 'users'
    suggested_scope_ids: list[str] | None = None
    suggested_user_ids: list[str] | None = None
    display_category: str
    display_tags: list[str]
    display_icon_url: str
    display_order: int | None = None
    display_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None


class UserReviewResponse(BaseModel):
    id: int
    org_id: int
    submitter_id: int
    source_workspace_id: int
    workspace_name: str | None = None
    name: str | None = None
    display_category: str | None = None
    display_category_name: str | None = None
    display_tags: list[str] | None = None
    display_tags_name: list[str] | None = None
    display_icon_url: str | None = None
    status: str
    reviewer_id: int | None
    review_comment: str | None
    result_template_id: int | None
    reviewed_at: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


class UserReviewDetailResponse(UserReviewResponse):
    description: str | None = None
    config_snapshot: dict | None = None
    skill_snapshots: list | None = None
    mcp_snapshots: list | None = None
    suggested_scope_type: str | None = None
    suggested_scope_ids: list[str] | None = None
    suggested_user_ids: list[str] | None = None
    suggested_scope_names: list[str] | None = None
    suggested_user_names: list[str] | None = None
    display_order: int | None = None
    display_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None

    class Config:
        from_attributes = True


class ReviewResponse(BaseModel):
    id: int
    org_id: int
    submitter_id: int
    source_workspace_id: int
    workspace_name: str | None = None
    submitter_name: str | None = None
    name: str | None = None
    display_category: str | None = None
    display_category_name: str | None = None
    display_tags: list[str] | None = None
    display_tags_name: list[str] | None = None
    display_icon_url: str | None = None
    status: str
    reviewer_id: int | None
    review_comment: str | None
    result_template_id: int | None
    reviewed_at: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


class ReviewDetailResponse(ReviewResponse):
    config_snapshot: dict | None = None
    skill_snapshots: list | None = None
    mcp_snapshots: list | None = None
    suggested_scope_type: str | None = None
    suggested_scope_ids: list | None = None
    suggested_user_ids: list | None = None
    suggested_scope_names: list[str] | None = None
    suggested_user_names: list[str] | None = None
    submitter_name: str | None = None
    workspace_name: str | None = None
    name: str | None = None
    description: str | None = None
    display_category: str | None = None
    display_category_name: str | None = None
    display_tags: list[str] | None = None
    display_tags_name: list[str] | None = None
    display_icon_url: str | None = None
    display_order: int | None = None
    display_link: str | None = None
    welcome_content: str | None = None
    example_questions: list[dict] | None = None


class ReviewApproveRequest(BaseModel):
    comment: str | None = None


class ReviewRejectRequest(BaseModel):
    comment: str


class PermissionGrantRequest(BaseModel):
    asset_type: str
    asset_id: int
    grantee_type: str
    grantee_id: str


class PermissionResponse(BaseModel):
    id: int
    org_id: int
    asset_type: str
    asset_id: int
    grantee_type: str
    grantee_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class NotificationResponse(BaseModel):
    id: int
    type: str
    title: str
    content: str | None
    ref_type: str | None
    ref_id: int | None
    is_read: bool
    created_at: datetime

    class Config:
        from_attributes = True
