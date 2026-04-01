export interface WorkspaceInstanceConfig {
  display_category?: string;
  display_tags?: string[];
  display_icon_url?: string;
  display_order?: number;
  welcome_content?: string;
  example_questions?: { title?: string; content?: string }[];
}

export interface Workspace {
  id: number;
  type: 'template_direct' | 'personal_instance';
  name: string | null;
  description: string | null;
  avatar_url?: string | null;
  instance_config?: WorkspaceInstanceConfig | null;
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
