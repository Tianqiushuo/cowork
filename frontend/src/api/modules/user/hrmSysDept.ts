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

let cachedDeptOrgTree: HrmSysDeptOrgNode[] | null = null;
let deptTreeLoadingPromise: Promise<HrmSysDeptOrgNode[]> | null = null;

/** 全站复用：首次请求后缓存；供模板列表预加载、编辑页等复用。 */
export function loadDeptOrgTreeOnce(): Promise<HrmSysDeptOrgNode[]> {
  if (cachedDeptOrgTree) {
    return Promise.resolve(cachedDeptOrgTree);
  }
  if (!deptTreeLoadingPromise) {
    deptTreeLoadingPromise = userHrmSysDeptApi
      .getOrgTree()
      .then((tree) => {
        cachedDeptOrgTree = tree;
        return tree;
      })
      .finally(() => {
        deptTreeLoadingPromise = null;
      });
  }
  return deptTreeLoadingPromise;
}
