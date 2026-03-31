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
  department_ids: number[];
}

export interface Department {
  id: number;
  org_id: number;
  parent_id: number | null;
  name: string;
  sort_order: number;
  created_at: string;
  children: Department[];
}
