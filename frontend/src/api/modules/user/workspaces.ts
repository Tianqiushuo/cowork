import { get, post, put, del, refreshAuthTokens, type RequestOptions } from '../../request';
import type { Workspace, UseTemplateResult } from '../../types';
import type { Session } from '../../types';

export interface CreateWorkspaceRequest {
  name: string;
  description?: string;
  display_category: string;
  display_tags: string[];
  display_icon_url: string;
  display_order?: number;
  welcome_content?: string;
  example_questions?: { title?: string; content?: string }[];
}

export const workspacesApi = {
  list: (opts?: RequestOptions) => get<Workspace[]>('/user/workspaces', opts),
  useTemplate: (templateId: number) => post<UseTemplateResult>(`/user/workspaces/use-template/${templateId}`),
  collectTemplate: (templateId: number) => post<UseTemplateResult>(`/user/workspaces/collect/${templateId}`),
  createWorkspace: (data: CreateWorkspaceRequest) => post<UseTemplateResult>('/user/workspaces', data),
  getWorkspace: (id: number) => get<Workspace>(`/user/workspaces/${id}`),
  updateWorkspace: (id: number, data: CreateWorkspaceRequest) =>
    put<Workspace>(`/user/workspaces/${id}`, data),
  deleteWorkspace: (id: number) => del<void>(`/user/workspaces/${id}`),
  listSessions: (workspaceId: number) => get<Session[]>(`/user/workspaces/${workspaceId}/sessions`),
  createSession: async (workspaceId: number) => {
    await refreshAuthTokens();
    return post<Session>(`/user/workspaces/${workspaceId}/sessions`);
  },
  warmup: (workspaceId: number) =>
    post<void>(`/user/workspaces/${workspaceId}/warmup`),
};
