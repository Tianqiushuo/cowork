export interface ReviewRecord {
  id: number;
  org_id: number;
  submitter_id: number;
  source_workspace_id: number;
  /** 管理后台列表：提交者展示名 */
  submitter_name?: string | null;
  status: 'pending' | 'approved' | 'rejected';
  reviewer_id: number | null;
  review_comment: string | null;
  result_template_id: number | null;
  reviewed_at: string | null;
  created_at: string;
  /** 用户侧列表/详情：关联工作区名称 */
  workspace_name?: string | null;
  /** 提交时的模板展示名称 */
  name?: string | null;
  display_category?: string | null;
  display_category_name?: string | null;
  display_tags?: string[] | null;
  display_icon_url?: string | null;
}

export interface UserReviewDetail extends ReviewRecord {
  description?: string | null;
  config_snapshot?: Record<string, unknown> | null;
  skill_snapshots?: unknown[] | null;
  mcp_snapshots?: unknown[] | null;
  suggested_scope_type?: string | null;
  suggested_scope_ids?: string[] | null;
  display_order?: number | null;
  display_link?: string | null;
  welcome_content?: string | null;
  example_questions?: { title?: string; content?: string }[] | null;
}
