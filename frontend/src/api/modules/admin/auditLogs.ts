import { get } from '../../request';
import type { PaginatedData } from '../../types';

export interface AuditLog {
  id: number;
  user_id: number | null;
  action: string;
  target_type: string | null;
  target_id: number | null;
  detail: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export const adminAuditLogsApi = {
  list: (page = 1, pageSize = 20, action?: string) => {
    let url = `/admin/audit-logs?page=${page}&page_size=${pageSize}`;
    if (action) url += `&action=${action}`;
    return get<PaginatedData<AuditLog>>(url);
  },
};
