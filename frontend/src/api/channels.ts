import { get, put } from './request';

export const channelApi = {
  // 获取所有渠道配置
  listChannels: (workspaceId: string) =>
    get<Record<string, any>>(`/user/workspaces/${workspaceId}/channels`),

  // 获取可用渠道类型
  listChannelTypes: (workspaceId: string) =>
    get<string[]>(`/user/workspaces/${workspaceId}/channels/types`),

  // 获取单个渠道配置
  getChannel: (workspaceId: string, channelName: string) =>
    get(`/user/workspaces/${workspaceId}/channels/${channelName}`),

  // 更新单个渠道配置
  updateChannel: (workspaceId: string, channelName: string, config: any) =>
    put(`/user/workspaces/${workspaceId}/channels/${channelName}`, config),

  // 微信二维码
  getWeixinQrcode: (workspaceId: string) =>
    get<{ qrcode_img: string; qrcode: string }>(
      `/user/workspaces/${workspaceId}/channels/weixin/qrcode`
    ),

  // 微信扫码状态
  getWeixinQrcodeStatus: (workspaceId: string, qrcode: string) =>
    get<{ status: string; bot_token: string; base_url: string }>(
      `/user/workspaces/${workspaceId}/channels/weixin/qrcode/status?qrcode=${encodeURIComponent(qrcode)}`
    ),
};
