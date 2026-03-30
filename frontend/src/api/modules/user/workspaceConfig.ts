import { get, put } from '../../request';

export const workspaceConfigApi = {
  getConfig: (wid: number) => get<any>(`/user/workspaces/${wid}/config`),
  updateConfig: (wid: number, config: any) => put<any>(`/user/workspaces/${wid}/config`, config),
};
