import { get, put } from '../../request';
import type { ModelEntry } from '../../types';

export const workspaceModelsApi = {
  available: (wid: number) => get<ModelEntry[]>(`/user/workspaces/${wid}/models`),
  switchActive: (wid: number, modelEntryId: number) => put<{ message: string; model: string }>(`/user/workspaces/${wid}/models/active`, { model_entry_id: modelEntryId }),
};
