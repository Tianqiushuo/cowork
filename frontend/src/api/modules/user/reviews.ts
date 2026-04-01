import { get, post, type RequestOptions } from '../../request';
import type { PaginatedData, ReviewRecord, UserReviewDetail } from '../../types';

export interface SubmitReviewRequest {
  workspace_id: number;
  name: string;
  description?: string;
  category?: string;
  suggested_scope_type: 'all' | 'department' | 'users';
  suggested_scope_ids?: string[];
}

export const userReviewsApi = {
  submit: (data: SubmitReviewRequest) => post<{ message: string }>('/user/reviews/submit', data),
  list: (page = 1, pageSize = 20, status?: string, opts?: RequestOptions) => {
    let url = `/user/reviews?page=${page}&page_size=${pageSize}`;
    if (status) url += `&status=${status}`;
    return get<PaginatedData<ReviewRecord>>(url, opts);
  },
  get: (id: number) => get<UserReviewDetail>(`/user/reviews/${id}`),
};
