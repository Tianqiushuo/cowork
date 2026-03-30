import { get, put } from '../../request';
import type { PaginatedData, Notification } from '../../types';

export const notificationsApi = {
  list: (page = 1, pageSize = 20, isRead?: boolean) => {
    let url = `/user/notifications?page=${page}&page_size=${pageSize}`;
    if (isRead !== undefined) url += `&is_read=${isRead}`;
    return get<PaginatedData<Notification>>(url);
  },
  markRead: (id: number) => put<void>(`/user/notifications/${id}/read`),
  unreadCount: () => get<{ count: number }>('/user/notifications/unread-count'),
};
