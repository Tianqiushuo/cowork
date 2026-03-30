export interface Workspace {
  id: number;
  type: 'template_direct' | 'personal_instance';
  name: string | null;
  description: string | null;
  source_template_id: number | null;
  template_name: string | null;
  copaw_agent_id: string;
  sync_status: string;
  status: string;
  created_at: string;
}

export interface UseTemplateResult {
  workspace_id: number;
  copaw_agent_id: string;
  is_new: boolean;
}
