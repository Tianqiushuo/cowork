import { get } from '../../request';

export interface HrmSysDeptOrgNode {
  dept_id: string;
  name: string | null;
  parent_id: string | null;
  parent_name: string | null;
  children: HrmSysDeptOrgNode[];
}

export const adminHrmSysDeptApi = {
  getOrgTree: () => get<HrmSysDeptOrgNode[]>('/admin/hrm-sys-dept/org-tree'),
};
