import { get } from '../../request';
import type { PaginatedData, Template, TemplateDetail } from '../../types';

export const plazaApi = {
  listTemplates: (page = 1, pageSize = 20) =>
    get<PaginatedData<Template>>(`/user/plaza/templates?page=${page}&page_size=${pageSize}`),
  getTemplate: (id: number) =>
    get<TemplateDetail>(`/user/plaza/templates/${id}`),
};
