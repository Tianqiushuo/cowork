import { get, post, put } from '../../request';
import type { PaginatedData, User } from '../../types';

export const adminUsersApi = {
  list: (page = 1, pageSize = 20, role?: string) => {
    let url = `/admin/users?page=${page}&page_size=${pageSize}`;
    if (role) url += `&role=${role}`;
    return get<PaginatedData<User>>(url);
  },
  create: (data: Record<string, unknown>) => post<User>('/admin/users', data),
  update: (id: number, data: Record<string, unknown>) => put<User>(`/admin/users/${id}`, data),
  disable: (id: number) => put<void>(`/admin/users/${id}/disable`),
};
