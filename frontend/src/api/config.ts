export const BASE_URL = import.meta.env.VITE_API_BASE_URL || '';
export const API_PREFIX = '/api/v1';

export function getApiUrl(path: string): string {
  return `${BASE_URL}${API_PREFIX}${path}`;
}
