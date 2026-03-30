import { get, post, put, del } from '../../request';
import type { Skill, SkillVersion } from '../../types';

export const adminSkillsApi = {
  list: () => get<Skill[]>('/admin/skills'),
  get: (id: number) => get<Skill>(`/admin/skills/${id}`),
  create: (data: Record<string, unknown>) => post<Skill>('/admin/skills', data),
  update: (id: number, data: Record<string, unknown>) => put<Skill>(`/admin/skills/${id}`, data),
  delete: (id: number) => del<void>(`/admin/skills/${id}`),
  publishVersion: (id: number, changelog: string, file: File) => {
    const fd = new FormData();
    fd.append('changelog', changelog);
    fd.append('file', file);
    return post<SkillVersion>(`/admin/skills/${id}/versions`, fd);
  },
  versions: (id: number) => get<SkillVersion[]>(`/admin/skills/${id}/versions`),
  uploadZip: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return post<Skill>('/admin/skills/upload', fd);
  },
};
