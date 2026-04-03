import { get, post, put, del } from '../../request';
import type { PaginatedData, Template, TemplateDetail } from '../../types';

export interface PlazaTemplateWecom {
  bot_id: string | null;
  secret_configured: boolean;
  gateway_copaw_agent_id: string | null;
  /** 为 true 时不向企微推送工具调用与输出 */
  filter_tool_messages: boolean;
  /** 为 true 时不向企微推送思考/推理内容 */
  filter_thinking: boolean;
}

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
  getWecom: (id: number) => get<PlazaTemplateWecom>(`/admin/templates/${id}/wecom`),
  putWecom: (
    id: number,
    data: {
      bot_id: string;
      secret?: string;
      filter_tool_messages: boolean;
      filter_thinking: boolean;
    },
  ) => put<PlazaTemplateWecom>(`/admin/templates/${id}/wecom`, data),
};
