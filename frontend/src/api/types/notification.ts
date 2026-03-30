export interface Notification {
  id: number;
  type: string;
  title: string;
  content: string | null;
  ref_type: string | null;
  ref_id: number | null;
  is_read: boolean;
  created_at: string;
}
