import { get, put, post } from '../../request';

interface FileInfo {
  filename: string;
  path: string;
  size: number;
  created_time: string;
  modified_time: string;
}

export const workspaceFilesApi = {
  list: (wid: number) => get<FileInfo[]>(`/user/workspaces/${wid}/files`),

  read: (wid: number, filename: string) =>
    get<{ content: string }>(`/user/workspaces/${wid}/files/${encodeURIComponent(filename)}`),

  write: (wid: number, filename: string, content: string) =>
    put<void>(`/user/workspaces/${wid}/files/${encodeURIComponent(filename)}`, { content }),

  download: async (wid: number) => {
    const response = await fetch(`/api/v1/user/workspaces/${wid}/download`, {
      headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }
    });
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition');
    const filename = disposition?.match(/filename="(.+?)"/)?.[1] || `workspace_${wid}.zip`;
    return { blob, filename };
  },

  upload: async (wid: number, file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return post<{ success: boolean; message: string }>(`/user/workspaces/${wid}/upload`, formData);
  },

  getSystemPromptFiles: (wid: number) => get<string[]>(`/user/workspaces/${wid}/system-prompt-files`),

  setSystemPromptFiles: (wid: number, files: string[]) =>
    put<string[]>(`/user/workspaces/${wid}/system-prompt-files`, files),
};
