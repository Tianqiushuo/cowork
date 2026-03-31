import { get, type RequestOptions } from '../../request';
import type { PaginatedData, Template, TemplateDetail } from '../../types';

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
};
