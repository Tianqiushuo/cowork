import { get, post } from '../../request';
import type { PaginatedData, ReviewRecord, UserReviewDetail } from '../../types';

export const adminReviewsApi = {
  list: (page = 1, pageSize = 20, status?: string) => {
    let url = `/admin/reviews?page=${page}&page_size=${pageSize}`;
    if (status) url += `&status=${status}`;
    return get<PaginatedData<ReviewRecord>>(url);
  },
  get: (id: number) => get<UserReviewDetail>(`/admin/reviews/${id}`),
  approve: (id: number, comment?: string) => post<void>(`/admin/reviews/${id}/approve`, { comment }),
  reject: (id: number, comment: string) => post<void>(`/admin/reviews/${id}/reject`, { comment }),
};
