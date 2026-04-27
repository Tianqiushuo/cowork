import { post, get } from '../request';
import type { LoginPayload, RegisterPayload, TokenPair, UserInfo } from '../types';

export const authApi = {
  // 用户
  login: (data: LoginPayload) => post<TokenPair>('/auth/login', data),
  register: (data: RegisterPayload) => post<TokenPair>('/auth/register', data),
  // 管理员
  adminLogin: (data: LoginPayload) => post<TokenPair>('/auth/admin/login', data),
  adminRegister: (data: RegisterPayload) => post<TokenPair>('/auth/admin/register', data),
  canAdminRegister: () => get<{ can_register: boolean }>('/auth/admin/can-register'),
  // 通用
  refresh: (refreshToken: string) => post<TokenPair>('/auth/refresh', { refresh_token: refreshToken }),
  getMe: () => get<UserInfo>('/auth/me'),
  /** 刚 setTokens 后立刻请求时用，避免 persist 尚未写入 localStorage 导致首包无 Authorization */
  getMeWithAccessToken: (accessToken: string) =>
    get<UserInfo>('/auth/me', { accessToken }),
  logout: () => post<void>('/auth/logout'),
  bindQwToken: (qwToken: string) => post<void>('/auth/bind_qw_token', { qw_token: qwToken }),
};
