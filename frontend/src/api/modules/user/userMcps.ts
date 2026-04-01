import { get, post, put, del, type RequestOptions } from '../../request';
import type { Mcp } from '../../types';

export const userMcpsApi = {
  list: (opts?: RequestOptions) => get<Mcp[]>('/user/mcps', opts),
  create: (data: Record<string, unknown>) => post<Mcp>('/user/mcps', data),
  update: (id: number, data: Record<string, unknown>) => put<Mcp>(`/user/mcps/${id}`, data),
  delete: (id: number) => del<void>(`/user/mcps/${id}`),
};
