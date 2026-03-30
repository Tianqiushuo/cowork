export interface Mcp {
  id: number;
  org_id: number;
  owner_type: 'global' | 'user';
  owner_id: number | null;
  name: string;
  description: string | null;
  transport: 'stdio' | 'streamable_http' | 'sse';
  config: Record<string, unknown> | null;
  status: string;
  creator_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface McpBinding {
  id: number;
  workspace_id: number;
  relation_type: string;
  mcp_id: number;
  mcp_name?: string;
  mcp_description?: string;
  status: string;
}
