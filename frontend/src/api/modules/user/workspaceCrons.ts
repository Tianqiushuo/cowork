import { get, post, put, del } from '../../request';
import type { ScheduledTask, CreateScheduledTask, UpdateScheduledTask } from '../../types';

export const workspaceCronsApi = {
  list: (wid: number) => get<ScheduledTask[]>(`/user/workspaces/${wid}/crons`),
  create: (wid: number, data: CreateScheduledTask) => post<ScheduledTask>(`/user/workspaces/${wid}/crons`, data),
  update: (wid: number, taskId: number, data: UpdateScheduledTask) => put<ScheduledTask>(`/user/workspaces/${wid}/crons/${taskId}`, data),
  delete: (wid: number, taskId: number) => del<void>(`/user/workspaces/${wid}/crons/${taskId}`),
  pause: (wid: number, taskId: number) => post<void>(`/user/workspaces/${wid}/crons/${taskId}/pause`),
  resume: (wid: number, taskId: number) => post<void>(`/user/workspaces/${wid}/crons/${taskId}/resume`),
  trigger: (wid: number, taskId: number) => post<void>(`/user/workspaces/${wid}/crons/${taskId}/trigger`),
};
