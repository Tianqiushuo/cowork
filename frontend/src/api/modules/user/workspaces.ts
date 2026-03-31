import { get, post, del, type RequestOptions } from '../../request';
import type { Workspace, UseTemplateResult } from '../../types';
import type { Session } from '../../types';

export const workspacesApi = {
  list: (opts?: RequestOptions) => get<Workspace[]>('/user/workspaces', opts),
  useTemplate: (templateId: number) => post<UseTemplateResult>(`/user/workspaces/use-template/${templateId}`),
  collectTemplate: (templateId: number) => post<UseTemplateResult>(`/user/workspaces/collect/${templateId}`),
  createWorkspace: (data: { name: string; description?: string }) => post<UseTemplateResult>('/user/workspaces', data),
  getWorkspace: (id: number) => get<Workspace>(`/user/workspaces/${id}`),
  deleteWorkspace: (id: number) => del<void>(`/user/workspaces/${id}`),
  listSessions: (workspaceId: number) => get<Session[]>(`/user/workspaces/${workspaceId}/sessions`),
  createSession: (workspaceId: number) => post<Session>(`/user/workspaces/${workspaceId}/sessions`),
};
