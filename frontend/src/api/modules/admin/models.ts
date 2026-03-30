import { get, post, put, del } from '../../request';
import type { ModelProvider, ModelEntry } from '../../types';

export const adminModelsApi = {
  listProviders: () => get<ModelProvider[]>('/admin/model-providers'),
  createProvider: (data: Record<string, unknown>) => post<ModelProvider>('/admin/model-providers', data),
  updateProvider: (id: number, data: Record<string, unknown>) => put<ModelProvider>(`/admin/model-providers/${id}`, data),
  deleteProvider: (id: number) => del<void>(`/admin/model-providers/${id}`),
  testProvider: (id: number) => post<{ success: boolean; message: string }>(`/admin/model-providers/${id}/test`),
  listEntries: (providerId: number) => get<ModelEntry[]>(`/admin/model-entries?provider_id=${providerId}`),
  createEntry: (providerId: number, data: Record<string, unknown>) => post<ModelEntry>(`/admin/model-entries?provider_id=${providerId}`, data),
  deleteEntry: (id: number) => del<void>(`/admin/model-entries/${id}`),
};
