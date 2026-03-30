import { get, post, put, del } from '../../request';
import type { PaginatedData, Template, TemplateDetail } from '../../types';

export const adminTemplatesApi = {
  list: (page = 1, pageSize = 20, status?: string) => {
    let url = `/admin/templates?page=${page}&page_size=${pageSize}`;
    if (status) url += `&status=${status}`;
    return get<PaginatedData<Template>>(url);
  },
  get: (id: number) => get<TemplateDetail>(`/admin/templates/${id}`),
  create: (data: Record<string, unknown>) => post<Template>('/admin/templates', data),
  update: (id: number, data: Record<string, unknown>) => put<Template>(`/admin/templates/${id}`, data),
  delete: (id: number) => del<void>(`/admin/templates/${id}`),
  offline: (id: number) => post<void>(`/admin/templates/${id}/offline`),
};
