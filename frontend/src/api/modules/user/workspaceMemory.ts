import { get, put } from '../../request';

export const workspaceMemoryApi = {
  read: (wid: number, name: string) => get<{ content: string }>(`/user/workspaces/${wid}/memory/${name}`),
  write: (wid: number, name: string, content: string) => put<void>(`/user/workspaces/${wid}/memory/${name}`, { content }),
};
