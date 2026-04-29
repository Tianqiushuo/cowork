import { getApiUrl } from './config';
import { useAuthStore } from '@/stores/authStore';

export class ApiError extends Error {
  code: number;
  data: unknown;
  constructor(code: number, message: string, data?: unknown) {
    super(message);
    this.code = code;
    this.data = data;
  }
}

export function getToken(): string | null {
  const fromStore = useAuthStore.getState().accessToken;
  if (fromStore) return fromStore;
  try {
    const raw = localStorage.getItem('dc-auth-storage');
    if (!raw) return null;
    const state = JSON.parse(raw)?.state;
    return state?.accessToken ?? null;
  } catch {
    return null;
  }
}

function getRefreshToken(): string | null {
  const fromStore = useAuthStore.getState().refreshToken;
  if (fromStore) return fromStore;
  try {
    const raw = localStorage.getItem('dc-auth-storage');
    if (!raw) return null;
    const state = JSON.parse(raw)?.state;
    return state?.refreshToken ?? null;
  } catch {
    return null;
  }
}

export type RequestOptions = { accessToken?: string; signal?: AbortSignal };

/** 合并同一时刻、同 URL（含 query）、同鉴权下的 GET，避免 StrictMode 双次 effect 打出两条请求 */
const inflightGets = new Map<string, Promise<unknown>>();

function inflightGetKey(path: string, opts?: RequestOptions): string {
  const tok =
    opts?.accessToken !== undefined
      ? String(opts.accessToken ?? '')
      : getToken() ?? '';
  return `${path}\0${tok}`;
}

export function buildHeaders(
  method: string,
  isFormData = false,
  accessTokenOverride?: string | null,
): Record<string, string> {
  const headers: Record<string, string> = {};
  if (method !== 'GET' && !isFormData) {
    headers['Content-Type'] = 'application/json';
  }
  const token =
    accessTokenOverride !== undefined && accessTokenOverride !== null
      ? accessTokenOverride || null
      : getToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

/** 供 `<Navigate to={...}>` / `location.assign`：本地 hostname 含 localhost/127.0.0.1 时带 state=当前前端 origin */
export function getIdtLoginTo(): string {
  const url = getApiUrl('/auth/login_idt');
  if (typeof window === 'undefined') return url;
  const h = window.location.hostname;
  const isLocalDev = h.includes('127.0.0.1') || h.includes('localhost');
  return isLocalDev
    ? `${url}?state=${encodeURIComponent(window.location.origin)}`
    : url;
}

/**
 * 使用 refresh_token 换取新的 access/refresh。无 refresh 或请求失败时返回 false，不抛错。
 * 供新会话创建等场景在发业务请求前主动续期。
 */
export async function refreshAuthTokens(): Promise<boolean> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return false;

  try {
    const res = await fetch(getApiUrl('/auth/refresh'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) return false;
    const data = await res.json();

    // Update store directly
    const raw = localStorage.getItem('dc-auth-storage');
    if (raw) {
      const parsed = JSON.parse(raw);
      parsed.state.accessToken = data.access_token;
      parsed.state.refreshToken = data.refresh_token;
      localStorage.setItem('dc-auth-storage', JSON.stringify(parsed));
    }
    useAuthStore.getState().setTokens(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

async function handleRefresh(): Promise<boolean> {
  return refreshAuthTokens();
}

async function request<T>(method: string, path: string, body?: unknown, opts?: RequestOptions): Promise<T> {
  const url = getApiUrl(path);
  const isFormData = body instanceof FormData;
  const fetchInit: RequestInit = {
    method,
    headers: buildHeaders(method, isFormData, opts?.accessToken ?? undefined),
    body: isFormData ? body : (body ? JSON.stringify(body) : undefined),
  };
  if (opts?.signal) {
    fetchInit.signal = opts.signal;
  }
  const res = await fetch(url, fetchInit);

  // Handle 401 with token refresh
  if (res.status === 401) {
    const refreshed = await handleRefresh();
    if (refreshed) {
      const retryRes = await fetch(url, {
        method,
        headers: buildHeaders(method, isFormData),
        body: isFormData ? body : (body ? JSON.stringify(body) : undefined),
      });
      if (retryRes.ok) {
        const retryData = await retryRes.json();
        return retryData.data ?? retryData;
      }
    }
    // Clear auth 后走 IDT 单点（与 store 一起清，避免只清 localStorage 导致状态分裂）
    useAuthStore.getState().clearAuth();
    localStorage.removeItem('dc-auth-storage');
    window.location.assign(getIdtLoginTo());
    throw new ApiError(40100, '未认证');
  }

  const data = await res.json();

  // 仅把「数字型」code 当作统一错误包（如 AppException）；用户资料里的 code 为工号 string，不能按此判断
  if (typeof data.code === 'number' && data.code !== 0) {
    throw new ApiError(data.code, String(data.message ?? ''), data.data);
  }

  return data.data ?? data;
}

export function get<T>(path: string, opts?: RequestOptions): Promise<T> {
  if (opts?.signal) {
    return request<T>('GET', path, undefined, opts);
  }
  const key = inflightGetKey(path, opts);
  const existing = inflightGets.get(key);
  if (existing) {
    return existing as Promise<T>;
  }
  const p = request<T>('GET', path, undefined, opts).finally(() => {
    inflightGets.delete(key);
  });
  inflightGets.set(key, p);
  return p;
}

export function post<T>(path: string, body?: unknown, opts?: RequestOptions): Promise<T> {
  return request<T>('POST', path, body, opts);
}

export function put<T>(path: string, body?: unknown, opts?: RequestOptions): Promise<T> {
  return request<T>('PUT', path, body, opts);
}

export function del<T>(path: string, opts?: RequestOptions): Promise<T> {
  return request<T>('DELETE', path, undefined, opts);
}
