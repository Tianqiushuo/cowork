import { get, post, type RequestOptions } from '../../request';
import type { PaginatedData, Template, TemplateDetail } from '../../types';

export type TemplateEnterClickResult = {
  enter_click_count: number;
  users_count: number;
};

export const plazaApi = {
  listTemplates: (page = 1, pageSize = 20, opts?: RequestOptions) =>
    get<PaginatedData<Template>>(
      `/user/plaza/templates?page=${page}&page_size=${pageSize}`,
      opts,
    ),
  listTemplatesAll: (opts?: RequestOptions) =>
    get<Template[]>('/user/plaza/template-cards', opts),
  getTemplate: (id: number) =>
    get<TemplateDetail>(`/user/plaza/templates/${id}`),
  recordTemplateEnterClick: (templateId: number, opts?: RequestOptions) =>
    post<TemplateEnterClickResult>(
      `/user/plaza/templates/${templateId}/enter-click`,
      {},
      opts,
    ),
};
