export interface ScheduledTask {
  id: number;
  workspace_id: number;
  task_name: string;
  task_description: string;
  target_session_id: number;
  schedule_type: 'once' | 'daily' | 'interval' | 'weekly' | 'monthly';
  schedule_config: ScheduleConfig;
  cron_expr: string;
  next_run_at: string | null;
  status: 'active' | 'paused' | 'completed' | 'deleted';
  source: 'ui' | 'skill' | 'api';
  last_run_at: string | null;
  last_run_status: 'success' | 'failed' | null;
  run_count: number;
  created_at: string;
  updated_at: string;
}

export type ScheduleConfig =
  | { datetime: string }
  | { time: string; weekdays: number[] }
  | { interval_hours: number; weekdays: number[] }
  | { weekday: number; time: string }
  | { day_option: 'first' | 'last' | 'mid'; time: string };

export interface CreateScheduledTask {
  task_name: string;
  task_description: string;
  target_session_id: number;
  schedule_type: 'once' | 'daily' | 'interval' | 'weekly' | 'monthly';
  schedule_config: ScheduleConfig;
}

export interface UpdateScheduledTask {
  task_name?: string;
  task_description?: string;
  target_session_id?: number;
  schedule_type?: 'once' | 'daily' | 'interval' | 'weekly' | 'monthly';
  schedule_config?: ScheduleConfig;
}
