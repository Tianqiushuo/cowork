export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  email: string;
  password: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface UserInfo {
  id: number;
  org_id: number;
  user_code?: string | null;
  name: string;
  email: string | null;
  role: 'admin' | 'user';
  dept_hierarchy: string[];
  dept_id?: string | null;
  dept_name?: string | null;
}
