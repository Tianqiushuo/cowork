import { getApiUrl } from './config';

export class ApiError extends Error {
  code: number;
  data: unknown;
  constructor(code: number, message: string, data?: unknown) {
    super(message);
    this.code = code;
    this.data = data;
  }
}

function getToken(): string | null {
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
  try {
    const raw = localStorage.getItem('dc-auth-storage');
    if (!raw) return null;
    const state = JSON.parse(raw)?.state;
    return state?.refreshToken ?? null;
  } catch {
    return null;
  }
}

export function buildHeaders(method: string, isFormData = false): Record<string, string> {
  const headers: Record<string, string> = {};
  if (method !== 'GET' && !isFormData) {
    headers['Content-Type'] = 'application/json';
  }
  const token = getToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

async function handleRefresh(): Promise<boolean> {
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
    return true;
  } catch {
    return false;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const url = getApiUrl(path);
  const isFormData = body instanceof FormData;
  const res = await fetch(url, {
    method,
    headers: buildHeaders(method, isFormData),
    body: isFormData ? body : (body ? JSON.stringify(body) : undefined),
  });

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
    // Clear auth and redirect
    localStorage.removeItem('dc-auth-storage');
    window.location.href = `/login?redirect=${encodeURIComponent(window.location.pathname)}`;
    throw new ApiError(40100, '未认证');
  }

  const data = await res.json();

  // Unwrap { code, message, data } response
  if (data.code !== undefined && data.code !== 0) {
    throw new ApiError(data.code, data.message, data.data);
  }

  return data.data ?? data;
}

export function get<T>(path: string): Promise<T> {
  return request<T>('GET', path);
}

export function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>('POST', path, body);
}

export function put<T>(path: string, body?: unknown): Promise<T> {
  return request<T>('PUT', path, body);
}

export function del<T>(path: string): Promise<T> {
  return request<T>('DELETE', path);
}
