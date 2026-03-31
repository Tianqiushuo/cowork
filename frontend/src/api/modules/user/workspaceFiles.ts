import { get, put, post } from '../../request';

interface FileInfo {
  filename: string;
  path: string;
  size: number;
  created_time: string;
  modified_time: string;
}

export const workspaceFilesApi = {
  // ========== 文件管理器用（docs目录） ==========
  list: (wid: number) => get<FileInfo[]>(`/user/workspaces/${wid}/files`),

  read: (wid: number, filename: string) =>
    get<{ content: string }>(`/user/workspaces/${wid}/files/${encodeURIComponent(filename)}`),

  write: (wid: number, filename: string, content: string) =>
    put<void>(`/user/workspaces/${wid}/files/${encodeURIComponent(filename)}`, { content }),

  delete: (wid: number, filename: string) =>
    fetch(`/api/v1/user/workspaces/${wid}/files/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
      headers: {
        'Authorization': `Bearer ${JSON.parse(localStorage.getItem('dc-auth-storage') || '{}')?.state?.accessToken || ''}`
      }
    }).then(r => r.json()),

  // ========== 工作区文件页面用（根目录核心文件） ==========
  listCore: (wid: number) => get<FileInfo[]>(`/user/workspaces/${wid}/core-files`),

  readCore: (wid: number, filename: string) =>
    get<{ content: string }>(`/user/workspaces/${wid}/core-files/${encodeURIComponent(filename)}`),

  writeCore: (wid: number, filename: string, content: string) =>
    put<void>(`/user/workspaces/${wid}/core-files/${encodeURIComponent(filename)}`, { content }),

  // ========== 通用功能 ==========
  download: async (wid: number) => {
    const response = await fetch(`/api/v1/user/workspaces/${wid}/download`, {
      headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }
    });
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition');
    const filename = disposition?.match(/filename="(.+?)"/)?.[1] || `workspace_${wid}.zip`;
    return { blob, filename };
  },

  upload: async (wid: number, file: File, path?: string) => {
    const formData = new FormData();
    formData.append('file', file);
    if (path) formData.append('path', path);
    return post<{ success: boolean; message: string }>(`/user/workspaces/${wid}/upload`, formData);
  },

  mkdir: (wid: number, name: string, path?: string) =>
    post<{ success: boolean; message: string }>(`/user/workspaces/${wid}/mkdir`, { name, path }),

  rename: (wid: number, oldName: string, newName: string) =>
    post<{ success: boolean; message: string }>(`/user/workspaces/${wid}/rename`, { old_name: oldName, new_name: newName }),

  getSystemPromptFiles: (wid: number) => get<string[]>(`/user/workspaces/${wid}/system-prompt-files`),

  setSystemPromptFiles: (wid: number, files: string[]) =>
    put<string[]>(`/user/workspaces/${wid}/system-prompt-files`, files),
};
