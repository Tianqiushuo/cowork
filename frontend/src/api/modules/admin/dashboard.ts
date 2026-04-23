import { get } from '../../request';

export interface DashboardOverview {
  total_users: number;
  online_users: number;
  online_user_list: { id: number; user_code: string | null; name: string }[];
  total_templates: number;
  total_workspaces: number;
  total_sessions: number;
  // 新增字段
  recent_users: { id: number; user_code: string | null; name: string }[];
  recent_user_count: number;
  pool_size: number;
  workers: {
    url: string;
    status: string;
    agent_count: number;
    max_agents: number;
    index: number;
    last_health_check: number;
    consecutive_failures: number;
  }[];
  worker_agent_details: Record<string, { id: string; name: string }[]>;
  user_workspace_list: { user_id: number; user_code: string | null; name: string; count: number; session_count: number }[];
  session_by_channel: Record<string, number>;
}

export const adminDashboardApi = {
  overview: () => get<DashboardOverview>('/admin/dashboard/overview'),
};
