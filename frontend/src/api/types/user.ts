export interface User {
  id: number;
  org_id: number;
  user_code?: string | null;
  email: string | null;
  phone: string | null;
  name: string;
  role: 'admin' | 'user';
  status: string;
  created_at: string;
  last_login_at: string | null;
  dept_hierarchy: string[];
}
