import { get, post, del } from '../../request';
import type { Permission } from '../../types';

export const adminPermissionsApi = {
  grant: (data: Record<string, unknown>) => post<Permission>('/admin/permissions', data),
  revoke: (id: number) => del<void>(`/admin/permissions/${id}`),
  query: (assetType?: string, assetId?: number) => {
    let url = '/admin/permissions?';
    if (assetType) url += `asset_type=${assetType}&`;
    if (assetId) url += `asset_id=${assetId}`;
    return get<Permission[]>(url);
  },
};
