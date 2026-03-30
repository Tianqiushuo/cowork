export interface Permission {
  id: number;
  org_id: number;
  asset_type: 'template' | 'skill' | 'mcp' | 'model_entry';
  asset_id: number;
  grantee_type: 'all' | 'department' | 'user';
  grantee_id: string;
  created_at: string;
}
