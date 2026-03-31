import { useState, useEffect } from 'react';
import { TreeSelect } from 'antd';
import { userHrmSysDeptApi } from '@/api/modules/user/hrmSysDept';
import type { HrmSysDeptOrgNode } from '@/api/modules/user/hrmSysDept';

interface DepartmentTreeSelectProps {
  value?: string[];
  onChange?: (value: string[]) => void;
  multiple?: boolean;
  placeholder?: string;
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
}: DepartmentTreeSelectProps) {
  const [treeData, setTreeData] = useState<ReturnType<typeof toTreeData>>([]);

  useEffect(() => {
    userHrmSysDeptApi.getOrgTree().then((tree) => setTreeData(toTreeData(tree))).catch(() => {});
  }, []);

  return (
    <TreeSelect
      value={value}
      onChange={onChange}
      treeData={treeData}
      multiple={multiple}
      placeholder={placeholder}
      treeExpandAction="click"
      allowClear
      showSearch
      treeNodeFilterProp="title"
      style={{ width: '100%' }}
    />
  );
}
