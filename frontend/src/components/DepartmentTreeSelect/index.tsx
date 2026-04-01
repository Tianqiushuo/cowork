import { useState, useEffect } from 'react';
import { TreeSelect } from 'antd';
import { userHrmSysDeptApi } from '@/api/modules/user/hrmSysDept';
import type { HrmSysDeptOrgNode } from '@/api/modules/user/hrmSysDept';

interface DepartmentTreeSelectProps {
  value?: string[];
  onChange?: (value: string[]) => void;
  multiple?: boolean;
  placeholder?: string;
  orgTree?: HrmSysDeptOrgNode[];
  loading?: boolean;
}

function toTreeData(
  nodes: HrmSysDeptOrgNode[],
): { title: string; value: string; children?: ReturnType<typeof toTreeData> }[] {
  return nodes.map((d) => ({
    title: d.name?.trim() ? d.name : d.dept_id,
    value: d.dept_id,
    children: d.children?.length ? toTreeData(d.children) : undefined,
  }));
}

export default function DepartmentTreeSelect({
  value,
  onChange,
  multiple = true,
  placeholder = '选择部门',
  orgTree,
  loading = false,
}: DepartmentTreeSelectProps) {
  const [treeData, setTreeData] = useState<ReturnType<typeof toTreeData>>([]);

  useEffect(() => {
    if (orgTree) {
      setTreeData(toTreeData(orgTree));
      return;
    }
    userHrmSysDeptApi.getOrgTree().then((tree) => setTreeData(toTreeData(tree))).catch(() => {});
  }, [orgTree]);

  return (
    <TreeSelect
      value={value}
      onChange={onChange}
      treeData={treeData}
      multiple={multiple}
      placeholder={placeholder}
      treeExpandAction="click"
      allowClear
      loading={loading}
      showSearch
      treeNodeFilterProp="title"
      style={{ width: '100%' }}
    />
  );
}
