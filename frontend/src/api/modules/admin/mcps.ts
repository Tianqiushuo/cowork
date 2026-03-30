import { get, post, put, del } from '../../request';
import type { Mcp } from '../../types';

export const adminMcpsApi = {
  list: () => get<Mcp[]>('/admin/mcps'),
  get: (id: number) => get<Mcp>(`/admin/mcps/${id}`),
  create: (data: Record<string, unknown>) => post<Mcp>('/admin/mcps', data),
  update: (id: number, data: Record<string, unknown>) => put<Mcp>(`/admin/mcps/${id}`, data),
  delete: (id: number) => del<void>(`/admin/mcps/${id}`),
  test: (id: number) => post<{ success: boolean; message: string }>(`/admin/mcps/${id}/test`),
};
