import { get, post, put, del } from '../../request';
import type { Department } from '../../types';

export const adminDepartmentsApi = {
  getTree: () => get<Department[]>('/admin/departments'),
  create: (data: Record<string, unknown>) => post<Department>('/admin/departments', data),
  update: (id: number, data: Record<string, unknown>) => put<Department>(`/admin/departments/${id}`, data),
  delete: (id: number) => del<void>(`/admin/departments/${id}`),
};
