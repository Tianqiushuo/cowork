import { get } from '../../request';

export interface DashboardOverview {
  total_users: number;
  total_templates: number;
  total_workspaces: number;
  total_sessions: number;
}

export const adminDashboardApi = {
  overview: () => get<DashboardOverview>('/admin/dashboard/overview'),
};
