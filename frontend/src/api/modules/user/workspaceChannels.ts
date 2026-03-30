import { get, put } from '../../request';
import type { ChannelConfig } from '../../types';

export const workspaceChannelsApi = {
  get: (wid: number) => get<ChannelConfig>(`/user/workspaces/${wid}/channels`),
  update: (wid: number, config: ChannelConfig) => put<ChannelConfig>(`/user/workspaces/${wid}/channels`, config),
};
