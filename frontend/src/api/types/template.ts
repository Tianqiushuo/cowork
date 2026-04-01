export interface Template {
  id: number;
  name: string;
  description: string | null;
  avatar_url: string | null;
  category: string | null;
  app_category: string | null;
  app_tags: string[] | null;
  app_icon_url: string | null;
  display_order: number | null;
  app_link: string | null;
  welcome_content: string | null;
  example_questions: Array<Record<string, unknown>> | null;
  is_collected?: boolean;
  collected_workspace_id?: number | null;
  enter_click_count?: number;
  users_count?: number;
  status: string;
  usage_mode: string;
  current_version: number;
  creator_id: number;
  creator_type: string;
  created_at: string;
  updated_at: string;
}

export interface TemplateDetail extends Template {
  config_snapshot: Record<string, unknown>;
  skill_bindings: Record<string, unknown>[];
  mcp_bindings: Record<string, unknown>[];
  permissions: Record<string, unknown>[];
}
