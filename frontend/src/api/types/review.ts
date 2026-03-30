export interface ReviewRecord {
  id: number;
  org_id: number;
  submitter_id: number;
  source_workspace_id: number;
  status: 'pending' | 'approved' | 'rejected';
  reviewer_id: number | null;
  review_comment: string | null;
  result_template_id: number | null;
  reviewed_at: string | null;
  created_at: string;
}
