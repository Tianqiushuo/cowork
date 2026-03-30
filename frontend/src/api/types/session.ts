export interface Session {
  id: number;
  workspace_id: number;
  copaw_session_id: string;
  copaw_chat_id: string;
  copaw_user_id: string;
  session_source_type: 'web' | 'feishu' | 'wecom' | 'dingtalk' | 'api' | 'system';
  is_channel_fixed: boolean;
  channel_enabled: boolean;
  title: string | null;
  status: string;
  created_at: string;
  last_active_at: string | null;
}
