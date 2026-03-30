import { get, post, del } from '../../request';
import type { SkillBinding, SkillMarketItem, SkillVersion, Skill } from '../../types';

export const workspaceSkillsApi = {
  installed: (wid: number) => get<SkillBinding[]>(`/user/workspaces/${wid}/skills`),
  market: (wid: number) => get<SkillMarketItem[]>(`/user/workspaces/${wid}/skills/market`),
  install: (wid: number, skillId: number) => post<void>(`/user/workspaces/${wid}/skills/install`, { skill_id: skillId }),
  upgrade: (wid: number, bindingId: number) => post<void>(`/user/workspaces/${wid}/skills/upgrade/${bindingId}`),
  changelog: (wid: number, bindingId: number) => get<SkillVersion[]>(`/user/workspaces/${wid}/skills/${bindingId}/changelog`),
  uninstall: (wid: number, bindingId: number) => del<void>(`/user/workspaces/${wid}/skills/${bindingId}`),
  uploadZip: (wid: number, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return post<{ message: string; skill: Skill }>(`/user/workspaces/${wid}/skills/upload`, fd);
  },
};
