export interface Template {
  id: number;
  name: string;
  description: string | null;
  avatar_url: string | null;
  category: string | null;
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
