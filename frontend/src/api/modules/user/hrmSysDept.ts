import { get } from '../../request';

export interface HrmSysDeptOrgNode {
  dept_id: string;
  name: string | null;
  parent_id: string | null;
  parent_name: string | null;
  children: HrmSysDeptOrgNode[];
}

export const userHrmSysDeptApi = {
  getOrgTree: () => get<HrmSysDeptOrgNode[]>('/common/hrm-sys-dept/org-tree'),
};
