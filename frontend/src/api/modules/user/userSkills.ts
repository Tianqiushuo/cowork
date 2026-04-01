import { get, post, put, del, type RequestOptions } from '../../request';
import type { Skill, SkillVersion } from '../../types';

export const userSkillsApi = {
  list: (opts?: RequestOptions) => get<Skill[]>('/user/skills', opts),
  create: (data: Record<string, unknown>) => post<Skill>('/user/skills', data),
  update: (id: number, data: Record<string, unknown>) => put<Skill>(`/user/skills/${id}`, data),
  delete: (id: number) => del<void>(`/user/skills/${id}`),
  publishVersion: (id: number, changelog: string, file: File) => {
    const fd = new FormData();
    fd.append('changelog', changelog);
    fd.append('file', file);
    return post<SkillVersion>(`/user/skills/${id}/versions`, fd);
  },
  versions: (id: number) => get<SkillVersion[]>(`/user/skills/${id}/versions`),
};
