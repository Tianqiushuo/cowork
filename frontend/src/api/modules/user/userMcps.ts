import { get, post, put, del } from '../../request';
import type { Mcp } from '../../types';

export const userMcpsApi = {
  list: () => get<Mcp[]>('/user/mcps'),
  create: (data: Record<string, unknown>) => post<Mcp>('/user/mcps', data),
  update: (id: number, data: Record<string, unknown>) => put<Mcp>(`/user/mcps/${id}`, data),
  delete: (id: number) => del<void>(`/user/mcps/${id}`),
};
