import { get, post, type RequestOptions } from '../../request';
import type { PaginatedData, ReviewRecord, UserReviewDetail } from '../../types';

export interface SubmitReviewRequest {
  workspace_id: number;
  name: string;
  description?: string;
  suggested_scope_type: 'all' | 'department' | 'users';
  suggested_scope_ids?: string[];
  suggested_user_ids?: string[];
  display_category: string;
  display_tags: string[];
  display_icon_url: string;
  display_order?: number | null;
  display_link?: string | null;
  welcome_content?: string | null;
  example_questions?: { title?: string; content?: string }[] | null;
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
