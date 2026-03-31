import { get, put } from '../../request';
import type { PaginatedData, User } from '../../types';

export const adminUsersApi = {
  list: (page = 1, pageSize = 20, role?: string, keyword?: string) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    });
    if (role) params.set('role', role);
    if (keyword?.trim()) params.set('keyword', keyword.trim());
    return get<PaginatedData<User>>(`/common/hrm-sys-user?${params.toString()}`);
  },
  updateRole: (id: number, data: { role: 'admin' | 'user' }) =>
    put<User>(`/common/hrm-sys-user/${id}/role`, data),
  disable: (id: number) => put<void>(`/common/hrm-sys-user/${id}/disable`),
};
