import { get, post, del } from '../../request';
import type { McpBinding } from '../../types';

export const workspaceMcpsApi = {
  installed: (wid: number) => get<McpBinding[]>(`/user/workspaces/${wid}/mcps`),
  available: (wid: number) => get<Array<{id: number; name: string; description?: string}>>(`/user/workspaces/${wid}/mcps/available`),
  install: (wid: number, mcpId: number) => post<void>(`/user/workspaces/${wid}/mcps/install`, { mcp_id: mcpId }),
  uninstall: (wid: number, bindingId: number) => del<void>(`/user/workspaces/${wid}/mcps/${bindingId}`),
};
